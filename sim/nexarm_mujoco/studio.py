"""Local, simulation-only NexArm control and episode capture."""

import json
import os
import shutil
import subprocess
import sys
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox

os.environ.setdefault("MUJOCO_GL", "egl")
import calibration as cal
import mujoco
from nexarm_sim import NAMES, NexArmSim
from PIL import Image, ImageTk

HERE = Path(__file__).resolve().parent
KEYS = [f"{name}.pos" for name in NAMES]
HOME = [j.center for j in cal.ARM_JOINTS] + [cal.GRIPPER_COUNT_OPEN]
LIMITS = [(j.count_lo, j.count_hi) for j in cal.ARM_JOINTS] + [
    (cal.GRIPPER_COUNT_OPEN, cal.GRIPPER_COUNT_CLOSED)
]
BG = "#10151b"
PANEL = "#19222c"
INK = "#eff6fa"
MUTED = "#9aafbf"
TEAL = "#66e2c5"
RED = "#ff806f"
FPS = cal.CAM_FPS


class Episode:
    def __init__(self, root, task):
        self.path = root / datetime.now().strftime(".take-%Y%m%d-%H%M%S-%f")
        self.path.mkdir(parents=True)
        for name in ("front", "wrist"):
            (self.path / name).mkdir()
        self.task = task
        self.count = 0
        self.log = (self.path / "frames.jsonl").open("w", encoding="utf8")

    def add(self, obs, action, seconds):
        for cam in ("front", "wrist"):
            Image.fromarray(obs[cam]).save(
                self.path / cam / f"{self.count:06d}.jpg", quality=95, subsampling=0
            )
        row = {
            "index": self.count,
            "timestamp": self.count / FPS,
            "sim_time": seconds,
            "state": [obs[k] for k in KEYS],
            "action": [action[k] for k in KEYS],
        }
        self.log.write(json.dumps(row) + "\n")
        self.log.flush()
        self.count += 1

    def finish(self):
        self.log.close()
        info = {
            "task": self.task,
            "fps": FPS,
            "frames": self.count,
            "keys": KEYS,
            "units": "encoder counts",
            "source": "NexArm MuJoCo",
        }
        (self.path / "info.json").write_text(json.dumps(info, indent=2))
        return self.path.rename(self.path.with_name("episode-" + self.path.name[6:]))


def label(parent, text, color=INK, size=10, bold=False):
    return tk.Label(
        parent,
        text=text,
        fg=color,
        bg=parent["bg"],
        font=("DejaVu Sans", size, "bold" if bold else "normal"),
        anchor="w",
    )


def button(parent, text, cmd, color="#2c3c4c"):
    b = tk.Button(
        parent,
        text=text,
        command=cmd,
        bg=color,
        fg=INK if color.startswith("#2") else BG,
        relief="flat",
        bd=0,
        pady=8,
        padx=10,
        cursor="hand2",
        font=("DejaVu Sans", 10, "bold"),
        activebackground="#a2e9de",
        disabledforeground="#697d8d",
    )
    b.pack(side="left", padx=(0, 6), fill="x", expand=True)
    return b


def strip(parent):
    f = tk.Frame(parent, bg=parent["bg"])
    f.pack(fill="x", pady=4)
    return f


