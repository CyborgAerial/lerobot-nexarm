"""Grab one front+wrist still and save to web/caps/. Safe read-only.

Usage: python web/cam_snapshot.py --front-cam 1 --wrist-cam 0
Same warm-up + rotation logic as dryrun_policy.py (wrist rotated 180); the capture
backend is the platform's (DirectShow on Windows, V4L2 on Linux).
"""
import argparse
import time
from pathlib import Path

import cv2
import numpy as np

from lerobot.cameras import default_capture_backend
from lerobot.cameras.opencv import OpenCVCameraConfig
from lerobot.cameras.opencv.configuration_opencv import Cv2Backends, Cv2Rotation

CAPS = Path(__file__).resolve().parent / "caps"
CAPS.mkdir(exist_ok=True)


def open_after_warm(config):
    cap = cv2.VideoCapture(config.index_or_path, config.backend.value)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.height)
    for _ in range(30):                      # first frame is black from auto-exposure
        cap.read()
    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        raise RuntimeError(f"camera {config.index_or_path} failed")
    if config.rotation == Cv2Rotation.ROTATE_180:
        frame = cv2.rotate(frame, cv2.ROTATE_180)
    return np.ascontiguousarray(frame)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--front-cam", type=int, default=1)
    ap.add_argument("--wrist-cam", type=int, default=0)
    args = ap.parse_args()

    wrist = open_after_warm(OpenCVCameraConfig(
        index_or_path=args.wrist_cam, width=320, height=240, fps=15,
        backend=default_capture_backend(), rotation=Cv2Rotation.ROTATE_180))
    front = open_after_warm(OpenCVCameraConfig(
        index_or_path=args.front_cam, width=640, height=480, fps=15,
        backend=default_capture_backend()))

    ts = time.strftime("%Y%m%d_%H%M%S")
    fw = CAPS / f"front_{ts}.jpg"
    fw2 = CAPS / "latest_front.jpg"
    wsp = CAPS / f"wrist_{ts}.jpg"
    wsp2 = CAPS / "latest_wrist.jpg"
    cv2.imwrite(str(fw), front)
    cv2.imwrite(str(fw2), front)
    cv2.imwrite(str(wsp), wrist)
    cv2.imwrite(str(wsp2), wrist)
    print(f"saved {fw} and {wsp}")
    print("CAPS_READY")


if __name__ == "__main__":
    main()
