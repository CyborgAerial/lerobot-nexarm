"""Studio ACT worker. Local dual-camera training and closed-loop MuJoCo evaluation."""

import io
import json
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import mujoco
import numpy as np
import torch
from generate import held, sample, scene
from PIL import Image
from studio import FPS, HERE, KEYS, LIMITS

sys.path.insert(0, str(HERE.parents[1] / "src"))
from lerobot.configs.types import FeatureType, PolicyFeature
from lerobot.policies.act.configuration_act import ACTConfig
from lerobot.policies.act.modeling_act import ACTPolicy

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
torch.set_num_threads(4)
CAMS = ("front", "wrist")
STATE = "observation.state"
CHUNK = 20
SIZE = (96, 72)


def status(out, text, **values):
    path = out / "pending.json"
    path.write_text(json.dumps({"text": text, **values}))
    path.replace(out / "status.json")
    print(text, flush=True)


def frames(folder):
    if (folder / "meta/info.json").exists():
        import pyarrow.parquet as pq

        info = json.loads((folder / "meta/info.json").read_text())
        if info["fps"] != FPS or any(info["features"][k]["names"] != KEYS for k in (STATE, "action")):
            raise ValueError("Use Studio exports with matching joint order and FPS")
        for path in sorted((folder / "data").rglob("*.parquet")):
            for group in pq.ParquetFile(path).iter_batches(batch_size=16):
                for r in group.to_pylist():
                    yield (
                        r["episode_index"],
                        r["frame_index"],
                        r[STATE],
                        r["action"],
                        [io.BytesIO(r["observation.images." + c]["bytes"]) for c in CAMS],
                    )
    else:
        for ep in sorted(folder.glob("episode-*")):
            meta = json.loads((ep / "info.json").read_text())
            if meta["keys"] != KEYS or meta["fps"] != FPS:
                raise ValueError("Unexpected joint order or FPS")
            with (ep / "frames.jsonl").open() as rows:
                for line in rows:
                    r = json.loads(line)
                    yield (
                        ep,
                        r["index"],
                        r["state"],
                        r["action"],
                        [ep / c / f"{r['index']:06d}.jpg" for c in CAMS],
                    )


def resize(img):
    return np.asarray(img.convert("RGB").resize(SIZE, Image.Resampling.BILINEAR))


def pack(rgb, states, norm):
    data = {STATE: (states - norm[0]) / norm[1]}
    for i, c in enumerate(CAMS):
        data["observation.images." + c] = (
            torch.from_numpy(rgb[:, i]).permute(0, 3, 1, 2).to(DEVICE).float() / 127.5 - 1
        )
    return data


def train(folder, out, steps, batch, seed):
    torch.manual_seed(seed)
    status(out, "Reading frames and resizing both cameras…")
    with TemporaryDirectory(dir=out) as temp:
        path = Path(temp) / "pixels"
        states = []
        actions = []
        ends = []
        previous = None
        start = 0
        with path.open("wb") as cache:
            for ep, index, state, action, images in frames(folder):
                if (out / "STOP").exists():
                    return
                if previous != ep:
                    ends.extend([len(states)] * (len(states) - start))
                    start = len(states)
                    previous = ep
                if index != len(states) - start:
                    raise ValueError("Discontinuous episode")
                for image in images:
                    with Image.open(image) as im:
                        cache.write(resize(im).tobytes())
                states.append(state)
                actions.append(action)
                if len(states) % 200 == 0:
                    status(out, f"Preparing image pairs: {len(states)}")
        total = len(states)
        if not total:
            raise ValueError("No Studio episodes found")
        ends.extend([total] * (total - start))
        ends = torch.tensor(ends)
        rgb = np.memmap(path, dtype="uint8", mode="r", shape=(total, 2, SIZE[1], SIZE[0], 3))
        states = torch.tensor(states, dtype=torch.float32, device=DEVICE)
        actions = torch.tensor(actions, dtype=torch.float32, device=DEVICE)
        norm = torch.stack(
            [x for v in (states, actions) for x in (v.mean(0), v.std(0, unbiased=False).clamp_min(10))]
        )
        inputs = {STATE: PolicyFeature(FeatureType.STATE, (6,))}
        for c in CAMS:
            inputs["observation.images." + c] = PolicyFeature(FeatureType.VISUAL, (3, SIZE[1], SIZE[0]))
        cfg = ACTConfig(
            input_features=inputs,
            output_features={"action": PolicyFeature(FeatureType.ACTION, (6,))},
            device=DEVICE,
            pretrained_backbone_weights=None,
            dim_model=128,
            n_heads=4,
            dim_feedforward=512,
            n_encoder_layers=2,
            n_decoder_layers=1,
            chunk_size=CHUNK,
            n_action_steps=8,
            use_vae=False,
            push_to_hub=False,
        )
        policy = ACTPolicy(cfg).to(DEVICE).train()
        opt = torch.optim.AdamW(policy.parameters(), lr=0.00015, weight_decay=0.0001)
        with (out / "loss.jsonl").open("w") as history:
            for step in range(1, steps + 1):
                if (out / "STOP").exists():
                    return
                idx = torch.randint(total, (batch,))
                future = idx[:, None] + torch.arange(CHUNK)
                stop = ends[idx, None]
                data = pack(rgb[idx.numpy()], states[idx], norm)
                data["action_is_pad"] = (future >= stop).to(DEVICE)
                data["action"] = (actions[torch.minimum(future, stop - 1)] - norm[2]) / norm[3]
                opt.zero_grad(set_to_none=True)
                loss, _ = policy(data)
                if not torch.isfinite(loss):
                    raise ValueError("Nonfinite training loss")
                loss.backward()
                torch.nn.utils.clip_grad_norm_(policy.parameters(), 1.0)
                opt.step()
                value = loss.item()
                history.write(json.dumps([step, value]) + "\n")
                history.flush()
                if step == 1 or step % 5 == 0 or step == steps:
                    status(
                        out,
                        f"{DEVICE.upper()}   ·   Step {step}/{steps}   ·   L1 {value:.4f}",
                        step=step,
                        loss=value,
                    )
        tmp = out / "saving"
        policy.save_pretrained(tmp)
        (tmp / "studio.json").write_text(
            json.dumps(
                {
                    "normalization": norm.tolist(),
                    "dataset": str(folder),
                    "seed": seed,
                    "frames": total,
                    "steps": steps,
                    "batch": batch,
                    "keys": KEYS,
                    "size": SIZE,
                }
            )
        )
        tmp.rename(out / "policy")
        status(
            out,
            f"Trained on {total} frames   ·   {steps} steps   ·   final L1 {value:.4f}",
            step=step,
            loss=value,
        )


