"""Dependency-free HTTP backend for the NexArm web dashboard (stdlib only).

Runs in the `nexarm` conda env (imports the Hiwonder fork). Launches the repo
scripts (teleoperate / rollout / dryrun / snapshot / torque_off) as subprocesses
and serializes arm access so only one robot command runs at a time — two
processes opening COM6 simultaneously is how the arm jams.

Deliberately SAFE defaults (matches the skill's hard rules):
  - "Hold" sends NO position write (a startup read can be a 0/4095 rail that
    would slam the base); it just keeps the current goal / halts.
  - Rollout always uses --strategy base --return_to_initial_position=false.
  - No script here ever writes HORN_OFFSET. Offsets are read-only.
  - Teleop / rollout / snapshot / pose are mutually exclusive (job lock).

Endpoints (all /api):
  GET  /status          ports, cams, active job, movement library, recent caps
  POST /teleop {on,..}  start/stop the teleoperate subprocess
  POST /rollout         run rollout on the pick3 checkpoint (--strategy base)
  POST /dryrun          run dryrun_policy at current pose (no moves)
  POST /snapshot        grab one front+wrist still into web/caps/
  POST /hold            keep current pose (never writes a goal)
  POST /release         torque-off the follower (holds it limp briefly)
  POST /pose            read the follower joint ticks (only when idle)
  POST /cancel          stop the active job
  GET  /cap/<name>      serve a captured still

Usage: python web/server.py [--port 8000] [--host 127.0.0.1]
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

REPO = Path(__file__).resolve().parents[1]   # lerobot-nexarm
WEB = Path(__file__).resolve().parent
CAPS = WEB / "caps"
CAPS.mkdir(exist_ok=True)

# Jobs run with the interpreter that runs this server, which must be the
# `nexarm` env python — so there is no per-user path to edit on a new laptop
# (see hermes/SETUP-WINDOWS.md, or SETUP-UBUNTU.md on Linux).
CONDA_PY = Path(sys.executable)
# Machine-specific defaults — override on the command line instead of editing this
# file (run_dashboard.bat passes flags through):
#   python web/server.py --follower-port COM4 --leader-port COM5 --front-cam 1 --wrist-cam 0
FOLLOWER_PORT = "COM6"
LEADER_PORT = "COM7"
FRONT_CAM, WRIST_CAM = 1, 0     # re-check with scripts/camera_snapshot.py after any replug
PICK3 = "outputs/train/nexarm_act_pick3/checkpoints/last/pretrained_model"

# Named, safe poses: (joint name -> tick). Only joints you set move; the rest
# hold. Full pickup-home pose from the pick3 recordings (mid-range elbow).
NAMED_POSES = {
    "pickup_home": {"pan": 2355, "lift": 1518, "elbow": 994, "wflex": 2592, "wroll": 2414, "grip": 1195},
    "park_reach": {"elbow": 1600, "wflex": 2900},
}
PICKUP_HOME = dict(NAMED_POSES["pickup_home"])

# --- user-defined poses, saved from the dashboard -------------------------
# A saved pose is a read-back goal, so the read has to be trustworthy: every
# joint must be off its rails before it is allowed to become a pose.
POSES_FILE = Path(__file__).resolve().parent / "user_poses.json"
JOINT_ORDER = ("pan", "lift", "elbow", "wflex", "wroll", "grip")
# elbow floor is ~544 on this arm (mechanical stop), the others ~0/4095 rails.
JOINT_RANGE = {"pan": (80, 4015), "lift": (80, 4015), "elbow": (560, 4035),
               "wflex": (80, 4015), "wroll": (80, 4015), "grip": (80, 4015)}


def load_user_poses() -> dict:
    try:
        raw = json.loads(POSES_FILE.read_text())
    except FileNotFoundError:
        return {}
    except Exception:
        return {}
    out = {}
    for name, ticks in (raw or {}).items():
        if isinstance(ticks, dict) and all(j in ticks for j in JOINT_ORDER):
            try:
                out[str(name)] = {j: int(ticks[j]) for j in JOINT_ORDER}
            except (TypeError, ValueError):
                continue
    return out


USER_POSES = load_user_poses()
NAMED_POSES.update(USER_POSES)


def check_pose(ticks: dict):
    """Return an error string if any joint sits on/near a rail, else None."""
    for joint, (lo, hi) in JOINT_RANGE.items():
        t = ticks.get(joint)
        if t is None:
            return f"missing {joint}"
        if not lo <= int(t) <= hi:
            return f"{joint}={t} is outside the safe band {lo}..{hi} (arm on a rail)"
    return None
GO_SCRIPT = "examples/nexarm/go_to_pose.py"
GRIPPER_SCRIPT = "examples/nexarm/gripper.py"
GRIPPER_OPEN = 1200   # jaws apart; pick3 open value is 1195
GRIPPER_CLOSE = 2780  # jaws commanded together; stalls on whatever is between

_lock = threading.Lock()
_active = {"job": None}
JOBS_DIR = Path(__file__).resolve().parent / "jobs"   # persisted job logs + meta
JOBS_DIR.mkdir(exist_ok=True)


def _load_history() -> list[dict]:
    """Completed jobs, newest first (name, id, rc, started, log path)."""
    import re
    out = []
    for meta in JOBS_DIR.glob("*.json"):
        try:
            d = json.loads(meta.read_text(encoding="utf-8"))
            out.append(d)
        except Exception:
            continue
    out.sort(key=lambda d: d.get("started", 0), reverse=True)
    return out


class Job:
    def __init__(self, name: str, cmd: list[str], cwd: Path, started: float = None):
        self.id = f"{int(time.time()*1000)}"
        self.name = name
        self.cmd = cmd
        self.started = started if started is not None else time.time()
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self.proc = subprocess.Popen(
            cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=flags)
        self.buf = b""
        self.done = False
        self.rc = None
        self.mtx = threading.Lock()
        # log file we will persist to
        self.logfile = JOBS_DIR / f"{self.id}.log"
        self.metafile = JOBS_DIR / f"{self.id}.json"
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self):
        with open(self.logfile, "wb") as lam_fh:
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    break
                lam_fh.write(line)
                lam_fh.flush()
                with self.mtx:
                    self.buf += line
                    self.buf = self.buf[-64_000:]
        self.proc.wait()
        with self.mtx:
            self.done = True
            self.rc = self.proc.returncode
        # persist metadata alongside the log so it survives server restart
        meta = {
            "id": self.id, "name": self.name, "rc": self.rc,
            "started": self.started, "ended": time.time(),
            "cmd": self.cmd, "log": self.logfile.name,
        }
        try:
            self.metafile.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            with _lock:
                hist = _load_history()
                if hist:
                    hist = [h for h in hist if h.get("id") != self.id]
                # cheap cap: keep newest 30
                hist.append(meta)
                for stale in sorted(hist, key=lambda d: d.get("started", 0))[:-30]:
                    (JOBS_DIR / stale.get("log", "")).unlink(missing_ok=True)
                    (JOBS_DIR / f"{stale['id']}.json").unlink(missing_ok=True)
        except Exception:
            pass

    def tail(self, n: int = 50) -> list[str]:
        with self.mtx:
            return self.buf.decode("utf-8", "replace").splitlines()[-n:]

    def running(self) -> bool:
        return self.proc.poll() is None

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()


ARM_SCRIPTS = ("examples/nexarm/teleoperate.py", "examples/nexarm/rollout.py",
               "examples/nexarm/dryrun_policy.py", "examples/nexarm/go_to_pose.py")
ARM_DRIVERS = ("teleoperate.py", "rollout.py", "dryrun_policy.py", "go_to_pose.py",
               "torque_off.py")


def arm_script_pids() -> list[int]:
    """PIDs of arm-driving scripts, including ones this server did not spawn.

    A child started before a server restart keeps the bus and keeps driving the
    arm, but it is not in _active. HOLD and Cancel must reach those too.
    """
    pids: list[int] = []
    proc = Path("/proc")
    if not proc.is_dir():
        return pids
    me = os.getpid()
    for ent in proc.iterdir():
        if not ent.name.isdigit() or int(ent.name) == me:
            continue
        try:
            cmd = (ent / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if any(s in cmd for s in ARM_SCRIPTS):
            pids.append(int(ent.name))
    return pids


def _sigint(pid: int) -> bool:
    try:
        os.kill(pid, signal.SIGINT)
        return True
    except OSError:
        return False


def do_hold() -> dict:
    """HOLD = stop whatever is driving the arm and write no goal.

    SIGINT first so teleop/rollout unwind the way Ctrl+C does (the scripts hold
    the last commanded pose), then SIGTERM for anything that ignored it.
    """
    stopped: list[str] = []
    with _lock:
        j = _active.get("job")
    tracked = j if (j and j.running()) else None
    if tracked:
        stopped.append(tracked.name)
        _sigint(tracked.proc.pid)
    else:
        for pid in arm_script_pids():
            if _sigint(pid):
                stopped.append(f"pid {pid}")
    deadline = time.time() + 6.0
    while time.time() < deadline:
        if tracked and not tracked.running():
            break
        if not tracked and not arm_script_pids():
            break
        time.sleep(0.1)
    if tracked:
        if tracked.running():
            tracked.stop()
            stopped.append(f"(forced {tracked.name})")
        with _lock:
            if _active.get("job") is tracked:
                _active["job"] = None
    for pid in arm_script_pids():
        try:
            os.kill(pid, signal.SIGTERM)
            stopped.append(f"(forced pid {pid})")
        except OSError:
            pass
    if stopped:
        msg = ("hold: stopped " + ", ".join(stopped) +
               " — arm holds its current pose, no goal written")
    else:
        msg = "hold: nothing running, no goal written (kept current pose)"
    return {"ok": True, "message": msg, "job": None}


def movements() -> list[dict]:
    return [
        {"name": "Pick up the screwdriver (ACT rollout)",
         "desc": "Run the trained pick3 policy live: hold start, reach, close on handle, lift clear, carry.",
         "kind": "rollout",
         "script": "examples/nexarm/rollout.py",
         "args": ["--follower-port", FOLLOWER_PORT, "--policy-path", PICK3,
                  "--front-cam", str(FRONT_CAM), "--wrist-cam", str(WRIST_CAM),
                  "--fps", "30", "--strategy", "base", "--duration", "30"]},
        {"name": "Dryrun (preview, no arm moves)",
         "desc": "Read pose + both cams, print the first action chunk, save a still. Safe.",
         "kind": "dryrun",
         "script": "examples/nexarm/dryrun_policy.py",
         "args": ["--follower-port", FOLLOWER_PORT, "--policy-path", PICK3,
                  "--front-cam", str(FRONT_CAM), "--wrist-cam", str(WRIST_CAM), "--fps", "30"]},
        {"name": "Snapshot cameras",
         "desc": "Grab one front + wrist still and show them in the dashboard.",
         "kind": "snapshot",
         "script": "web/cam_snapshot.py",
         "args": ["--front-cam", str(FRONT_CAM), "--wrist-cam", str(WRIST_CAM)]},
        {"name": "Release torque (go limp)",
         "desc": "Power off the follower servos so it falls limp. 12 V stays on; be ready to catch.",
         "kind": "release",
         "script": "examples/nexarm/torque_off.py",
         "args": ["--follower-port", FOLLOWER_PORT, "--hold-sec", "3"]},
        {"name": "Hold current pose (safe stop)",
         "desc": "No goal written. Keeps the follower where it is. Use before/after any job.",
         "kind": "hold",
         "script": None, "args": []},
        {"name": "Open gripper (place a tool)",
         "desc": f"Jaws apart to {GRIPPER_OPEN}. Only the gripper moves; the arm holds the pose it is in — use this to drop a tool into the jaws.",
         "kind": "gripper", "action": "open", "btn": "Open gripper",
         "script": GRIPPER_SCRIPT, "args": []},
        {"name": "Close gripper (grip the tool)",
         "desc": f"Jaws drive together to {GRIPPER_CLOSE} and stall on whatever is between them; a stall counts as gripping. Pose unchanged.",
         "kind": "gripper", "action": "close", "btn": "Close gripper",
         "script": GRIPPER_SCRIPT, "args": []},
        {"name": "Go to pickup-home pose",
         "desc": "Stepped, bounded move to the recorded pick3 start (mid-range elbow, open gripper). Hold only; torque stays on.",
         "kind": "goto",
         "pose": "pickup_home",
         "script": GO_SCRIPT,
         "args": []},
    ] + [
        {"name": "Go to " + nm.replace("_", " ").title() + " pose",
         "desc": "Your saved pose " + nm + " = " + "/".join(str(USER_POSES[nm][j]) for j in JOINT_ORDER)
                 + ". Stepped, bounded move; torque stays on.",
         "kind": "goto", "pose": nm, "script": GO_SCRIPT, "args": []}
        for nm in sorted(USER_POSES)
    ]


def goto_args(name: str) -> list[str]:
    # go_to_pose.py parses the LONG LeRobot joint names (--shoulder_pan, ...),
    # while NAMED_POSES keys are short (pan, lift, ...). Map short -> long.
    long = {"pan": "shoulder_pan", "lift": "shoulder_lift", "elbow": "elbow_flex",
            "wflex": "wrist_flex", "wroll": "wrist_roll", "grip": "gripper"}
    args = ["--follower-port", FOLLOWER_PORT]
    for joint, tick in NAMED_POSES[name].items():
        args += [f"--{long.get(joint, joint)}", str(tick)]
    return args


def gripper_args(action: str) -> list[str]:
    return ["--follower-port", FOLLOWER_PORT, "--action", action,
            "--open", str(GRIPPER_OPEN), "--close", str(GRIPPER_CLOSE)]


def active_job():
    j = _active["job"]
    if j is None:
        return {"id": None, "name": None, "running": False, "rc": None, "tail": []}
    running = j.running()
    if not running:
        _active["job"] = None
    return {"id": j.id, "name": j.name, "running": running, "rc": j.rc, "tail": j.tail(50)}


def submit(name: str, script, args) -> dict:
    with _lock:
        j = _active["job"]
        if j is not None and j.running():
            return {"ok": False, "error": f"arm busy with {j.name}", "http": 409}
        if not script:
            return {"ok": True, "message": "hold: no command issued (kept current pose)", "job": None}
        if not CONDA_PY.exists():
            return {"ok": False, "error": f"conda python not found: {CONDA_PY}", "http": 500}
        cmd = [str(CONDA_PY), str(REPO / script)] + args
        job = Job(name, cmd, REPO)
        _active["job"] = job
        return {"ok": True, "job": {"id": job.id, "name": name, "cmd": " ".join(cmd)}}


def do_pose():
    with _lock:
        j = _active["job"]
        if j is not None and j.running():
            return {"ok": False, "error": "arm busy (no pose while a job runs)", "http": 409}
    try:
        from lerobot.motors.nexarm import NexArmMotorsBus
        from lerobot.motors.nexarm.nexarm import JOINT_NAMES
        bus = NexArmMotorsBus(port=FOLLOWER_PORT)
        bus.connect()
        try:
            bus.enter_lerobot_mode()
            pose = bus.read_positions(retries=10)
        finally:
            bus.disconnect()
        return {"ok": True, "pose": {n: int(p) for n, p in zip(JOINT_NAMES, pose)}}
    except Exception as e:
        return {"ok": False, "error": f"pose read failed: {e}", "http": 500}


LONG_TO_SHORT = {"shoulder_pan": "pan", "shoulder_lift": "lift", "elbow_flex": "elbow",
                 "wrist_flex": "wflex", "wrist_roll": "wroll", "gripper": "grip"}


def do_save_pose(name) -> dict:
    """Save the arm's CURRENT pose as a named pose (e.g. a new home)."""
    name = "".join(c for c in str(name or "home").strip().lower().replace(" ", "_")
                   if c.isalnum() or c == "_")[:24]
    if not name:
        return {"ok": False, "error": "pose needs a name", "http": 400}
    st = active_job()
    if st["running"]:
        return {"ok": False, "http": 409,
                "error": f"arm busy with {st['name']} — press Hold first, then save"}
    res = do_pose()
    if not res.get("ok"):
        return res
    ticks = {LONG_TO_SHORT[k]: int(v) for k, v in res["pose"].items() if k in LONG_TO_SHORT}
    err = check_pose(ticks)
    if err:
        return {"ok": False, "http": 409, "pose": ticks,
                "error": f"not saving {name}: {err} — move the arm off the stop and retry"}
    USER_POSES[name] = ticks
    NAMED_POSES[name] = ticks
    try:
        POSES_FILE.write_text(json.dumps(USER_POSES, indent=2, sort_keys=True) + "\n")
    except Exception as e:
        return {"ok": False, "http": 500, "error": f"{name} kept in memory only, write failed: {e}"}
    return {"ok": True, "name": name, "pose": ticks,
            "message": f"saved {name} = " + "/".join(str(ticks[j]) for j in JOINT_ORDER)}


