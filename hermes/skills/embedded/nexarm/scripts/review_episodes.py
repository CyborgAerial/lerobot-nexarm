"""Per-episode grasp summary for a NexArm LeRobot v3 dataset folder.

Run with the nexarm conda python:
  python review_episodes.py <dataset_folder containing meta/info.json>

Follower gripper: 1195 = open, ~2200-2400 = closed on the handle,
~2777 state / 2833 action = closed empty. Higher tick = more closed.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ARM = ["shoulder_pan.pos", "shoulder_lift.pos", "elbow_flex.pos", "wrist_flex.pos"]
SHORT = ["pan", "lift", "elbow", "wflex"]
CLOSED = 2000  # action tick above this = gripper commanded closed


def longest_run(mask):
    best, start = (0, 0), None
    for i, m in enumerate(list(mask) + [False]):
        if m and start is None:
            start = i
        elif not m and start is not None:
            if i - start > best[1] - best[0]:
                best = (start, i)
            start = None
    return best


def main(root: Path) -> None:
    info = json.loads((root / "meta" / "info.json").read_text(encoding="utf-8"))
    fps = info["fps"]
    J = {n: i for i, n in enumerate(info["features"]["action"]["names"])}
    data = pa.concat_tables([pq.read_table(p) for p in sorted((root / "data").rglob("*.parquet"))]).to_pandas()
    print(f"{root.name}: {data['episode_index'].nunique()} episodes, {len(data)} frames")
    print("ep  grip0 st0   close_s open_s held_s st_closed  moved_while_closed(pan/lift/elbow/wflex)  home_err  flags")
    for ep in sorted(data["episode_index"].unique()):
        d = data[data["episode_index"] == ep]
        act = np.stack([np.asarray(x, dtype=float) for x in d["action"]])
        st = np.stack([np.asarray(x, dtype=float) for x in d["observation.state"]])
        g, gs = act[:, J["gripper.pos"]], st[:, J["gripper.pos"]]
        arm = act[:, [J[k] for k in ARM]]
        n = len(g)
        st0 = int(gs[min(2, n - 1)])  # frame 0 state is often a 0/4095 rail
        c0, c1 = longest_run(g > CLOSED)
        flags = []
        if (act.max(axis=0) - act.min(axis=0)).max() < 20:
            flags.append("FROZEN")
        if st0 > 2600:
            flags.append("closed-empty start")
        elif st0 > 2000:
            flags.append("object already in jaws")
        elif st0 > 1400:
            flags.append("partly-open start")
        home = int(np.abs(arm[-1] - arm[0]).max())
        if c1 - c0 < 15:
            flags.append("NO GRASP")
            print(f"{ep:2d}  {g[0]:5.0f} {st0:5d}   -       -      -      -          -   {home:5d}  {', '.join(flags)}")
            continue
        seg = arm[c0:c1]
        moved = np.abs(seg - seg[0]).max(axis=0).astype(int)
        if c1 >= n - 1:
            flags.append("ends still holding")
        if moved[1:].max() < 150:
            flags.append("little motion while closed")
        opened = "-" if c1 >= n - 1 else f"{c1 / fps:.1f}"
        mv = "/".join(f"{s}={v}" for s, v in zip(SHORT, moved))
        print(f"{ep:2d}  {g[0]:5.0f} {st0:5d}   {c0 / fps:5.1f}  {opened:>5} {(c1 - c0) / fps:5.1f}  {int(np.median(gs[c0 + 10:c1])):6d}     {mv:<40} {home:5d}  {', '.join(flags)}")
    print("Ticks cannot prove the tip left the mat. Check a mid-hold front frame by eye.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
