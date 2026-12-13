# NexArm MuJoCo model

A MuJoCo model of the Hiwonder NexArm follower, built from Hiwonder's URDF and
corrected so it can be simulated. `nexarm_sim.py` wraps it with the same
observation/action keys and units (raw encoder counts) as this repo's real-arm
driver, `lerobot.robots.nexarm_follower.NexArmFollower`. It does not import
`lerobot`, so it runs in a small separate environment.

This is a starting model, not a validated digital twin. The section
"Measure these" lists what has to be checked against your arm.

## ACT training and live evaluation

Use **ACT / Train & evaluate** at the top of Studio. The training worker uses
`.venv-export` (install or update it with the export instructions below).
Choose a `batch-*` directory or the image-backed `lerobot-*` export inside it.
**Train ACT** fits the local checkout's ACTPolicy; settings are optimizer steps,
minibatch size and seed. The loss plot shows sampled training L1, not validation.
The included environment uses CPU. A compatible CUDA-enabled Torch/torchvision
pair in that environment enables automatic GPU selection. Inputs are six measured
counts and both RGB views resized to 96×72. This compact ACT uses a ResNet18
trained from scratch, 20-action chunks, no VAE, and masks episode boundaries.
A temporary disk cache holds resized RGB pairs. Stop cancels without saving a
partial model. A completed run automatically selects its policy folder.

**Watch trials** loads the selected Studio policy and runs 180 frames per trial
with a new randomized scene for each trial index. Use a different seed from data
generation; repeat the evaluation seed to compare policies. Only observations
feed inference. The controller replans after eight actions, clamps requested counts
to simulator limits, and does not call the expert. A success requires at least ten
consecutive samples with both pads contacting the cube at ≥50 mm lift. This counts
successful lifts even if the cube drops later. These are not hardware results.

Run folder opens `recordings/act/<run>/` (git-ignored). Keep `policy/studio.json`
with config and weights: it holds preprocessing statistics. `loss.jsonl` logs steps;
evaluation `scores.jsonl` records each scene, commands and outcome. The panel
shows live images; only the latest composite is kept. Closing the panel hides it;
use Stop to cancel. Smoke tests after generating and exporting a batch:
`.venv-export/bin/python check_act.py` and `xvfb-run -a .venv/bin/python check_panel.py`.

## Automatic red-cube demonstrations

In Studio, set Episodes and Seed and click **Generate**. This runs a separate
simulation, not the live manual cameras. **Stop batch** cancels the current attempt,
keeping finished picks. **Open batch** opens the latest batch. **Export batch**
writes a LeRobot dataset there, separate from manual recordings. Use a different
seed for new scenes; repeating a seed repeats the sampling sequence.

```bash
# From sim/nexarm_mujoco, after setup. A new batch directory is printed at startup.
.venv/bin/python generate.py --episodes 20 --seed 123
# For any prior batch, replace BATCH with its directory name; destination must be new.
.venv-export/bin/python export_studio.py recordings/BATCH/lerobot-data
.venv/bin/python check_generate.py
```

Each attempt varies cube position, yaw, edge length (27–36 mm), red shade, mass,
friction, table tint/checker spacing, lighting, camera offsets and fields of view,
starting counts and servo speed/acceleration. The IK controller uses the known cube
location. It interpolates targets through approach, descent, pinch and lift. Only
picks with both pads contacting the cube and at least 50 mm of lift at each of the
last 10 sampled frames are saved. The run stops after four attempts per requested
success on average or below 2 GiB of free space. Monitor disk space for large exports.

`recordings/batch-*/attempts.jsonl` logs outcomes. Each saved episode includes
`domain.json` with sampled parameters and minimum final lift. Keep the raw batch
for provenance; this sidecar is not included in LeRobot features. Varying scenes
does not validate real robot calibration. Do not replay these targets on hardware.

## Interactive Studio (Ubuntu desktop)

From this directory after the model setup below, run `.venv/bin/python studio.py`.
This runs only the simulated servos, never a serial port. Drag to orbit, scroll to zoom,
and double-click to recenter. The wrist and front cameras stay fixed to their mounts.
The numbers are measured → requested encoder counts. Moving several sliders is allowed.

1. Reset the scene, name the task, and click Record. Recording resumes paused physics.
2. Try **Above cube → Lower → Close → Above cube**, waiting for each move to settle.
   Presets target the original cube location; only Reset scene restores the cube.
