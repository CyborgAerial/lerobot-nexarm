"""Training and live evaluation window for NexArm Studio."""

import json
import subprocess
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, ttk

from PIL import Image, ImageTk
from studio import BG, HERE, INK, MUTED, PANEL, RED, TEAL, button, label, strip


class ActPanel(tk.Toplevel):
    def __init__(self, studio):
        super().__init__(studio)
        self.title("NexArm Studio   /   ACT training & evaluation")
        self.protocol("WM_DELETE_WINDOW", self.withdraw)
        self.configure(bg=BG, padx=18, pady=12)
        self.root = studio.root
        self.runs = self.root / "act"
        self.runs.mkdir(exist_ok=True)
        self.proc = None
        self.dest = self.runs
        self.photo = None
        self.dataset = tk.StringVar()
        self.policy = tk.StringVar()
        self.message = tk.StringVar(
            value="Choose a generated batch or its LeRobot export. All jobs run locally."
        )
        head = strip(self)
        label(head, "ACT   /   Policy lab", INK, 16, True).pack(side="left")
        label(head, "SIMULATION ONLY    •    2 CAMERAS    /    6 JOINTS", TEAL, 9, True).pack(side="right")
        self.selectors = []
        for title, var in [("Dataset", self.dataset), ("Policy", self.policy)]:
            row = strip(self)
            caption = label(row, title, MUTED, 10, True)
            caption.config(width=9)
            caption.pack(side="left")
            combo = ttk.Combobox(row, textvariable=var, state="readonly", width=78, postcommand=self.refresh)
            combo.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=4)
            choose = button(row, "Browse…", lambda v=var: self.choose(v))
            self.selectors.append((combo, choose))
        self.refresh()
        controls = strip(self)
        self.steps, self.batch, self.trials, self.seed = [
            tk.StringVar(value=str(x)) for x in (500, 8, 3, 9001)
        ]
        self.entries = []
        for title, var in [
            ("Steps", self.steps),
            ("Batch", self.batch),
            ("Trials", self.trials),
            ("Seed", self.seed),
        ]:
            label(controls, title, MUTED).pack(side="left")
            entry = tk.Entry(
                controls, textvariable=var, width=7, bg=PANEL, fg=INK, insertbackground=INK, relief="flat"
            )
            entry.pack(side="left", ipady=7, padx=(5, 12))
            self.entries.append(entry)
        self.train = button(controls, "Train ACT", lambda: self.start("train"), TEAL)
        self.watch = button(controls, "▶  Watch trials", lambda: self.start("evaluate"))
        self.stop = button(controls, "Stop", self.cancel, RED)
        button(controls, "Run folder", lambda: subprocess.Popen(["xdg-open", str(self.dest)]))
        self.bar = ttk.Progressbar(self, mode="determinate")
        self.bar.pack(fill="x", pady=(7, 4))
        status = label(self, "", INK, 10, True)
        status.config(textvariable=self.message, wraplength=930)
        status.pack(fill="x", pady=4)
        self.screen = tk.Canvas(self, width=896, height=448, highlightthickness=0, bg=PANEL)
        self.screen.pack(fill="both", expand=True)
        self.screen.bind("<Configure>", lambda e: self.draw())
        self.points = []
        self.mode = ""
        self.view = None
        self.hint = label(
            self,
            "Watch trials uses the selected checkpoint, not the scripted demonstration controller.",
            MUTED,
            9,
        )
        self.hint.pack(fill="x", pady=(7, 0))
        self.enable()

    def refresh(self):
        batches = [p for p in self.root.glob("batch-*") if any(p.glob("episode-*"))]
        exports = [p.parent.parent for p in self.root.glob("batch-*/lerobot-*/meta/info.json")]
        policies = [p.parent for p in self.runs.glob("*/policy/studio.json")]
        for (combo, _), var, items in zip(
            self.selectors, [self.dataset, self.policy], [batches + exports, policies], strict=True
        ):
            paths = [str(p) for p in sorted(items, key=lambda p: p.stat().st_mtime, reverse=True)]
            if var.get() and var.get() not in paths:
                paths.insert(0, var.get())
            combo.config(values=paths)
            if not var.get() and paths:
                var.set(paths[0])
            combo.xview_moveto(1)

    def choose(self, var):
        path = filedialog.askdirectory(
            parent=self, initialdir=self.root if var is self.dataset else self.runs
        )
        if path:
            var.set(path)
            self.refresh()

    def enable(self):
        state = "disabled" if self.proc else "normal"
        for control in [self.train, self.watch, *self.entries]:
            control.config(state=state)
        for combo, b in self.selectors:
            combo.config(state="disabled" if self.proc else "readonly")
            b.config(state=state)
        self.stop.config(state="normal" if self.proc else "disabled")

    def start(self, mode):
        source = self.dataset.get() if mode == "train" else self.policy.get()
        path = Path(source)
        valid = (
            any(path.glob("episode-*/info.json")) or (path / "meta/info.json").is_file()
            if mode == "train"
            else (path / "studio.json").is_file()
        )
        if not source or not valid:
            self.message.set(
                "Select a Studio batch or export."
                if mode == "train"
                else "Select a trained Studio policy folder first."
            )
            return
        try:
            steps, batch, trials, seed = [
                int(v.get()) for v in (self.steps, self.batch, self.trials, self.seed)
            ]
            if not (1 <= steps <= 1000000 and 1 <= batch <= 64 and 1 <= trials <= 1000 and 0 <= seed < 2**32):
                raise ValueError
        except ValueError:
            self.message.set("Steps 1–1000000  /  Batch 1–64  /  Trials 1–1000  /  Seed 0–4294967295")
            return
        python = HERE / ".venv-export/bin/python"
        if not python.exists():
            self.message.set("Install requirements-export.txt in .venv-export first.")
            return
        self.dest = self.runs / (mode + datetime.now().strftime("-%Y%m%d-%H%M%S-%f"))
        self.dest.mkdir()
        args = [steps, batch, seed] if mode == "train" else [trials, seed]
        with (self.dest / "worker.log").open("w") as log:
            self.proc = subprocess.Popen(
                [str(python), str(HERE / "act_worker.py"), mode, source, str(self.dest), *map(str, args)],
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        self.mode = mode
        self.points = []
        self.view = None
        self.stamp = 0
        self.last = None
        self.hint.config(
            text="Normalized action L1  /  Lower training loss does not guarantee a successful grasp."
            if mode == "train"
            else "WORKSPACE   /   FRONT + WRIST     •     Success: both pads hold the cube ≥50 mm above its start for 10 consecutive frames."
        )
        self.bar.config(maximum=steps if mode == "train" else trials * 180, value=0)
        self.message.set("Starting local ACT worker…")
        self.draw()
        self.enable()
        self.after(80, self.poll)

    def cancel(self):
        (self.dest / "STOP").touch()
        self.stop.config(state="disabled")
        self.message.set("Stopping…")

    def poll(self):
        code = self.proc.poll()
        status = self.dest / "status.json"
        live = self.dest / "view.jpg"
        if status.exists():
            row = json.loads(status.read_text())
            self.bar.config(value=row.get("step", 0))
            self.message.set(row["text"])
            if "loss" in row and row["step"] != self.last:
                self.last = row["step"]
                self.points.append(row["loss"])
                self.draw()
        if live.exists() and live.stat().st_mtime_ns != self.stamp:
            self.stamp = live.stat().st_mtime_ns
            with Image.open(live) as img:
                self.view = img.copy()
            self.draw()
        if code is None:
            self.after(65, self.poll)
            return
        self.proc = None
        if code:
            lines = (self.dest / "worker.log").read_text(errors="replace").splitlines()
            self.message.set(
                "See Run folder / worker.log   ·   " + (lines[-1][:100] if lines else "Worker exited")
            )
        elif (self.dest / "STOP").exists():
            self.message.set("Stopped. Previous policies and completed trials are retained.")
        elif self.mode == "train":
            self.policy.set(str(self.dest / "policy"))
            self.refresh()
        self.enable()

    def draw(self):
        c = self.screen
        c.delete("all")
        w = max(2, c.winfo_width())
        h = max(2, c.winfo_height())
        if self.view:
            scale = min(w / 960, h / 480)
            self.photo = ImageTk.PhotoImage(self.view.resize((int(960 * scale), int(480 * scale))))
            c.create_image(w / 2, h / 2, image=self.photo)
        elif self.points:
            cap = max(0.001, max(self.points) * 1.05)
            for i in range(6):
                y = 34 + (h - 70) * i / 5
                c.create_line(65, y, w - 30, y, fill="#344653")
                c.create_text(34, y, text=f"{cap * (1 - i / 5):.3f}", fill=MUTED)
            pts = [
                (65 + i * (w - 95) / max(1, len(self.points) - 1), 34 + (1 - v / cap) * (h - 70))
                for i, v in enumerate(self.points)
            ]
            if len(pts) > 1:
                c.create_line(*pts, fill=TEAL, width=2)
            c.create_text(w / 2, h - 15, text="TRAINING STEPS   →", fill=MUTED)
        else:
            c.create_text(
                w / 2,
                h / 2 - 20,
                text="Train ACT   →   Watch trials",
                fill=INK,
                font=("DejaVu Sans", 17, "bold"),
            )
            c.create_text(
                w / 2, h / 2 + 18, text="Training loss and live randomized grasps appear here.", fill=MUTED
            )
