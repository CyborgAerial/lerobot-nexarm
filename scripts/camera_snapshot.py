r"""Identify NexArm camera indexes by content, runnable before any capture.

Re-snapshot whenever USB was unplugged or COM/camera numbering may have
shuffled. Run with the nexarm conda python from the clone dir:

  # Linux/macOS
  conda activate nexarm && cd ~/lerobot-nexarm
  python scripts/camera_snapshot.py

  # Windows (Command Prompt)
  C:\Users\bon3z\miniconda3\Scripts\activate.bat nexarm
  cd /d C:\Users\bon3z\lerobot-nexarm
  python scripts\camera_snapshot.py

Warms ~30 frames per DirectShow index (first frame is often black from
auto-exposure), saves a still to outputs/camsnap/cam<N>.jpg, prints the
index + resolution. The saved still is what gets classified by content:
  wrist = close-up gripper fingers/mat;
  front = full arm + mat + object on the workspace;
  laptop webcam = the odd index out (often the only one not in the robot view).
  (This docstring is a raw string so the Windows paths above stay literal.)
"""
import glob
import os
from pathlib import Path

import cv2

OUT = Path("outputs/camsnap")
WARM = 30
MAX_INDEX = 4  # wrist, webcam, stand, and room for a stray USB cam

# DirectShow is Windows-only; on Linux V4L2 is the backend that works.
BACKEND = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_V4L2


def capture_indexes() -> list[int]:
    """Windows: fixed range. Linux: the nodes the kernel actually exposes.

    A UVC camera exposes a capture node plus a metadata node, and two cameras
    push the second one past index 3, so a fixed range misses it on Linux.
    """
    if os.name == "nt":
        return list(range(MAX_INDEX))
    nodes = glob.glob("/sys/class/video4linux/video*")
    return sorted(int(Path(n).name[len("video"):]) for n in nodes)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for i in capture_indexes():
        cap = cv2.VideoCapture(i, BACKEND)
        if not cap.isOpened():
            print(f"idx {i}: no cam")
            cap.release()
            continue
        if os.name != "nt":
            # V4L2 hands out uncompressed YUYV by default, which eats USB bandwidth;
            # MJPEG lets two cameras coexist on one bus.
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        for _ in range(WARM):
            cap.read()
        ok, frame = cap.read()
        if ok:
            path = OUT / f"cam{i}.jpg"
            cv2.imwrite(str(path), frame)
            print(f"idx {i}: {frame.shape[1]}x{frame.shape[0]} -> {path}")
        else:
            print(f"idx {i}: read fail after warm-up")
        cap.release()


if __name__ == "__main__":
    main()