3. Pause freezes physics and recording. Stop & save keeps the episode. Discard removes
   only the unsaved take. Reset is disabled during recording.
4. Open folder shows `recordings/`. Each episode has `info.json`, `frames.jsonl` and
   numbered high-quality JPEGs in `front/` and `wrist/`. State and images are sampled
   before applying the matching target. Sampling is 30 Hz in simulation time, not
   guaranteed wall-clock speed. Hidden `.take-*` folders are unfinished captures.
5. **Export LeRobot** converts all completed episodes to a new local image-backed
   dataset under `recordings/lerobot-*` with this checkout's writer. No uploads.
   Keep sufficient disk space for both copies. See `recordings/export.log` for errors.
   This requires a separate optional CPU environment, installed once:

```bash
uv venv --python 3.12 .venv-export
uv pip install --python .venv-export/bin/python --torch-backend cpu -r requirements-export.txt
```

Test the capture UI without opening a desktop window:
`MUJOCO_GL=egl xvfb-run -a .venv/bin/python check_studio.py`.

## Use

```bash
cd ~/lerobot-nexarm/sim/nexarm_mujoco   # = <repo root>/sim/nexarm_mujoco

# One-time env. This box has python3 (3.14) but no `python` and no system pip,
# so build a venv with uv instead of using `pip install`.
uv venv --python 3.12 .venv && . .venv/bin/activate
uv pip install -r requirements.txt

python fetch_assets.py       # once: download Hiwonder's URDF + meshes (31 MB, not committed)
python build_model.py        # generate nexarm.xml + scene.xml from calibration.py
python verify.py             # run the checks below, write images to out/ (headless is fine)
python -m mujoco.viewer --mjcf=scene.xml   # interactive viewer (needs DISPLAY)
```

Alternative without a venv, one command per line:

```bash
uv run --no-project --python 3.12 --with-requirements requirements.txt python verify.py
```

If the viewer dies with `could not initialize GLFW`, you are outside the desktop
session. On this machine the running session is GNOME/Wayland with Xwayland on
`:0`, and its cookie is not in `~/.Xauthority`, so:

```bash
DISPLAY=:0 XAUTHORITY=/run/user/1000/.mutter-Xwaylandauth.* python -m mujoco.viewer --mjcf=scene.xml
```

The URDF, meshes and generated XML are git-ignored: Hiwonder/NexArm has no
licence file, so its assets are downloaded rather than redistributed here.

```python
from nexarm_sim import NexArmSim

sim = NexArmSim()  # 30 fps, cameras "front" and "wrist", 640x480
obs = sim.reset()  # {"shoulder_pan.pos": 2048.0, ..., "gripper.pos": 1195.0, "front": img, "wrist": img}
sim.send_action({"shoulder_pan.pos": 2300, "gripper.pos": 2780})  # advances one frame (1/30 s)
obs = sim.get_observation()
```

## Files

| File | Purpose |
| --- | --- |
| `calibration.py` | Every constant, tagged `[vendor]`, `[kit]`, `[derived]` or `[assumed]` |
| `fetch_assets.py` | Downloads the URDF and STLs from Hiwonder/NexArm at a pinned commit |
| `build_model.py` | URDF -> `nexarm.xml` (robot) and `scene.xml` (table, cube, front camera) |
| `nexarm_sim.py` | Servo model + LeRobot-compatible `reset / get_observation / send_action` |
| `verify.py` | Hold, gravity, step, multi-joint and grasp checks |
| `vendor/`, `meshes/` | Hiwonder's URDF and STLs, unmodified (downloaded, git-ignored) |

## What was changed from the vendor URDF

| Vendor URDF | This model |
| --- | --- |
| Masses sum to 0.40 kg (mesh volume x water density) | Scaled uniformly to the published 1.3 kg |
| Jaw joints have zero travel | 25.4 mm per jaw, 50.8 mm max opening |
| All joints limited to +/-2.09 rad | Limits from the vendor servo count ranges |
| No damping, friction or rotor inertia | Added per joint (assumed values) |
| Meshes used as colliders | Meshes visual only; one box per link, pad boxes on the fingers |
| No actuators | Torque motors driven by a servo model; position actuators on the jaws |
| No cameras | `wrist` (on `camera_link`) and `front` (in `scene.xml`) |
| Pinion joint `gripper_base_joint` | Welded; it is cosmetic |