class Studio(tk.Tk):
    def __init__(self, root=HERE / "recordings"):
        super().__init__()
        self.title("NexArm  /  MuJoCo Studio")
        self.configure(bg=BG, padx=16, pady=10)
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.sim = NexArmSim()
        self.cam = mujoco.MjvCamera()
        mujoco.mjv_defaultFreeCamera(self.sim.model, self.cam)
        self.view_home()
        self.take = None
        self.paused = False
        self.frame = 0
        self.job = None
        self.exporter = None
        self.lab = None
        head = strip(self)
        self.act_btn = tk.Button(
            head,
            text="ACT   /   Train & evaluate",
            command=self.open_act,
            fg=BG,
            bg=TEAL,
            relief="flat",
            font=("DejaVu Sans", 10, "bold"),
            padx=12,
            pady=6,
        )
        self.act_btn.pack(side="right", padx=8)
        label(head, "NEXARM   /   Studio", INK, 16, True).pack(side="left")
        label(head, "    ●  SIMULATION ONLY", TEAL, 9, True).pack(side="left")
        self.status = label(head, "", MUTED, 10, True)
        self.status.pack(side="right")
        main = strip(self)
        self.feeds = {}
        for group in [("orbit",), ("front", "wrist")]:
            p = tk.Frame(main, bg=PANEL, padx=6, pady=4)
            p.pack(side="left", fill="both", expand=True, padx=(0, 10))
            for name in group:
                label(
                    p,
                    {
                        "orbit": "01   WORKSPACE     /     drag to orbit · scroll to zoom · double-click to center",
                        "front": "02   FRONT     /     RGB",
                        "wrist": "03   WRIST     /     RGB",
                    }[name],
                    MUTED,
                    9,
                    True,
                ).pack(fill="x", pady=4)
                box = tk.Canvas(
                    p,
                    width=560 if name == "orbit" else 280,
                    height=450 if name == "orbit" else 210,
                    bg="#090e13",
                    highlightthickness=0,
                )
                box.pack(fill="both", expand=True)
                box.create_image(0, 0, tags="feed")
                self.feeds[name] = box
        orbit = self.feeds["orbit"]
        orbit.bind("<Button-1>", self.drag_start)
        orbit.bind("<B1-Motion>", self.drag)
        orbit.bind("<Double-Button-1>", lambda e: self.view_home())
        for event, factor in [("<Button-4>", 0.9), ("<Button-5>", 1.1)]:
            orbit.bind(event, lambda e, k=factor: self.zoom(k))
        p = tk.Frame(main, bg=PANEL, padx=14, pady=8)
        p.pack(side="left", fill="both")
        label(p, "04   JOINTS     /     actual → target", TEAL, 10, True).pack(fill="x", pady=5)
        self.sliders = []
        self.readouts = []
        for name, val, (lo, hi) in zip(NAMES, HOME, LIMITS, strict=True):
            line = strip(p)
            label(line, name.replace("_", " ").title(), INK, 10, True).pack(side="left")
            read = label(line, "0000 → 0000", MUTED)
            read.pack(side="right")
            self.readouts.append(read)
            s = tk.Scale(
                p,
                from_=lo,
                to=hi,
                orient="horizontal",
                showvalue=False,
                length=270,
                bg=TEAL,
                troughcolor="#334553",
                highlightthickness=0,
                activebackground="white",
                bd=0,
                width=12,
                sliderlength=18,
                relief="flat",
            )
            s.set(val)
            s.pack(fill="x", pady=(0, 7))
            self.sliders.append(s)
        line = strip(p)
        button(line, "Open", lambda: self.sliders[-1].set(LIMITS[-1][0]))
        button(line, "Close", lambda: self.sliders[-1].set(LIMITS[-1][1]))
        line = strip(p)
        button(line, "Home", lambda: self.pose(HOME))
        button(line, "Above cube", lambda: self.pose([2048, 1757, 1942, 2677, 2048]))
        button(line, "Lower", lambda: self.pose([2048, 1602, 1856, 2436, 2048]))
        line = strip(p)
        self.pause = button(line, "Pause", self.toggle)
        self.reset = button(line, "Reset scene", self.restart)
        bar = strip(self)
        label(bar, "TASK  ", MUTED, 9, True).pack(side="left")
        self.task = tk.Entry(
            bar,
            bg=PANEL,
            fg=INK,
            disabledbackground=PANEL,
            disabledforeground=MUTED,
            insertbackground=INK,
            relief="flat",
            font=("DejaVu Sans", 11),
            width=34,
        )
        self.task.insert(0, "Pick up the red cube")
        self.task.pack(side="left", ipady=8, padx=(0, 12), fill="x", expand=True)
        self.record = button(bar, "●  Record", self.start, RED)
        self.record.config(disabledforeground=BG)
        self.save = button(bar, "Stop & save", self.finish, TEAL)
        self.drop = button(bar, "Discard", self.ask_drop)
        button(bar, "Open folder", lambda: subprocess.Popen(["xdg-open", str(root)]))
        self.export = button(bar, "Export LeRobot", self.convert)
        self.batch_panel()
        self.note = label(
            self,
            "Move the sliders or use Above cube → Lower → Close → Above cube. Let each move settle.",
            MUTED,
        )
        self.note.pack(fill="x", pady=4)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.buttons()

    def open_act(self):
        from act_panel import ActPanel

        if self.lab is None:
            self.lab = ActPanel(self)
        self.lab.deiconify()
        self.lab.lift()

    def view_home(self):
        self.cam.lookat[:] = (0.13, 0, 0.155)
        self.cam.distance = 0.65
        self.cam.azimuth = 125
        self.cam.elevation = -19

    def drag_start(self, e):
        self.xy = e.x, e.y

    def drag(self, e):
        self.cam.azimuth -= 0.45 * (e.x - self.xy[0])
        self.cam.elevation = max(-89, min(5, self.cam.elevation + 0.35 * (e.y - self.xy[1])))
        self.drag_start(e)

    def zoom(self, k):
        self.cam.distance = max(0.12, min(2, self.cam.distance * k))

    def pose(self, values):
        for i, v in enumerate(values):
            self.sliders[i].set(v)

    def buttons(self):
        active = self.take is not None
        for b in (self.record, self.reset, self.task):
            b.config(state="disabled" if active else "normal")
        for b in (self.save, self.drop):
            b.config(state="normal" if active else "disabled")
        busy = bool(self.worker or self.exporter or active)
        for widget in [self.generate_btn, *self.fields]:
            widget.config(state="disabled" if busy else "normal")
        self.stop_btn.config(state="normal" if self.worker else "disabled")
        self.open_btn.config(state="normal" if self.batch else "disabled")
        self.batch_export.config(state="normal" if self.batch and not busy else "disabled")
        if self.worker:
            self.record.config(state="disabled")
        self.pause.config(text="Resume" if self.paused else "Pause")
        self.export.config(state="disabled" if busy else "normal")

    def toggle(self):
        self.paused = not self.paused
        self.buttons()

    def restart(self):
        self.sim.reset()
        self.frame = 0
        self.pose(HOME)

    def start(self):
        if not self.task.get().strip():
            self.note.config(text="Enter a task before recording.")
            return
        self.take = Episode(self.root, self.task.get().strip())
        self.paused = False
        self.note.config(
            text="Recording both cameras, measured positions and commands. Pause freezes physics and capture."
        )
        self.buttons()

    def finish(self):
        if not self.take.count:
            self.discard()
            return
        path = self.take.finish()
        self.note.config(text=f"Saved {self.take.count} frames  /  {path.name}")
        self.take = None
        self.buttons()

    def ask_drop(self):
        if messagebox.askyesno("Discard", "Delete just the current unsaved take?"):
            self.discard()

    def discard(self):
        self.take.log.close()
        shutil.rmtree(self.take.path)
        self.take = None
        self.note.config(text="Take discarded. Saved episodes are unchanged.")
        self.buttons()

    def batch_panel(self):
        bar = strip(self)
        label(bar, "AUTO   /   RED CUBE    ", TEAL, 9, True).pack(side="left")
        self.fields = []
        for name, value in [("Episodes", 5), ("Seed", int(time.time()) % 1000000)]:
            label(bar, name, MUTED).pack(side="left", padx=5)
            field = tk.Entry(bar, width=8, bg=PANEL, fg=INK, insertbackground=INK, relief="flat")
            field.insert(0, str(value))
            field.pack(side="left", ipady=7, padx=(0, 10))
            self.fields.append(field)
        self.worker = None
        self.batch = next(
            (p for p in sorted(self.root.glob("batch-*"), reverse=True) if any(p.glob("episode-*"))), None
        )
        self.generate_btn = button(bar, "Generate", self.begin_batch, TEAL)
        self.stop_btn = button(bar, "Stop batch", self.stop_batch)
        self.open_btn = button(bar, "Open batch", lambda: subprocess.Popen(["xdg-open", str(self.batch)]))
        self.batch_export = button(bar, "Export batch", lambda: self.convert(self.batch))
        self.progress = label(
            self,
            "Randomized scenes   ·   Successful lifts only   ·   Separate from manual recordings",
            MUTED,
            9,
        )
        self.progress.pack(fill="x")

    def begin_batch(self):
        try:
            count, seed = [int(f.get()) for f in self.fields]
            if not 1 <= count <= 10000 or not 0 <= seed <= 2**32 - 1:
                raise ValueError
        except ValueError:
            self.progress.config(text="Enter 1–10000 episodes and an integer seed between 0 and 4294967295.")
            return
        if count >= 100 and not messagebox.askyesno(
            "Large batch", f"Generate {count} episodes? This may use several GB of disk space."
        ):
            return
        self.batch = self.root / datetime.now().strftime("batch-%Y%m%d-%H%M%S-%f")
        self.batch.mkdir()
        self.batch_log = self.batch.with_suffix(".log")
        with self.batch_log.open("w") as stream:
            self.worker = subprocess.Popen(
                [
                    sys.executable,
                    str(HERE / "generate.py"),
                    "--output",
                    str(self.batch),
                    "--episodes",
                    str(count),
                    "--seed",
                    str(seed),
                ],
                stdout=stream,
                stderr=subprocess.STDOUT,
            )
        self.progress.config(
            text=f"Generating {count} picks in a separate simulation. Manual camera views stay live."
        )
        self.buttons()
        self.after(500, self.poll_batch)

    def stop_batch(self):
        (self.batch / "STOP").touch()
        self.progress.config(text="Stopping… successful episodes will be retained.")
        self.stop_btn.config(state="disabled")

    def poll_batch(self):
        code = self.worker.poll()
        lines = self.batch_log.read_text(errors="replace").splitlines()
        if code is None:
            if len(lines) > 1:
                self.progress.config(text=lines[-1][:120])
            self.after(500, self.poll_batch)
            return
        self.worker = None
        total = sum(1 for _ in self.batch.glob("episode-*"))
        result = (
            "Error: see " + self.batch_log.name
            if code
            else ("Stopped" if (self.batch / "STOP").exists() else "Complete")
        )
        self.progress.config(text=f"{result}   ·   {total} saved   ·   {self.batch.name}")
        self.buttons()

    def convert(self, folder=None):
        folder = folder or self.root
        if not any(folder.glob("episode-*")):
            self.note.config(text="Save an episode before exporting.")
            return
        python = HERE / ".venv-export/bin/python"
        if not python.exists():
            self.note.config(text="See README: install the optional export environment first.")
            return
        self.dest = folder / datetime.now().strftime("lerobot-%Y%m%d-%H%M%S")
        self.log = (folder / "export.log").open("w")
        self.exporter = subprocess.Popen(
            [str(python), str(HERE / "export_studio.py"), str(self.dest)],
            stdout=self.log,
            stderr=subprocess.STDOUT,
        )
        self.buttons()
        self.note.config(text="Exporting selected folder locally…")
        self.after(500, self.check_export)

    def check_export(self):
        code = self.exporter.poll()
        if code is None:
            self.after(500, self.check_export)
            return
        self.log.close()
        self.exporter = None
        self.buttons()
        self.note.config(
            text="Export failed. See export.log in the recordings folder."
            if code
            else f"LeRobot dataset saved: {self.dest}"
        )

    def show(self, name, pixels):
        box = self.feeds[name]
        w, h = box.winfo_width(), box.winfo_height()
        img = Image.fromarray(pixels)
        scale = min(w / img.width, h / img.height)
        img = img.resize(
            (max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.Resampling.BILINEAR
        )
        box.photo = ImageTk.PhotoImage(img)
        box.coords("feed", w // 2, h // 2)
        box.itemconfigure("feed", image=box.photo)

    def tick(self):
        s = self.sim
        mujoco.mj_forward(s.model, s.data)
        obs = s.get_observation()
        s.renderer.update_scene(s.data, camera=self.cam)
        self.show("orbit", s.renderer.render())
        for cam in s.cameras:
            self.show(cam, obs[cam])
        target = {k: v.get() for k, v in zip(KEYS, self.sliders, strict=True)}
        for k, r in zip(KEYS, self.readouts, strict=True):
            r.config(text=f"{obs[k]:.0f} → {target[k]}")
        if not self.paused:
            if self.take:
                self.take.add(obs, target, s.data.time)
            # Alternate 16/17 physics ticks for exactly 30 samples per simulated second.
            rate = 1 / (FPS * s.dt)
            s.substeps = round((self.frame + 1) * rate) - round(self.frame * rate)
            s.send_action(target)
            self.frame += 1
        text = "PAUSED" if self.paused else "LIVE"
        if self.take:
            text += f"    ● REC   {self.take.count / FPS:.1f} s   /   {self.take.count} frames"
        self.status.config(text=f"{text}     ·     SIM  {s.data.time:.1f} s", fg=RED if self.take else TEAL)

    def loop(self):
        start = time.monotonic()
        try:
            self.tick()
        except OSError as exc:
            self.paused = True
            if self.take:
                self.take.log.close()
                self.take = None
            self.buttons()
            messagebox.showerror(
                "Capture stopped", f"{exc}\nPartial capture retained in the hidden .take folder."
            )
        self.job = self.after(max(1, round(1000 * (1 / FPS - time.monotonic() + start))), self.loop)

    def close(self):
        if self.lab and self.lab.proc:
            self.open_act()
            messagebox.showinfo(
                "ACT running",
                "Stop the active job or wait for it to finish before closing Studio.",
                parent=self.lab,
            )
            return
        if self.worker:
            if messagebox.askyesno(
                "Generation running", "Stop generation? Close again after the batch stops."
            ):
                self.stop_batch()
            return
        if self.take:
            choice = messagebox.askyesnocancel("Recording", "Save before closing? No discards this take.")
            if choice is None:
                return
            if choice:
                self.finish()
            else:
                self.discard()
        if self.job:
            self.after_cancel(self.job)
        self.sim.close()
        self.destroy()


if __name__ == "__main__":
    app = Studio()
    app.after(50, app.loop)
    app.mainloop()
