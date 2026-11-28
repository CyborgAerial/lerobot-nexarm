import av, json
import numpy as np
import pyarrow.parquet as pq
import cv2
import os

root = os.path.expanduser('~/.cache/huggingface/lerobot/local/nexarm_pick3_20261127_080214')
out = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'outputs', 'p3cmp'))
os.makedirs(out, exist_ok=True)

info = json.load(open(root + '/meta/info.json'))
J = {n: i for i, n in enumerate(info['features']['observation.state']['names'])}

# get state mean and find closest episode start to the live pose
data = pq.read_table(root + '/data/chunk-000/file-000.parquet').to_pandas()
live = np.array([2346, 1525, 964, 2558, 2410, 1196])
best_ep, best_fi, best_l1 = None, None, 1e9
for ep in [9,10,11,13,14,15,17,19,22,28,33]:
    g = data[data['episode_index'] == ep]
    st = np.stack([np.asarray(x,dtype=float) for x in g['observation.state']])
    d = np.abs(st - live).mean(axis=1)
    fi = int(np.argmin(d))
    if d[fi] < best_l1:
        best_l1, best_ep, best_fi = d[fi], ep, fi
print('closest recorded start: ep', best_ep, 'frame', best_fi, 'L1', round(best_l1,1))

# front video global index for that row
gidx = data['episode_index'].to_numpy().tolist().index(best_ep)  # global offset base
# proper: gps start offsets
offs = {}
gp = 0
for e,g in data.groupby('episode_index'):
    offs[e] = gp; gp += len(g)
gidx = offs[best_ep] + 2  # frame 2 = start pose

cums, files = [], []
for p in sorted(__import__('pathlib').Path(root + '/videos/observation.images.front/chunk-000').glob('*.mp4')):
    c = av.open(str(p)); cums.append(c.streams.video[0].frames); files.append(p)
cum_start = np.concatenate([[0], np.cumsum(cums)])[:-1]

def grab(gidx, key):
    if key == 'front':
        fi = int(np.searchsorted(cum_start, gidx, side='right') - 1)
        off = int(gidx - cum_start[fi]); p = files[fi]
    else:
        p = root + '/videos/observation.images.wrist/chunk-000/file-000.mp4'; off = gidx
    c = av.open(str(p)); c.seek(int(off), any_frame=True)
    fr = next(c.decode(video=0)).to_ndarray(format='rgb24'); c.close()
    return fr

cv2.imwrite(out + 'rec_front.jpg', grab(gidx, 'front')[:, :, ::-1])
cv2.imwrite(out + 'rec_wrist.jpg', grab(gidx, 'wrist')[:, :, ::-1])
print('saved', out)