def evaluate(folder, out, trials, seed):
    status(out, "Loading saved ACT weights…")
    meta = json.loads((folder / "studio.json").read_text())
    if meta["keys"] != KEYS or tuple(meta["size"]) != SIZE:
        raise ValueError("Incompatible Studio policy")
    norm = torch.tensor(meta["normalization"], device=DEVICE)
    policy = ACTPolicy.from_pretrained(folder, local_files_only=True).to(DEVICE).eval()
    wins = 0
    for trial in range(trials):
        if (out / "STOP").exists():
            return
        params = sample(seed, trial)
        sim = scene(params)
        policy.reset()
        try:
            sim.reset(dict(zip(KEYS, params["start"], strict=True)))
            camera = mujoco.MjvCamera()
            mujoco.mjv_defaultFreeCamera(sim.model, camera)
            camera.lookat[:] = (0.16, 0, 0.14)
            camera.distance = 0.63
            camera.azimuth = 120
            camera.elevation = -20
            commands = []
            streak = 0
            best = 0
            peak = 0
            for frame in range(180):
                began = time.monotonic()
                if (out / "STOP").exists():
                    return
                mujoco.mj_forward(sim.model, sim.data)
                obs = sim.get_observation()
                height = float(sim.data.body("cube").xpos[2] - params["cube_xyz"][2])
                peak = max(peak, height)
                streak = streak + 1 if height >= 0.05 and held(sim) else 0
                best = max(best, streak)
                rgb = np.stack([resize(Image.fromarray(obs[c])) for c in CAMS])[None]
                state = torch.tensor([[obs[k] for k in KEYS]], device=DEVICE)
                with torch.inference_mode():
                    values = (
                        (policy.select_action(pack(rgb, state, norm))[0] * norm[3] + norm[2]).cpu().numpy()
                    )
                if not np.isfinite(values).all():
                    raise ValueError("Invalid target")
                target = [int(np.clip(round(v), *bounds)) for v, bounds in zip(values, LIMITS, strict=True)]
                commands.append(target)
                if frame % 2 == 0 or frame == 179:
                    sim.renderer.update_scene(sim.data, camera=camera)
                    view = Image.new("RGB", (960, 480))
                    view.paste(Image.fromarray(sim.renderer.render()))
                    for i, c in enumerate(CAMS):
                        view.paste(Image.fromarray(obs[c]).resize((320, 240)), (640, i * 240))
                    tmp = out / "live.jpg"
                    view.save(tmp, quality=88)
                    tmp.replace(out / "view.jpg")
                    status(
                        out,
                        f"Trial {trial + 1}/{trials}   ·   Lift {height * 1000:.0f} mm   ·   {wins + int(best >= 10)} successful",
                        step=trial * 180 + frame + 1,
                    )
                rate = 1 / (FPS * sim.dt)
                sim.substeps = round((frame + 1) * rate) - round(frame * rate)
                sim.send_action(dict(zip(KEYS, target, strict=True)))
                time.sleep(max(0, 1 / FPS - time.monotonic() + began))
            wins += int(best >= 10)
            with (out / "scores.jsonl").open("a") as log:
                log.write(
                    json.dumps(
                        {
                            **params,
                            "policy": str(folder),
                            "commands": commands,
                            "peak_m": peak,
                            "hold_frames": best,
                            "success": best >= 10,
                        }
                    )
                    + "\n"
                )
        finally:
            sim.close()
    status(out, f"Finished   ·   {wins}/{trials} successful grasps   ·   seed {seed}", step=trials * 180)


if __name__ == "__main__":
    mode, source, destination, *args = sys.argv[1:]
    {"train": train, "evaluate": evaluate}[mode](Path(source), Path(destination), *map(int, args))