def do_delete_pose(name) -> dict:
    """Remove a user-saved pose. Built-in poses (pickup_home, park_reach) are not deletable."""
    name = str(name or "").strip().lower().replace(" ", "_")
    if name in ("pickup_home", "park_reach") or name not in USER_POSES:
        return {"ok": False, "http": 404,
                "error": f"no user pose {name!r} (deletable: {sorted(USER_POSES) or 'none'})"}
    USER_POSES.pop(name, None)
    NAMED_POSES.pop(name, None)
    try:
        POSES_FILE.write_text(json.dumps(USER_POSES, indent=2, sort_keys=True) + "\n")
    except Exception as e:
        return {"ok": False, "http": 500, "error": f"removed from memory, write failed: {e}"}
    return {"ok": True, "name": name, "message": f"deleted {name}"}


def status():
    ports = []
    try:
        import serial.tools.list_ports as lp
        ports = [f"{p.device}|{p.description}" for p in lp.comports()]
    except Exception as e:
        ports = [f"serial err: {e}"]
    caps = sorted(CAPS.glob("*.jpg"), key=lambda p: p.stat().st_mtime)
    stamp = {}
    for label in ("front", "wrist"):
        p = CAPS / f"latest_{label}.jpg"
        stamp[label] = int(p.stat().st_mtime) if p.exists() else 0
    return {
        "ports": ports, "follower": FOLLOWER_PORT, "leader": LEADER_PORT,
        "cams": {"front": FRONT_CAM, "wrist": WRIST_CAM},
        # newest first, by mtime (alphabetical order put every wrist_* last, so the
        # strip showed wrist stills only); latest_*.jpg is the same image, skip it
        "recent_caps": [c.name for c in caps if not c.name.startswith("latest_")][-6:],
        "caps_at": stamp,
        "job": active_job(), "movements": movements(),
    }


