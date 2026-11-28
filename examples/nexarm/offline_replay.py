"""Offline overfit check: run trained ACT over recorded training frames (state + images),
compare predicted action chunk to recorded action. Confirms model learned the demos.
Usage: python offline_replay.py <pretrained_model_dir> <dataset_root> [episodes]

ACT is image-gated, so this feeds BOTH cameras (front + wrist), not state alone.
"""
import json, sys
import av
import numpy as np
import torch
import pyarrow.parquet as pq

pm_dir = sys.argv[1]
root = sys.argv[2]
episodes = [int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else None

from lerobot.policies.act.modeling_act import ACTPolicy
from lerobot.policies.factory import make_pre_post_processors
from lerobot.policies.utils import prepare_observation_for_inference

policy = ACTPolicy.from_pretrained(pm_dir).to("cuda").eval()
pre, post = make_pre_post_processors(policy.config, pretrained_path=pm_dir)
print("policy loaded from", pm_dir)

info = json.load(open(root + "/meta/info.json"))

# front video splits across several mp4s: map global frame idx -> (file, offset)
cums, files = [], []
fdir = root + "/videos/observation.images.front/chunk-000"
for p in sorted(__import__("pathlib").Path(fdir).glob("*.mp4")):
    c = av.open(str(p)); cums.append(c.streams.video[0].frames); files.append(p)
cum_start = np.concatenate([[0], np.cumsum(cums)])[:-1]


def read_img(gidx, key):
    if key == "front":
        fi = int(np.searchsorted(cum_start, gidx, side="right") - 1)
        off = int(gidx - cum_start[fi]); p = files[fi]
    else:
        p = root + "/videos/observation.images.wrist/chunk-000/file-000.mp4"; off = gidx
    c = av.open(str(p)); c.seek(int(off), any_frame=True)
    fr = next(c.decode(video=0)).to_ndarray(format="rgb24")
    c.close()
    return np.ascontiguousarray(fr)


data = pq.read_table(root + "/data/chunk-000/file-000.parquet").to_pandas()
gps = data.groupby("episode_index")
starts = {e: g.index[0] for e, g in gps}

np.random.seed(0)
errs, gerrs = [], []
checked = 0
for ep in sorted(gps.groups.keys()):
    if episodes and ep not in episodes:
        continue
    g = gps.get_group(ep)
    st = np.stack([np.asarray(x, dtype=np.float32) for x in g["observation.state"]])
    act = np.stack([np.asarray(x, dtype=np.float32) for x in g["action"]])
    idx = sorted(set(np.linspace(0, len(g) - 1, 30).astype(int).tolist()))
    for fi in idx:
        gidx = starts[ep] + fi
        obs = {
            "observation.state": st[fi],
            "observation.images.wrist": read_img(gidx, "wrist"),
            "observation.images.front": read_img(gidx, "front"),
        }
        with torch.inference_mode():
            batch = pre(prepare_observation_for_inference(obs, torch.device("cuda")))
            chunk = post(policy.predict_action_chunk(batch))[0].cpu().numpy()
        rec = act[fi: fi + len(chunk)]
        if len(rec) < len(chunk):
            continue
        errs.append(np.abs(chunk - rec).mean())
        gerrs.append(np.abs(chunk[:, 5] - rec[:, 5]).mean())
    checked += 1
errs = np.array(errs); gerrs = np.array(gerrs)
print(f"episodes checked: {checked}  frames sampled: {len(errs)}")
print(f"all-6-mean L1: {errs.mean():7.1f}  p10 {np.percentile(errs,10):5.0f}  med {np.median(errs):5.0f}  p90 {np.percentile(errs,90):5.0f}")
print(f"gripper L1   : {gerrs.mean():7.1f}  p10 {np.percentile(gerrs,10):5.0f}  med {np.median(gerrs):5.0f}  p90 {np.percentile(gerrs,90):5.0f}")
print("Tick ranges: arm joints 0-4095, gripper 1195-2833.")
