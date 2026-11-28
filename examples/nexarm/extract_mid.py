import av, json, sys
import numpy as np
import pyarrow.parquet as pq
from pathlib import Path

root = Path(sys.argv[1])
info = json.loads((root / "meta" / "info.json").read_text())
fps = info["fps"]
J = {n: i for i, n in enumerate(info["features"]["action"]["names"])}

# Front video files, cumulative frame counts
cums, files = [], []
for p in sorted((root / "videos/observation.images.front/chunk-000").glob("*.mp4")):
    c = av.open(str(p))
    n = c.streams.video[0].frames
    cums.append(n); files.append(p)
cum_start = np.concatenate([[0], np.cumsum(cums)])[:-1]

def front_frame(gidx):
    fi = int(np.searchsorted(cum_start, gidx, side="right") - 1)
    off = int(gidx - cum_start[fi])
    c = av.open(str(files[fi]))
    try:
        c.seek(off, any_frame=True)
        fr = next(c.decode(video=0))
        return fr.to_ndarray(format="rgb24")
    finally:
        c.close()

data = pq.read_table(root / "data/chunk-000/file-000.parquet").to_pandas()
ep_groups = {i: g for i, g in data.groupby("episode_index")}
global_off = {i: g.index[0] for i, g in ep_groups.items()}

# target episodes: those we want mid-hold frames for
want = [int(x) for x in sys.argv[2].split(",")]
outdir = Path(sys.argv[3]); outdir.mkdir(exist_ok=True)
import cv2
for ep in want:
    d = ep_groups[ep]
    act = np.stack([np.asarray(x, dtype=float) for x in d["action"]])
    g = act[:, J["gripper.pos"]]
    closed = g > 2000
    idxs = np.where(closed)[0]
    if len(idxs) == 0:
        print(ep, "no grasp"); continue
    mid = idxs[len(idxs)//2]
    # front global index
    fg = global_off[ep] + mid
    img = front_frame(fg)
    out = outdir / f"ep{ep}_mid{mid}.jpg"
    cv2.imwrite(str(out), img)
    print(ep, f"midframe {mid} gidx {fg} -> {out}")