## Counts <-> joints

`q = sign * (counts - center) / 651.9` rad, URDF zero pose = arm standing with the forearm folded down.

| Driver key | MJCF joint | center | sign | count range | range (rad) |
| --- | --- | --- | --- | --- | --- |
| shoulder_pan | joint1 | 2048 | +1 | 341..3755 | -2.62..+2.62 |
| shoulder_lift | joint2 | 2048 | -1 | 1195..2901 | -1.31..+1.31 |
| elbow_flex | joint3 | 1198 | -1 | 1024..3072 | -2.87..+0.27 |
| wrist_flex | joint4 | 1200 | +1 | 683..3413 | -0.79..+3.39 |
| wrist_roll | joint5 | 2048 | +1 | 1024..3072 | -1.57..+1.57 |
| gripper | both jaws | open 1195 | | jaws met 2780 | 0..25.4 mm per jaw |

Gripper polarity and the 2780 jaws-met reading are from this kit (`examples/nexarm/gripper.py`).

## Verification results (`python verify.py`)

- **Hold:** residual velocity 1e-3 rad/s, drift 3.4 counts (gravity droop).
- **Gravity:** worst shoulder torque 1.9 N*m unloaded, 4.3 N*m with 500 g at 0.49 m; limit 6.0 N*m.
- **Step (0.6 rad):** rise 200-233 ms, settle 400-500 ms, overshoot under 3 %, final error under 7 counts.
- **All channels at once:** final error under 10 counts, torque never saturated.
- **Grasp:** IK reaches the cube top-down with 0.00 mm error; the 30 mm cube is lifted 70 mm,
  held with 21.6 N per pad, and slips 1.6 mm during a +/-0.5 rad base swing.
  `gripper.pos` reads 1880 against a command of 2780, i.e. the jaws stall on the object.

## Open conflicts in the vendor sources

1. **Counts per radian.** This model uses 4096 counts per turn (651.9/rad) for every servo.
   The ROS config uses 626.8 / 591.5 / 624.6 / 586.9 for joints 1-4; the PC tool uses a
   240 deg span (977.8/rad) for joints 1, 5 and 6.
2. **Wrist-roll direction.** ROS config and PC tool disagree; ROS is followed.
3. **wrist_flex centre.** 1200 (ROS) vs 1238 (PC tool); 1200 is used. Difference is 3.3 deg.
4. **Servo torque.** Product page says 65 kg.cm; the plugin README names the HX-30HM, sold as 30 kg.cm.
   6.0 N*m is used because 2.94 N*m cannot hold the rated payload at full reach.
5. **Horn offsets.** This kit needs `HORN_OFFSET` of -858 / +100 / +1070 counts between leader and
   follower on elbow_flex / wrist_flex / wrist_roll, so the follower's zero counts for those joints
   may not be Hiwonder's nominal centres used here.

## Measure these (highest impact first)

1. **Counts per radian and sign, per joint.** Read `<joint>.pos`, rotate the joint 90 deg against a
   square, read again. 1024 counts confirms 651.9/rad. Note which way the count moves. Fix `ARM_JOINTS`.
2. **Zero pose.** Put the real arm in the standing pose of `out/home.png`; the counts should match `center`.
3. **Gripper.** Caliper the max pad opening (model: 50.8 mm). Then close on an object of known width
   and read `gripper.pos`: the model predicts 1880 for 30 mm. A mismatch means `JAW_STROKE_M` is off.
4. **Servo response.** Command a 400-count step on the real arm while logging `get_observation()` at 30 Hz.
   Compare with `verify.py` step output and adjust `SERVO_LAG_S`, `ACC_UNIT_COUNTS_PER_S2`, the gains.
5. **Masses.** Total is right by construction; the split between links is not. Weigh the gripper
   assembly if you can, or randomize link masses +/-30 % during data generation.
6. **Cameras.** Wrist camera pose comes from the URDF's camera mesh, which may not be the camera in
   your kit. Front camera pose and both fields of view (55 deg vertical) are placeholders.

## Not modelled

- Arm self-collision (links collide with the table and objects only).
- Backlash, encoder noise, serial latency, and the corrupt-read filtering in the driver.
- Collider shapes are bounding boxes, so contact between the arm body and objects is coarse.
