"""Export completed Studio episodes locally using this checkout's dataset writer."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from lerobot.datasets.lerobot_dataset import LeRobotDataset


def export(dest):
    episodes = sorted(dest.parent.glob("episode-*"))
    if not episodes or dest.exists():
        raise ValueError("Need saved episodes and a new output path")
    infos = [json.loads((ep / "info.json").read_text()) for ep in episodes]
    keys = infos[0]["keys"]
    fps = infos[0]["fps"]
    features = {
        k: {"dtype": "float32", "shape": (len(keys),), "names": keys} for k in ("observation.state", "action")
    }
    for cam in ("front", "wrist"):
        features["observation.images." + cam] = {
            "dtype": "image",
            "shape": (480, 640, 3),
            "names": ["height", "width", "channels"],
        }
    tmp = dest.with_name(".partial-" + dest.name)
    repo = "local/" + dest.name
    ds = LeRobotDataset.create(
        repo_id=repo, root=tmp, features=features, fps=fps, robot_type="nexarm_follower", use_videos=False
    )
    for ep, info in zip(episodes, infos, strict=True):
        if info["keys"] != keys or info["fps"] != fps:
            raise ValueError("Mismatched capture settings")
        with (ep / "frames.jsonl").open() as rows:
            count = 0
            for line in rows:
                row = json.loads(line)
                if row["index"] != count:
                    raise ValueError("Frame sequence interrupted")
                frame = {
                    "task": info["task"],
                    "observation.state": np.asarray(row["state"], dtype=np.float32),
                    "action": np.asarray(row["action"], dtype=np.float32),
                }
                for cam in ("front", "wrist"):
                    with Image.open(ep / cam / f"{count:06d}.jpg") as img:
                        frame["observation.images." + cam] = np.array(img)
                ds.add_frame(frame)
                count += 1
            if count != info["frames"]:
                raise ValueError("Frame count mismatch")
        ds.save_episode()
    ds.finalize()
    check = LeRobotDataset(repo_id=repo, root=tmp)
    if len(check) != sum(i["frames"] for i in infos) or check.num_episodes != len(episodes):
        raise ValueError("Dataset readback failed")
    print(len(check), check[0]["observation.images.front"].shape, check[len(check) - 1]["action"])
    tmp.rename(dest)


if __name__ == "__main__":
    export(Path(sys.argv[1]))
