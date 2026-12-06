#!/usr/bin/env python3
"""Preflight check for a laptop connected to the NexArm.

Answers "is this laptop ready to drive the arm, and which port/camera is
which?" without importing lerobot, so it works before the environment is
built and after it breaks.

Every check is read-only. The only serial traffic it can produce is CMD 96
(read positions) — the same frame `get_observation()` sends. It never writes
positions, never changes torque and never enters LeRobot mode, so it is safe
to run with the arm powered and the jaws wherever they are.

    python examples/nexarm/preflight.py
    python examples/nexarm/preflight.py --follower /dev/ttyUSB0 --leader /dev/ttyUSB1
    python examples/nexarm/preflight.py --cams 0 1 2      # + a still per camera
    python examples/nexarm/preflight.py --json

Exit code: 0 if nothing failed, 1 if a check failed, 2 on a bad argument.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "outputs" / "preflight"

SYSTEM_ID = 0xFF
CMD_READ_POS = 96
JOINT_NAMES = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper")
BAUDRATE = 1_000_000

results: list[tuple[str, str, str]] = []  # (status, check, detail)


def record(status: str, check: str, detail: str) -> None:
    results.append((status, check, detail))
    print(f"[{status}] {check}: {detail}" if detail else f"[{status}] {check}")


# --------------------------------------------------------------------- checks
def check_python() -> None:
    v = sys.version_info
    ok = (3, 10) <= (v.major, v.minor) < (3, 14)
    record("ok" if ok else "warn", "python", f"{platform.python_version()} at {sys.executable}")
    if v.minor >= 14:
        record("warn", "python version", "LeRobot needs 3.10-3.12; build the env with "
               "`uv venv --python 3.12` instead of using this interpreter")


def check_packages() -> None:
    import importlib.util

    wanted = {
        "lerobot": "the driver itself",
        "serial": "pyserial — without it every port open fails (pip install \"pyserial>=3.5,<4.0\")",
        "rerun": "the `viz` extra — teleoperate/record/rollout import it",
        "cv2": "opencv — needed for the two cameras",
        "torch": "training and rollout only",
        "mujoco": "the simulator only, not the arm",
    }
    for mod, why in wanted.items():
        have = importlib.util.find_spec(mod) is not None
        record("ok" if have else "warn", f"package {mod}", "importable" if have else f"missing — {why}")


def check_linux_groups() -> None:
    if not sys.platform.startswith("linux"):
        return
    import grp

    user = os.environ.get("USER") or os.environ.get("LOGNAME") or ""
    gids = set(os.getgroups())
    for name in ("dialout", "video"):
        try:
            gid = grp.getgrnam(name).gr_gid
        except KeyError:
            record("warn", f"group {name}", "does not exist on this system")
            continue
        in_group = gid in gids
        record(
            "ok" if in_group else "fail",
            f"group {name}",
            "member" if in_group else f"NOT a member — sudo usermod -aG {name} {user} and re-login",
        )


def list_ports(show_all: bool = False) -> list[dict]:
    """Serial ports without requiring pyserial.

    By default only USB-serial adapters are shown: a Linux box reports 32 dead
    /dev/ttyS* legacy ports, which bury the two ports that matter.
    """
    ports: list[dict] = []
    try:
        from serial.tools import list_ports as lp

        for p in lp.comports():
            usb = "usb" in (p.hwid or "").lower() or p.device.startswith(("/dev/ttyUSB", "/dev/ttyACM"))
            if usb or show_all:
                ports.append({"device": p.device, "description": p.description or "", "hwid": p.hwid or ""})
        return ports
    except Exception:
        pass
    for pattern in ("/dev/ttyUSB*", "/dev/ttyACM*"):
        for dev in sorted(glob.glob(pattern)):
            ports.append({"device": dev, "description": "", "hwid": ""})
    return ports


def _udev_path(dev: str) -> str:
    if not shutil.which("udevadm"):
        return ""
    try:
        out = subprocess.run(["udevadm", "info", "-q", "property", "-n", dev],
                             capture_output=True, text=True, timeout=3).stdout
    except Exception:
        return ""
    for line in out.splitlines():
        if line.startswith("ID_PATH="):
            return line.split("=", 1)[1]
    return ""


def check_ports(follower: str | None, leader: str | None, show_all: bool = False) -> list[dict]:
    ports = list_ports(show_all)
    if not ports:
        record("fail", "serial ports", "none found — plug the arm's ESP32 in "
               "(CH340: check `dmesg | tail` and the cable; USB is data only)")
        return ports
    for p in ports:
        dev = p["device"]
        detail = p["description"]
        if sys.platform.startswith("linux") and dev.startswith("/dev/"):
            readable = os.access(dev, os.R_OK | os.W_OK)
            detail += f", {'rw' if readable else 'NOT writable (dialout?)'}"
            path = _udev_path(dev)
            if path:
                p["id_path"] = path
                detail += f", ID_PATH={path}"
        record("ok", f"port {dev}", detail)
    if follower or leader:
        for role, dev in (("follower", follower), ("leader", leader)):
            if dev and dev not in {p["device"] for p in ports}:
                record("warn", f"{role} port", f"{dev} is not in the port list")
    elif len(ports) >= 2:
        record("warn", "port roles", "two ports, no labels — CH340 boards are identical; "
               "name them with a teleop test or pin them by ID_PATH (see NEXARM-LAPTOP.md)")
    return ports


def _build_frame(device_id: int, cmd: int, args: bytes = b"") -> bytes:
    """Mirror of src/lerobot/motors/nexarm/nexarm.py so preflight needs no lerobot."""
    length = len(args) + 2
    raw = bytes([device_id & 0xFF, length & 0xFF, cmd & 0xFF]) + args
    return b"\xff\xff" + raw + bytes([(~sum(raw)) & 0xFF])


def probe_positions(port: str, baud: int = BAUDRATE, retries: int = 10) -> list[int]:
    """Read the six servo counts. Read-only: sends CMD 96 and nothing else."""
    import serial

    with serial.Serial(port=port, baudrate=baud, timeout=0.05, write_timeout=0.05) as ser:
        time.sleep(0.1)
        for _ in range(retries):
            ser.reset_input_buffer()
            ser.write(_build_frame(SYSTEM_ID, CMD_READ_POS))
            buf = bytearray()
            deadline = time.monotonic() + 0.15
            while time.monotonic() < deadline:
                chunk = ser.read(ser.in_waiting or 1)
                if chunk:
                    buf.extend(chunk)
                    idx = bytes(buf).find(b"\xff\xff")
                    if idx >= 0 and len(buf) >= idx + 4:
                        length = buf[idx + 3]
                        total = idx + 4 + length
                        if len(buf) >= total:
                            args = bytes(buf[idx + 5:total - 1])
                            if len(args) >= 12:
                                n = len(args) // 2
                                return [struct.unpack_from("<h", args, (n - 6 + i) * 2)[0] for i in range(6)]
            time.sleep(0.02)
    raise TimeoutError(f"no position reply from {port}")


def check_probes(follower: str | None, leader: str | None) -> None:
    for role, dev in (("follower", follower), ("leader", leader)):
        if not dev:
            continue
        try:
            pos = probe_positions(dev)
        except ModuleNotFoundError:
            record("warn", f"{role} probe", "pyserial missing — cannot read positions")
            continue
        except Exception as exc:
            record("fail", f"{role} probe", f"{type(exc).__name__}: {exc} — wrong port, "
                   "no 12 V, or the board is not running the LeRobot firmware")
            continue
        table = ", ".join(f"{n}={p}" for n, p in zip(JOINT_NAMES, pos, strict=True))
        record("ok", f"{role} probe", table)
        rail = [n for n, p in zip(JOINT_NAMES, pos, strict=True) if p <= 5 or p >= 4090]
        if rail:
            record("warn", f"{role} notes", f"{', '.join(rail)} sitting on the 0/4095 rail — "
                   "corrupt read or a joint against its stop; it clears after a normal read")


def check_cameras(indexes: list[int]) -> None:
    if not indexes:
        return
    try:
        import cv2
    except ImportError:
        record("warn", "cameras", "opencv missing — cannot snapshot indexes "
               f"{indexes}; `pip install -e \".[training,viz]\"`")
        return
    backend = cv2.CAP_V4L2 if sys.platform.startswith("linux") else cv2.CAP_DSHOW
    OUT.mkdir(parents=True, exist_ok=True)
    for idx in indexes:
        cap = cv2.VideoCapture(idx, backend)
        if not cap.isOpened():
            cap.release()
            record("fail", f"camera {idx}", "cannot open — no such /dev/videoN, in use by "
                   "another process, or (Linux) not in the `video` group")
            continue
        if sys.platform.startswith("linux"):
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        frame = None
        for _ in range(30):  # first frames are dark while auto-exposure settles
            ok, img = cap.read()
            if ok:
                frame = img
            else:
                time.sleep(0.02)
        cap.release()
        if frame is None:
            record("fail", f"camera {idx}", "opens but delivers no frame "
                   "(in use by another process, or USB bandwidth)")
            continue
        path = OUT / f"cam{idx}.jpg"
        cv2.imwrite(str(path), frame)
        record("ok", f"camera {idx}", f"{frame.shape[1]}x{frame.shape[0]} "
               f"mean={frame.mean():.0f} -> {path.relative_to(REPO)}")
    record("warn", "camera roles", "classify the stills by content: wrist = fingers over the mat, "
           "front = whole arm + mat, a face/room = the laptop webcam (never bind it)")


def check_sim() -> None:
    scene = REPO / "sim" / "nexarm_mujoco" / "scene.xml"
    if not scene.is_file():
        record("warn", "sim", f"{scene.relative_to(REPO)} missing — run "
               "`cd sim/nexarm_mujoco && python fetch_assets.py && python build_model.py`")
        return
    import importlib.util

    if importlib.util.find_spec("mujoco") is None:
        record("warn", "sim", "scene.xml present but mujoco is not installed here — the sim "
               "keeps its own env: sim/nexarm_mujoco/.venv")
        return
    try:
        import mujoco

        model = mujoco.MjModel.from_xml_path(str(scene))
        record("ok", "sim", f"scene.xml compiles: {model.nbody} bodies, {model.nu} actuators")
    except Exception as exc:
        record("fail", "sim", f"scene.xml does not compile: {type(exc).__name__}: {exc}")


def suggest(follower: str | None, leader: str | None, cams: list[int]) -> None:
    f = follower or ("/dev/ttyUSB0" if sys.platform.startswith("linux") else "COM6")
    lider = leader or ("/dev/ttyUSB1" if sys.platform.startswith("linux") else "COM7")
    front = cams[0] if cams else 1
    wrist = cams[1] if len(cams) > 1 else 0
    print("\nNext, once every line above is [ok] or an understood [warn]:\n")
    print(f"  python examples/nexarm/teleoperate.py --follower-port {f} --leader-port {lider} "
          f"--front-cam {front} --wrist-cam {wrist} --fps 30")
    print(f"  python examples/nexarm/record.py --follower-port {f} --leader-port {lider} "
          f"--front-cam {front} --wrist-cam {wrist} --fps 15 "
          f"--repo-id local/nexarm_practice --num-episodes 1")
    print("\nFull procedure: NEXARM-LAPTOP.md\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Read-only readiness check for the NexArm on this laptop.")
    ap.add_argument("--follower", help="follower serial port, e.g. /dev/ttyUSB0 or COM6")
    ap.add_argument("--leader", help="leader serial port, e.g. /dev/ttyUSB1 or COM7")
    ap.add_argument("--cams", type=int, nargs="*", default=[], metavar="N",
                    help="camera indexes to snapshot (omit to leave cameras alone)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--all-ports", action="store_true",
                    help="list every serial device, including Linux /dev/ttyS* legacy ports")
    args = ap.parse_args(argv)

    print(f"NexArm preflight — {platform.system()} {platform.machine()}, repo {REPO}\n")
    check_python()
    check_packages()
    check_linux_groups()
    check_ports(args.follower, args.leader, args.all_ports)
    check_probes(args.follower, args.leader)
    check_cameras(args.cams)
    check_sim()

    fails = sum(1 for s, _, _ in results if s == "fail")
    warns = sum(1 for s, _, _ in results if s == "warn")
    print(f"\n{len(results)} checks: {len(results) - fails - warns} ok, {warns} warn, {fails} fail")
    suggest(args.follower, args.leader, args.cams)
    if args.json:
        print(json.dumps({"ok": fails == 0,
                          "checks": [{"status": s, "check": c, "detail": d} for s, c, d in results]},
                         indent=2))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
