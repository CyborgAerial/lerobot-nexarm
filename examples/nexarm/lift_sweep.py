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

def green_cy(img):
    # bright green handle: G clearly dominant over R and B
    r = img[:,:,0].astype(np.int16); g = img[:,:,1].astype(np.int16); b = img[:,:,2].astype(np.int16)
    m = (g > 120) & (g > r + 30) & (g > b + 30)
    if m.sum() < 30:
        return None
    ys, xs = np.where(m)
    # crude score = how HIGH (image y small) the mass sits; larger = higher
    return img.shape[0] - ys.mean(), m.sum()

data = pq.read_table(root / "data/chunk-000/file-000.parquet").to_pandas()
gpo = {i: g.index[0] for i, g in data.groupby("episode_index")}
fracs = [0.05, 0.25, 0.45, 0.65, 0.85]
print("ep   green-mass height [0.05..0.85 of closed interval]  (larger=higher; flat=on mat)")
for ep in sorted(data["episode_index"].unique()):
    d = data[data["episode_index"] == ep]
    act = np.stack([np.asarray(x, dtype=float) for x in d["action"]])
    g = act[:, J["gripper.pos"]]
    idxs = np.where(g > 2000)[0]
    if len(idxs) < 20:
        print(f"{ep:2d}  NO-GRASP"); continue
    vals = []
    for fr in fracs:
        idx = int(idxs[int(len(idxs)*fr)])
        v = green_cy(front_frame(gpo[ep] + idx))
        vals.append(f"{v[0] if v else -1:6.0f}")
    print(f"{ep:2d}   " + "  ".join(vals))
