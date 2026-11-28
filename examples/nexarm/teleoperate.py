#!/usr/bin/env python

# Teleoperate NexArm: leader arm controls follower arm in real time.
#
# Usage:
#   python examples/nexarm/teleoperate.py --follower-port COM19 --leader-port COM18
#   python examples/nexarm/teleoperate.py --follower-port /dev/ttyUSB1 --leader-port /dev/ttyUSB0
#
# Optional flags:
#   --fps            Control loop rate (default: 30)
#   --front-cam      OpenCV camera index for front camera (default: 0)
#   --wrist-cam      OpenCV camera index for wrist camera (default: 1)
#   --no-display     Disable Rerun visualization
#
# Rerun: LeRobot's default log_rerun_data uses dotted keys (observation.wrist).
# This kit's viewer then stays on the 3D/welcome layout and never shows cameras.
# Log slash paths and spawn with a 2D blueprint instead.

import argparse
import time

import numpy as np
import rerun as rr
import rerun.blueprint as rrb

from lerobot.cameras.opencv import OpenCVCameraConfig
from lerobot.cameras import default_capture_backend
from lerobot.cameras.opencv.configuration_opencv import Cv2Backends, Cv2Rotation
from lerobot.robots.nexarm_follower import NexArmFollower, NexArmFollowerConfig
from lerobot.teleoperators.nexarm_leader import NexArmLeader, NexArmLeaderConfig
from lerobot.utils.robot_utils import precise_sleep


def parse_args():
    parser = argparse.ArgumentParser(description="Teleoperate NexArm")
    parser.add_argument("--follower-port", required=True, help="Serial port for follower ESP32 (e.g. COM19)")
    parser.add_argument("--leader-port", required=True, help="Serial port for leader ESP32 (e.g. COM18)")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--front-cam", type=int, default=1)
    parser.add_argument("--wrist-cam", type=int, default=0)
    parser.add_argument("--no-display", action="store_true")
    return parser.parse_args()


_RERUN_BLUEPRINT = None
_CAM_STATUS_PRINTED = False
_FRAME_INDEX = 0


def init_nexarm_rerun() -> None:
    global _RERUN_BLUEPRINT
    _RERUN_BLUEPRINT = rrb.Blueprint(
        rrb.Horizontal(
            rrb.Spatial2DView(origin="cameras/front", contents="cameras/front", name="front (mat)"),
            rrb.Spatial2DView(origin="cameras/wrist", contents="cameras/wrist", name="wrist (fingers)"),
            column_shares=[2.0, 1.0],
        ),
        auto_layout=False,
        auto_views=False,
        collapse_panels=True,
    )
    rr.init("nexarm_teleoperate_v2", spawn=False, default_blueprint=_RERUN_BLUEPRINT)
    rr.spawn(memory_limit="25%", hide_welcome_screen=True, default_blueprint=_RERUN_BLUEPRINT)
    rr.send_blueprint(_RERUN_BLUEPRINT)


def log_nexarm_cameras(obs: dict) -> None:
    global _CAM_STATUS_PRINTED, _FRAME_INDEX
    _FRAME_INDEX += 1
    # rerun-sdk 0.33 has rr.set_time(... sequence=), not set_time_sequence.
    # nexarm OpenCV is headless (no imshow / GTK). Rerun is the only viewer.
    try:
        rr.set_time("frame", sequence=_FRAME_INDEX)
    except Exception:
        pass
    missing = []
    for name in ("front", "wrist"):
        frame = obs.get(name)
        if frame is None or not isinstance(frame, np.ndarray) or frame.ndim != 3:
            missing.append(f"{name}={None if frame is None else getattr(frame, 'shape', type(frame))}")
            continue
        try:
            rr.log(f"cameras/{name}", rr.Image(np.ascontiguousarray(frame), color_model="RGB"))
        except Exception as exc:
            if not _CAM_STATUS_PRINTED:
                print(f"Rerun log {name} failed: {type(exc).__name__}: {exc}")
        if not _CAM_STATUS_PRINTED:
            print(f"{name}: shape={frame.shape} dtype={frame.dtype} mean={float(frame.mean()):.1f}")
    if missing and not _CAM_STATUS_PRINTED:
        print("camera frames missing:", ", ".join(missing))
    if not _CAM_STATUS_PRINTED:
        print("Look at Rerun: front (mat) and wrist (fingers). Face or ceiling = stop.")
        _CAM_STATUS_PRINTED = True
        if _RERUN_BLUEPRINT is not None:
            try:
                rr.send_blueprint(_RERUN_BLUEPRINT)
            except Exception:
                pass


def main():
    args = parse_args()

    # Wrist first at 320x240: this laptop cannot open two 640x480 kit cams at once (USB bandwidth).
    # fourcc=MJPG is required on Linux: the wrist UVC exposes 320x240 only in MJPG (YUYV is
    # 640x480-only), and MJPG mode only advertises 30 fps.
    camera_config = {
        "wrist": OpenCVCameraConfig(
            index_or_path=args.wrist_cam,
            width=320,
            height=240,
            fps=args.fps,
            fourcc="MJPG",
            backend=default_capture_backend(),
            rotation=Cv2Rotation.ROTATE_180,
        ),
        "front": OpenCVCameraConfig(
                    index_or_path=args.front_cam, width=640, height=480, fps=args.fps,
                    backend=default_capture_backend()
        ),
    }

    follower_config = NexArmFollowerConfig(port=args.follower_port, cameras=camera_config)
    leader_config = NexArmLeaderConfig(port=args.leader_port)

    follower = NexArmFollower(follower_config)
    leader = NexArmLeader(leader_config)

    follower.connect()
    leader.connect()

    if not args.no_display:
        init_nexarm_rerun()

    print("Teleoperation started. Press Ctrl+C to stop.")
    print("Rerun: front = cutting mat, wrist = fingers. Face or ceiling = wrong index.")
    print("Rerun only (OpenCV in this env is headless). Ctrl+C holds pose; unplug 12 V to go limp.")
    try:
        while True:
            start = time.perf_counter()

            leader_pos = leader.get_action()
            follower.send_action(leader_pos)
            try:
                obs = follower.get_observation()
            except Exception as exc:
                print(f"get_observation failed: {type(exc).__name__}: {exc}")
                precise_sleep(1.0 / args.fps)
                continue

            if not args.no_display:
                try:
                    log_nexarm_cameras(obs)
                except Exception as exc:
                    print(f"camera display failed: {type(exc).__name__}: {exc}")

            precise_sleep(1.0 / args.fps - (time.perf_counter() - start))
    except KeyboardInterrupt:
        print("Stopping teleoperation.")
    finally:
        follower.disconnect()
        leader.disconnect()


if __name__ == "__main__":
    main()
