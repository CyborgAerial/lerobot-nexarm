# Running the NexArm from a laptop

The arm is a pair of ESP32 boards (follower + leader) and two USB cameras, all
plugged into one laptop. Both arms take **12 V from their own adapters**; USB
carries data only. Nothing needs a GPU: teleoperation, recording and the
dashboard run on a 2-core laptop, and only training wants the machine with the
NVIDIA card.

This page is the order you do things in. Longer form and the measured pitfalls:
[`hermes/skills/embedded/nexarm/SKILL.md`](hermes/skills/embedded/nexarm/SKILL.md).

## 0. Plug it in

1. Follower ESP32 → laptop (its own USB port, not a hub if you can manage it).
2. Leader ESP32 → laptop.
3. Wrist camera → laptop.
4. Front / stand camera → laptop.
5. Both 12 V adapters → the arms. Leave them until the env is built.

## 1. One-time setup (Linux)

```bash
sudo apt install -y git git-lfs ffmpeg v4l-utils libportaudio2 espeak-ng
sudo usermod -aG dialout "$USER"     # serial access — then log out and back in
sudo usermod -aG video   "$USER"     # camera access
groups | tr ' ' '\n' | grep -E 'dialout|video'    # must print both
```

Without `dialout` every port open raises `PermissionError: [Errno 13]`, which
reads exactly like a missing board. Windows has no equivalent step — it uses
`COM*` ports and needs the CH340 driver if the ports never appear.

```bash
export GIT_LFS_SKIP_SMUDGE=1     # upstream's ~899 test fixtures are not needed
git clone https://github.com/CyborgAerial/lerobot-nexarm.git ~/lerobot-nexarm
cd ~/lerobot-nexarm
```

Environment. On a laptop with no NVIDIA GPU, install CPU torch first so you do
not pull 2.5 GB of CUDA libraries you cannot use:

```bash
uv venv --python 3.12 .venv && . .venv/bin/activate     # or: python3 -m venv .venv
uv pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
uv pip install -e ".[training,viz]"
uv pip install "pyserial>=3.5,<4.0"
```

`[training,viz]` is the right extra: the fork has **no `nexarm` extra** (the
README's `.[nexarm]` prints `does not provide the extra 'nexarm'` and installs
nothing), and `viz` is what brings `rerun`, without which teleoperate/record/
rollout fail on import.

With conda instead: `conda create -n nexarm python=3.12 -y && conda activate nexarm`
then the same `pip install` lines.

## 2. Preflight — is this laptop actually ready?

```bash
python examples/nexarm/preflight.py
```

It checks the interpreter, the packages, `dialout`/`video`, lists USB serial
ports (with `ID_PATH`, for pinning), compiles the sim scene if it is present,
and prints the exact teleop/record commands for what it found. It is **read-only**:
the only serial frame it can send is CMD 96 (read positions), the same one
`get_observation()` sends. It never writes a position, never touches torque and
never enters LeRobot mode, so it is safe with the arm powered.

Add the ports and cameras once you have them:

```bash
python examples/nexarm/preflight.py --follower /dev/ttyUSB0 --leader /dev/ttyUSB1 --cams 0 1 2
```

A good report looks like this:

```
[ok] follower probe: shoulder_pan=2043, shoulder_lift=2031, elbow_flex=1622, ...
[ok] camera 0: 640x480 mean=96 -> outputs/preflight/cam0.jpg
[ok] sim: scene.xml compiles: 13 bodies, 7 actuators
```

`--cams` writes a still per index into `outputs/preflight/`. **Classify them by
content, not by number**: wrist = gripper fingers over the mat, front = whole arm
+ mat + object, a face or a room = the laptop's built-in webcam, which must never
be bound as a robot camera. Indexes change on every replug.

Two CH340 boards are electrically identical and have no serial number, so port
roles can swap between replugs. Either confirm the roles with a teleop test, or
pin them by USB port path:

```bash
udevadm info -q property -n /dev/ttyUSB0 | grep ID_PATH
# /etc/udev/rules.d/99-nexarm.rules
SUBSYSTEM=="tty", KERNEL=="ttyUSB*", ENV{ID_PATH}=="pci-0000:00:14.0-usb-0:3:1.0", SYMLINK+="nexarm-follower"
SUBSYSTEM=="tty", KERNEL=="ttyUSB*", ENV{ID_PATH}=="pci-0000:00:14.0-usb-0:4:1.0", SYMLINK+="nexarm-leader"
sudo udevadm control --reload && sudo udevadm trigger
```

Then use `--follower-port /dev/nexarm-follower --leader-port /dev/nexarm-leader`
and replugs stop mattering.

There is **no calibration step**. The follower's first `connect()` writes a
default calibration file (homing 2048, full 0–4095 range); the zero pose comes
from the firmware, not from a pose you teach it.

## 3. Teleoperate (30 fps)

```bash
python examples/nexarm/teleoperate.py \
    --follower-port /dev/ttyUSB0 --leader-port /dev/ttyUSB1 \
    --front-cam 1 --wrist-cam 0 --fps 30
```

Confirm before recording: the follower tracks the leader, `shoulder_lift` is
mirrored, the jaws map, and the Rerun window shows **front (mat)** = the
workspace and **wrist (fingers)** = gripper + mat. Swapped views or a face in a
preview: fix the indexes now, a policy trained on them cannot see the table.

Stay clear of the arm on the first seconds — if the leader and follower start
far apart, the follower turns toward the leader (capped at 80 ticks per frame).
Stop with Ctrl+C: torque stays on at the last goal by design. To go limp, unplug
**12 V**, not USB.

