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
  laptop webcam = the odd index out (a face/room is the webcam, never bind it).

NOTE: the docstring above must stay a RAW string (the r prefix on line 1) — its
Windows paths contain backslash-U, which a normal docstring parses as a unicode
escape and dies on with SyntaxError under Python 3.12. Do not "tidy" the prefix
off, and do not put triple quotes inside this text.
"""
import os
from pathlib import Path

import cv2

OUT = Path("outputs/camsnap")
WARM = 30
MAX_INDEX = 4  # wrist, webcam, stand, and room for a stray USB cam


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for i in range(MAX_INDEX):
        cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
        if not cap.isOpened():
            print(f"idx {i}: no cam")
            cap.release()
            continue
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
