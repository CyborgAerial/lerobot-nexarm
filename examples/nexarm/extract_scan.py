import av, json, sys
import numpy as np
import pyarrow.parquet as pq
from pathlib import Path

root = Path(sys.argv[1])
info = json.loads((root / "meta" / "info.json").read_text())
J = {n: i for i, n in enumerate(info["features"]["action"]["names"])}

cums, files = [], []
for p in sorted((root / "videos/observation.images.front/chunk-000").glob("*.mp4")):
    c = av.open(str(p)); n = c.streams.video[0].frames
    cums.append(n); files.append(p)
cum_start = np.concatenate([[0], np.cumsum(cums)])[:-1]

def front_frame(gidx):
    fi = int(np.searchsorted(cum_start, gidx, side="right") - 1)
    off = int(gidx - cum_start[fi])
    c = av.open(str(files[fi]))
    try:
        c.seek(off, any_frame=True)
        return next(c.decode(video=0)).to_ndarray(format="rgb24")
    finally:
        c.close()

data = pq.read_table(root / "data/chunk-000/file-000.parquet").to_pandas()
global_off = {i: g.index[0] for i, g in data.groupby("episode_index")}
outdir = Path(sys.argv[3]); outdir.mkdir(exist_ok=True)
import cv2
fracs = [0.15, 0.35, 0.55, 0.75, 0.92]
for ep in [int(x) for x in sys.argv[2].split(",")]:
    d = data[data["episode_index"] == ep]
    act = np.stack([np.asarray(x, dtype=float) for x in d["action"]])
    g = act[:, J["gripper.pos"]]
    idxs = np.where(g > 2000)[0]
    if len(idxs) == 0:
        print(ep, "no grasp"); continue
    for fr in fracs:
        idx = idxs[int(len(idxs)*fr)]
        img = front_frame(global_off[ep] + int(idx))
        out = outdir / f"ep{ep}_{int(fr*100):02d}.jpg"
        cv2.imwrite(str(out), img)
    print(ep, "grasp frames", idxs[0], "-", idxs[-1], "of", len(d))
