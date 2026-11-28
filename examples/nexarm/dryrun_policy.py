#!/usr/bin/env python
"""Dry run: show what a trained policy WOULD do from the current pose. Sends no policy actions.

Pose the follower at the start pose first (teleop, then Ctrl+C so it holds).
This reads the follower state and both cameras the same way rollout does, runs
the policy once, and prints the first action chunk next to the current pose.
The only write to the arm is the normal hold-current-pose on disconnect.

Usage (from C:\\Users\\bon3z\\lerobot-nexarm with nexarm active):
  python examples/nexarm/dryrun_policy.py --follower-port COM6 --policy-path outputs/train/nexarm_act_pick3/checkpoints/last/pretrained_model --front-cam 1 --wrist-cam 0
"""

import argparse
import time
from pathlib import Path

import numpy as np
import torch

JOINTS = ["pan", "lift", "elbow", "wflex", "wroll", "grip"]
CLOSED = 2000  # gripper action above this = closing (1195 open, ~2300 on the handle)


def infer(policy_path: str, state: np.ndarray, wrist: np.ndarray, front: np.ndarray) -> np.ndarray:
    """Return the (chunk, 6) action chunk in follower ticks for one observation."""
    from lerobot.policies.act.modeling_act import ACTPolicy
    from lerobot.policies.factory import make_pre_post_processors
    from lerobot.policies.utils import prepare_observation_for_inference

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    policy = ACTPolicy.from_pretrained(policy_path).to(dev).eval()
    pre, post = make_pre_post_processors(
        policy.config,
        pretrained_path=policy_path,
        preprocessor_overrides={"device_processor": {"device": dev}},
    )
    obs = {
        "observation.state": state.astype(np.float32),
        "observation.images.wrist": np.ascontiguousarray(wrist),
        "observation.images.front": np.ascontiguousarray(front),
    }
    with torch.inference_mode():
        batch = pre(prepare_observation_for_inference(obs, torch.device(dev)))
        chunk = post(policy.predict_action_chunk(batch))
    return chunk.squeeze(0).cpu().numpy()


def report(state: np.ndarray, chunk: np.ndarray, fps: int = 30) -> None:
    def row(label: str, v: np.ndarray) -> None:
        print(f"{label:<22}" + " ".join(f"{x:6.0f}" for x in v))

    print(f"{'':<22}" + " ".join(f"{j:>6}" for j in JOINTS))
    row("current pose", state)
    closing = chunk[:, 5] > CLOSED
    close_i = int(np.argmax(closing)) if closing.any() else None
    for t in (0, 15, 30, 60):
        if t < len(chunk):
            row(f"policy action t={t / fps:.1f}s", chunk[t])
    if close_i is None:
        print("policy never closes the gripper in this chunk.")
        upto = len(chunk)
    else:
        row(f"policy at close {close_i / fps:.1f}s", chunk[close_i])
        upto = max(close_i, 1)
    drift = np.abs(chunk[:upto, :5] - state[:5]).max(axis=0)
    print(f"{'arm drift before close':<22}" + " ".join(f"{x:6.0f}" for x in drift))
    worst = float(drift.max())
    if worst > 60:
        print(f"RESULT: the policy moves the arm up to {worst:.0f} ticks away from this pose before closing.")
        print("        That pulls the jaws off the handle. The policy does not accept this start pose.")
    else:
        print(f"RESULT: the policy holds this pose (max {worst:.0f} ticks) and then closes. The start pose is accepted.")


def main() -> None:
    p = argparse.ArgumentParser(description="Print a policy's first action chunk without moving the arm")
    p.add_argument("--follower-port", required=True)
    p.add_argument("--policy-path", required=True)
    p.add_argument("--front-cam", type=int, default=1)
    p.add_argument("--wrist-cam", type=int, default=0)
    p.add_argument("--fps", type=int, default=30)
    args = p.parse_args()

    from lerobot.cameras import default_capture_backend
    from lerobot.cameras.opencv import OpenCVCameraConfig
    from lerobot.cameras.opencv.configuration_opencv import Cv2Backends, Cv2Rotation
    from lerobot.motors.nexarm.nexarm import JOINT_NAMES
    from lerobot.robots.nexarm_follower import NexArmFollower, NexArmFollowerConfig

    cams = {
        "wrist": OpenCVCameraConfig(
            index_or_path=args.wrist_cam, width=320, height=240, fps=args.fps, fourcc="MJPG",
            backend=default_capture_backend(), rotation=Cv2Rotation.ROTATE_180,
        ),
        "front": OpenCVCameraConfig(
            index_or_path=args.front_cam, width=640, height=480, fps=args.fps,
            backend=default_capture_backend()
        ),
    }
    robot = NexArmFollower(NexArmFollowerConfig(port=args.follower_port, cameras=cams))
    robot.connect()
    try:
        obs = None
        for i in range(6):
            obs = robot.get_observation()
            s = [obs[f"{n}.pos"] for n in JOINT_NAMES]
            print(f"state read {i}: " + " ".join(f"{x:6.0f}" for x in s))
            time.sleep(0.2)
        state = np.array([obs[f"{n}.pos"] for n in JOINT_NAMES], dtype=np.float32)
        wrist, front = obs["wrist"], obs["front"]
    finally:
        robot.disconnect()

    out = Path("outputs/dryrun")
    out.mkdir(parents=True, exist_ok=True)
    from PIL import Image

    Image.fromarray(wrist).save(out / "live_wrist.jpg")
    Image.fromarray(front).save(out / "live_front.jpg")
    print(f"saved what the policy saw to {out.resolve()}")

    report(state, infer(args.policy_path, state, wrist, front), args.fps)


if __name__ == "__main__":
    main()