# --------------------------------------------------------------------------- #
# Routing                                                                      #
# --------------------------------------------------------------------------- #
def _read_body(h):
    length = int(h.headers.get("Content-Length") or 0)
    if length:
        return json.loads(h.rfile.read(length).decode("utf-8") or "{}")
    return {}


def route(h, method: str, path: str, body: dict):
    if path == "/":
        return {"__file": WEB / "index.html", "ctype": "text/html"}
    if method == "GET" and path == "/api/status":
        return status()
    if method == "GET" and path == "/api/history":
        hist = _load_history()
        # attach a short log tail per job for the panel
        for h in hist:
            lp = JOBS_DIR / h.get("log", "")
            try:
                tail = lp.read_bytes().decode("utf-8", "replace").splitlines()[-30:]
            except Exception:
                tail = []
            h["tail"] = tail
            h["dur_s"] = round(h.get("ended", h.get("started", 0)) - h.get("started", 0), 1)
        return {"history": hist}
    if method == "GET" and path == "/api/history/{jid}":
        jid = unquote(path.rsplit("/", 1)[-1])
        lp = JOBS_DIR / f"{jid}.log"
        if not lp.exists():
            return {"ok": False, "error": "no such job log", "http": 404}
        return {"ok": True, "id": jid, "log": lp.read_bytes().decode("utf-8", "replace")}
    if method == "GET" and path == "/api/movements":
        return {"movements": movements()}
    if method == "GET" and (path.startswith("/cap/") or path.startswith("/api/cap/")):
        # index.html builds its image URLs as `${API}cap/...` (= /api/cap/...) while the
        # documented route is /cap/<name>; accept both so neither side can 404 the pane
        return {"__file": CAPS / unquote(path.split("/")[-1]), "ctype": "image/jpeg"}
    if method == "POST" and path == "/api/teleop":
        on = bool(body.get("on"))
        j = _active["job"]
        if on:
            if j is not None and j.running():
                return {"ok": False, "error": f"arm busy with {j.name}", "http": 409}
            return submit("teleop", "examples/nexarm/teleoperate.py",
                          ["--follower-port", FOLLOWER_PORT, "--leader-port", LEADER_PORT,
                           "--front-cam", str(FRONT_CAM), "--wrist-cam", str(WRIST_CAM),
                           "--fps", "30", "--no-display"])
        else:
            if j and j.running() and "teleop" in j.name:
                j.stop()
            return {"ok": True, "message": "teleop stopped/standby"}
    if method == "POST" and path == "/api/rollout":
        return submit("rollout", "examples/nexarm/rollout.py",
                      ["--follower-port", FOLLOWER_PORT, "--policy-path", PICK3,
                       "--front-cam", str(FRONT_CAM), "--wrist-cam", str(WRIST_CAM),
                       "--fps", "30", "--strategy", "base", "--duration", "30"])
    if method == "POST" and path == "/api/dryrun":
        return submit("dryrun", "examples/nexarm/dryrun_policy.py",
                      ["--follower-port", FOLLOWER_PORT, "--policy-path", PICK3,
                       "--front-cam", str(FRONT_CAM), "--wrist-cam", str(WRIST_CAM), "--fps", "30"])
    if method == "POST" and path == "/api/snapshot":
        return submit("snapshot", "web/cam_snapshot.py",
                      ["--front-cam", str(FRONT_CAM), "--wrist-cam", str(WRIST_CAM)])
    if method == "POST" and path == "/api/release":
        return submit("release", "examples/nexarm/torque_off.py",
                      ["--follower-port", FOLLOWER_PORT, "--hold-sec", "3"])
    if method == "POST" and path == "/api/hold":
        return do_hold()
    if method == "GET" and path == "/api/poses":
        return {"ok": True, "poses": NAMED_POSES, "user": sorted(USER_POSES),
                "pickup_home": PICKUP_HOME}
    if method == "POST" and path == "/api/poses/save":
        return do_save_pose(body.get("name"))
    if method == "POST" and path == "/api/poses/delete":
        return do_delete_pose(body.get("name"))
    if method == "POST" and path == "/api/goto":
        name = body.get("pose") or body.get("name")
        if name and name in NAMED_POSES:
            return submit("goto:" + name, GO_SCRIPT, goto_args(name))
        # allow ad-hoc joint goals: {"pan":1234,"elbow":1800}
        joints = {k: v for k, v in body.items() if k in ("pan", "lift", "elbow", "wflex", "wroll", "grip")
                  and isinstance(v, (int, float))}
        if joints:
            args = ["--follower-port", FOLLOWER_PORT]
            for j, t in joints.items():
                args += [f"--{j}", str(int(t))]
            return submit("goto:custom", GO_SCRIPT, args)
        return {"ok": False, "error": "goto needs pose name or joint goals", "http": 400}
    if method == "POST" and path == "/api/gripper":
        action = str(body.get("action") or "").strip().lower()
        if action not in ("open", "close"):
            return {"ok": False, "error": "gripper needs action: open|close", "http": 400}
        return submit("gripper:" + action, GRIPPER_SCRIPT, gripper_args(action))
    if method == "POST" and path == "/api/pose":
        return do_pose()
    if method == "POST" and path == "/api/cancel":
        # Same as HOLD: dropping the reference alone leaves the child driving the arm.
        res = do_hold()
        return {"ok": True, "message": "cancelled" + res["message"][len("hold:"):], "job": None}
    return {"ok": False, "error": "not found", "http": 404}


