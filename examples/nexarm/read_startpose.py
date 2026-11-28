import json, os, numpy as np, pyarrow.parquet as pq
# the pick3 capture, timestamped by LeRobot when it was written; point this at
# whatever local/<name>_<stamp> folder your machine has (see the skill's record section)
root = os.path.expanduser('~/.cache/huggingface/lerobot/local/nexarm_pick3_20261127_080214')
info = json.load(open(root + '/meta/info.json'))
J = {n: i for i, n in enumerate(info['features']['observation.state']['names'])}
data = pq.read_table(root + '/data/chunk-000/file-000.parquet').to_pandas()
ep = [9, 10, 11, 13, 14, 15, 17, 19, 22, 28, 33]
print('ep  start_state_frame2   first_closed_state')
for e in ep:
    d = data[data['episode_index'] == e]
    st = np.stack([np.asarray(x, dtype=float) for x in d['observation.state']])
    act = np.stack([np.asarray(x, dtype=float) for x in d['action']])
    s2 = [int(x) for x in st[2]]
    closed = int(np.where(act[:, J['gripper.pos']] > 2000)[0][0])
    sc = [int(x) for x in st[closed]]
    print(f'{e:2d}  {s2}   {sc}')
starts = np.array([[int(x) for x in data[data.episode_index == e].iloc[2]['observation.state']] for e in ep])
print('mean start:', starts.mean(0).round().astype(int).tolist())
