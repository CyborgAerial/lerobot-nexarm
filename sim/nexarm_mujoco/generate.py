"""Seeded, physics-checked synthetic demonstrations. Never connects to hardware."""

import argparse
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
import calibration as cal
import mujoco
import numpy as np
from nexarm_sim import NexArmSim
from studio import FPS, HERE, HOME, KEYS, Episode
from verify import ik


def sample(seed, attempt):
    rng = np.random.default_rng([seed, attempt])
    u = rng.uniform
    half = u(0.0135, 0.018)
    return {
        "seed": seed,
        "attempt": attempt,
        "cube_xyz": [u(0.215, 0.267), u(-0.065, 0.065), half],
        "yaw": u(-0.18, 0.18),
        "red_rgb": [u(0.65, 0.98), u(0.04, 0.22), u(0.04, 0.2)],
        "mass_kg": u(0.018, 0.046),
        "friction": u(1.2, 2.2),
        "table_rgb": u(0.52, 1, 3).tolist(),
        "grid": u(4, 13),
        "light_pos": [u(-0.2, 0.6), u(-0.4, 0.4), u(0.85, 1.5)],
        "light_rgb": u(0.38, 0.85, 3).tolist(),
        "front_shift": u(-0.015, 0.015, 3).tolist(),
        "wrist_shift": u(-0.001, 0.001, 3).tolist(),
        "fov": u(52, 58, 2).tolist(),
        "speed": int(rng.integers(1750, 2201)),
        "acc": int(rng.integers(85, 116)),
        "start": (np.array(HOME) + rng.integers(-40, 41, 6) * [1, 1, 1, 1, 1, 0]).tolist(),
    }


def scene(p):
    spec = mujoco.MjSpec.from_file(str(HERE / "scene.xml"))
    cube = spec.geom("cube")
    cube.size[:] = p["cube_xyz"][2]
    cube.mass = p["mass_kg"]
    cube.rgba[:3] = p["red_rgb"]
    spec.body("cube").pos[:] = p["cube_xyz"]
    t = p["yaw"] / 2
    spec.body("cube").quat[:] = [np.cos(t), 0, 0, np.sin(t)]
    for geom in ("cube", "right_jaw_pad", "left_jaw_pad"):
        spec.geom(geom).friction[0] = p["friction"]
    spec.material("table").rgba[:3] = p["table_rgb"]
    spec.material("table").texrepeat[:] = p["grid"]
    spec.lights[0].pos[:] = p["light_pos"]
    spec.lights[0].diffuse[:] = p["light_rgb"]
    for i, name in enumerate(("front", "wrist")):
        cam = spec.camera(name)
        cam.pos[:] += p[name + "_shift"]
        cam.fovy = p["fov"][i]
    return NexArmSim(spec.compile(), motion_speed=p["speed"], motion_acc=p["acc"])


def plan(sim, p):
    poses = []
    for dz in (0.075, 0):
        q, err, tilt = ik(sim, np.array(p["cube_xyz"]) + [0, 0, dz], iters=50, seeds=1)
        if not np.isfinite(q).all() or not err < 0.001 or not tilt < 1:
            return []
        poses.append([cal.rad_to_counts(j, a) for j, a in zip(cal.ARM_JOINTS, q, strict=True)])
    above, low = poses
    opened, closed = cal.GRIPPER_COUNT_OPEN, cal.GRIPPER_COUNT_CLOSED
    return [
        (above + [opened], 34, 10),
        (low + [opened], 16, 12),
        (low + [closed], 24, 12),
        (above + [closed], 18, 15),
    ]


def held(sim):
    pads = set()
    for contact in sim.data.contact:
        names = {sim.model.geom(i).name for i in contact.geom}
        if "cube" in names:
            pads.update(names)
    return {"left_jaw_pad", "right_jaw_pad"} <= pads


def attempt(root, p):
    sim = scene(p)
    take = None
    try:
        phases = plan(sim, p)
        if not phases:
            return "unreachable"
        prev = np.array(p["start"])
        sim.reset(dict(zip(KEYS, prev, strict=True)))
        take = Episode(root, "Pick up the red cube")
        heights = []
        rate = 1 / (FPS * sim.dt)
        for phase, (goal, n, settle) in enumerate(phases):
            for i in range(n + settle):
                if (root / "STOP").exists():
                    return "cancelled"
                x = min(1, (i + 1) / n)
                values = np.rint(prev + (np.array(goal) - prev) * (x * x * (3 - 2 * x))).tolist()
                target = dict(zip(KEYS, values, strict=True))
                mujoco.mj_forward(sim.model, sim.data)
                if phase == 3 and i >= n + settle - 10:
                    height = float(sim.data.body("cube").xpos[2] - p["cube_xyz"][2])
                    if not height >= 0.05 or not held(sim):
                        return "failed hold"
                    heights.append(height)
                k = take.count
                take.add(sim.get_observation(), target, sim.data.time)
                sim.substeps = round((k + 1) * rate) - round(k * rate)
                sim.send_action(target)
            prev = np.array(goal)
        p["min_lift_m"] = min(heights)
        (take.path / "domain.json").write_text(json.dumps(p, indent=2))
        path = take.finish()
        take = None
        return path.name
    finally:
        sim.close()
        if take is not None:
            take.log.close()
            shutil.rmtree(take.path)


def generate(root, count, seed):
    if count < 1 or seed < 0:
        raise ValueError("Use positive count and nonnegative seed")
    root.mkdir(parents=True, exist_ok=True)
    if (root / "STOP").exists():
        return
    if any(root.iterdir()):
        raise ValueError("Choose a new empty batch directory")
    accepted = 0
    with (root / "attempts.jsonl").open("x") as log:
        for idx in range(count * 4):
            if (root / "STOP").exists():
                break
            if shutil.disk_usage(root).free < 2 * 1024**3:
                raise OSError("Less than 2 GiB free")
            p = sample(seed, idx)
            result = attempt(root, p)
            accepted += int(result.startswith("episode-"))
            log.write(json.dumps({"seed": seed, "attempt": idx, "result": result}) + "\n")
            log.flush()
            print(f"{accepted}/{count} saved   ·   attempt {idx + 1}: {result}", flush=True)
            if accepted == count:
                return
    if not (root / "STOP").exists():
        raise RuntimeError("Retry limit reached; retained successful episodes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episodes", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--output", type=Path, default=HERE / "recordings" / datetime.now().strftime("batch-%Y%m%d-%H%M%S-%f")
    )
    args = parser.parse_args()
    print(args.output, flush=True)
    generate(args.output, args.episodes, args.seed)