# A client that closes before reading the response (a page reload, a script that exits on
# the POST reply, `curl | head`) raises BrokenPipeError from wfile.write. socketserver then
# dumps a full traceback per request; swallow it, the response was simply never wanted.
_CLIENT_GONE = (BrokenPipeError, ConnectionResetError)


def _send_json(h, obj, status=200):
    data = json.dumps(obj).encode("utf-8")
    try:
        h.send_response(status)
        h.send_header("Content-Type", "application/json")
        h.send_header("Content-Length", str(len(data)))
        h.send_header("Access-Control-Allow-Origin", "*")
        h.end_headers()
        h.wfile.write(data)
    except _CLIENT_GONE:
        return


def _send_file(h, path: Path, ctype: str):
    if not path.exists():
        _send_json(h, {"ok": False, "error": "not found"}, 404)
        return
    data = path.read_bytes()
    try:
        h.send_response(200)
        h.send_header("Content-Type", ctype)
        h.send_header("Content-Length", str(len(data)))
        h.end_headers()
        h.wfile.write(data)
    except _CLIENT_GONE:
        return


class Handler(BaseHTTPRequestHandler):
    def _handle(self, method):
        parsed = urlparse(unquote(self.path))
        body = _read_body(self) if method == "POST" else {}
        try:
            result = route(self, method, parsed.path, body)
        except Exception as e:
            _send_json(self, {"ok": False, "error": f"server error: {e}"}, 500)
            return
        if isinstance(result, dict) and "__file" in result:
            _send_file(self, result["__file"], result.get("ctype", "text/html"))
        else:
            _send_json(self, result, result.get("http", 200) if isinstance(result, dict) else 200)

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def log_message(self, *a):
        pass