## 4. Record (15 fps on a laptop)

```bash
python examples/nexarm/record.py \
    --follower-port /dev/ttyUSB0 --leader-port /dev/ttyUSB1 \
    --front-cam 1 --wrist-cam 0 --fps 15 \
    --repo-id local/nexarm_pick1 --task "Pick up the screwdriver" \
    --num-episodes 30 --episode-time 15 --reset-time 20
```

- Pass `--fps 15`, not 30: a laptop record loop (two cameras + serial + encode)
  cannot hold 30 Hz. If you see `Record loop is running slower (N Hz) than the
  target FPS`, drop the rate until it stops — the flag also stamps
  `--dataset.fps`, so timestamps match reality.
- A **new `--repo-id` for every capture**; never append to a folder you already
  trained on. Start with `--num-episodes 1` and a throwaway id, review it, then
  record the real set.
- One object, one taped spot on the mat, one home pose, no lighting or camera
  changes mid-dataset. Each kept episode: open → reach → close → lift clear of
  the mat → hold → back to the tape → same home.
- `r` / Left discards the take, `n` / Right keeps an early one, Esc saves what
  you kept. Discard bumps, frozen joints, an empty mat, or a wrist view of the
  ceiling.
- Recordings land in `~/.cache/huggingface/lerobot/local/<name>_<date>_<time>/`,
  not in the repo.

## 5. Train

On the GPU machine, or this laptop if it has one:

```bash
python -m lerobot.scripts.lerobot_train \
    --dataset.repo_id=local/nexarm_pick1 --dataset.root=<the timestamped folder> \
    --policy.type=act --policy.device=cuda \
    --output_dir=outputs/train/nexarm_act_pick1 \
    --batch_size=8 --steps=40000 --save_freq=10000 \
    --policy.push_to_hub=false --dataset.video_backend=pyav
```

Smoke-test first with `--steps=20 --save_freq=10` (about a minute) to prove the
dataset loads and CUDA is really there. `--batch_size=8` is the 8 GB VRAM value;
`--dataset.root` is required for a local set because the folder carries a
timestamp.

A CPU-only laptop can record and teleoperate fine but should not train — copy
the dataset folder to the GPU box (keep its timestamped name).

## 6. Roll it out

```bash
python examples/nexarm/rollout.py \
    --follower-port /dev/ttyUSB0 \
    --policy-path outputs/train/nexarm_act_pick1/checkpoints/last/pretrained_model \
    --strategy base
```

`--strategy base`, not the script default `sentry` (that one demands a dataset
repo). Pose the arm with teleop at the dataset's start pose first, Ctrl+C (torque
holds), then run rollout — startup reads a pose, and the script is told not to
drive back to it at shutdown.

Before that, `python examples/nexarm/dryrun_policy.py` prints the live pose, the
first action chunk and the drift, and saves the camera frames to `outputs/dryrun`
— put one beside a recorded start frame and compare viewpoint, object position
and lighting. A policy that replays its own data but misses live is a rig
mismatch, not a training fault.

## 7. Same laptop, no arm: the simulator

The repo also carries a MuJoCo model of the follower that speaks the driver's
own keys, in encoder counts:

```bash
cd sim/nexarm_mujoco
uv venv --python 3.12 .venv && . .venv/bin/activate
uv pip install -r requirements.txt
python fetch_assets.py && python build_model.py && python verify.py
```

Measured on an i7-12700KF: physics only **2276 frames/s** (one core is enough —
MuJoCo's CPU path is single-threaded), and **492 frames/s** with both 640×480
cameras on a GPU. Rendering needs a GL driver, not a discrete GPU: an integrated
Intel/AMD chip is fine. On a machine with no GL at all (VM, container) set
`MUJOCO_GL=egl` and expect Mesa `llvmpipe` to be triangle-bound at ~2.6 fps,
because Hiwonder's STLs total 629k triangles; decimating them to ~59k lifts that
to ~13 fps.

Useful before you own the arm: check a pose or a scripted trajectory, test IK
reach, and tune the servo model against the real step response
(`SERVO_LAG_S`, `MOTION_SPEED`, gains) — the sim is a starting model, not a
validated digital twin; its `README.md` lists exactly where it diverges.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `PermissionError: [Errno 13]` opening the port | not in `dialout` — `sudo usermod -aG dialout $USER`, re-login |
| No `/dev/ttyUSB*` at all | CH340 not enumerated: `dmesg \| tail`, try another cable/port (USB is data-only) |
| Follower does not move during teleop | wrong port for follower (swap the two), no 12 V, or a power cycle needed |
| `ModuleNotFoundError: serial` | env built with `.[nexarm]`; `uv pip install "pyserial>=3.5,<4.0"` |
| `ModuleNotFoundError: rerun` | missing `viz` extra: `uv pip install -e ".[training,viz]"` |
| Camera index shows a face / the room | that is the built-in webcam; re-run `--cams` and rebind by content |
| `Record loop is running slower` | lower `--fps` until it stops |
| `could not initialize GLFW` (viewer) | no `DISPLAY` for that shell; set `MUJOCO_GL=egl`, or run it inside the desktop session |
| `corrupt read 0/4095` spam | firmware artifact, ignorable unless the arm jitters |

Windows deltas: `COM6`/`COM7` instead of `/dev/ttyUSB*`, no `dialout`/`udev`,
DirectShow camera backend (already selected at runtime), and conda instead of a
venv — see [`hermes/SETUP-WINDOWS.md`](hermes/SETUP-WINDOWS.md) and
[`hermes/SETUP-UBUNTU.md`](hermes/SETUP-UBUNTU.md).