def main():
    global FOLLOWER_PORT, LEADER_PORT, FRONT_CAM, WRIST_CAM
    ap = argparse.ArgumentParser(description="NexArm dashboard (stdlib HTTP, one arm job at a time)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    # machine-specific settings: pass these rather than editing this file on a new laptop
    ap.add_argument("--follower-port", default=FOLLOWER_PORT)
    ap.add_argument("--leader-port", default=LEADER_PORT)
    ap.add_argument("--front-cam", type=int, default=FRONT_CAM)
    ap.add_argument("--wrist-cam", type=int, default=WRIST_CAM)
    args = ap.parse_args()
    FOLLOWER_PORT, LEADER_PORT = args.follower_port, args.leader_port
    FRONT_CAM, WRIST_CAM = args.front_cam, args.wrist_cam
    print(f"NexArm dashboard -> http://{args.host}:{args.port}")
    print(f"  follower {FOLLOWER_PORT}, leader {LEADER_PORT}, "
          f"front cam {FRONT_CAM}, wrist cam {WRIST_CAM}")
    print(f"  concurrency: 1 arm command at a time (serial lock on {FOLLOWER_PORT})")
    if not (REPO / PICK3 / "model.safetensors").exists():
        print(f"  WARNING: policy checkpoint missing at {PICK3} — rollout and dryrun will\n"
              f"           fail until it is copied (see hermes/SETUP-WINDOWS.md / SETUP-UBUNTU.md)")
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down")


if __name__ == "__main__":
    main()
