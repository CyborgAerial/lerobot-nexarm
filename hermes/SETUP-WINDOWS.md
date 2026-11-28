# NexArm on Windows — bootstrap

**On Ubuntu? Use `SETUP-UBUNTU.md` instead** — different packages, device names,
launchers and speech engine.

Assumes Windows 11, an NVIDIA GPU (the original rig: RTX 4060 8 GB, driver 566.07 /
CUDA 12.7), and a free USB port per device: two ESP32 arm boards, two USB cameras,
two 12 V adapters.

## 1. Prereqs

- Miniconda for Windows, normally `%USERPROFILE%\miniconda3` — the `.bat` launchers
  look there first and print a clear error otherwise (set `CONDA_ROOT` inside them).
- Git for Windows with Git LFS (`git lfs version`).
- NVIDIA driver with CUDA 12.x support: the torch build here is `cu126`.
- CH340 USB-serial driver if the arm ports do not appear.

## 2. Clone

Skip the LFS download — this project tracks ~899 test fixtures under
`tests/artifacts/**` through Git LFS, nothing NexArm work touches, and they are big:

    set GIT_LFS_SKIP_SMUDGE=1
    git clone https://github.com/CyborgAerial/lerobot-nexarm.git lerobot-nexarm
    cd lerobot-nexarm

Remote layout on the original clone: `origin` = that fork, `upstream` =
`Hiwonder/lerobot-nexarm` (the `Hiwonder-official/` name only redirects now), `mine` =
a private mirror that `push_snapshot.bat` force-updates with a fixture-free snapshot.

## 3. Environment

    conda create -n nexarm python=3.12 -y
    conda activate nexarm
    pip install -e ".[training,viz]"
    pip install "pyserial>=3.5,<4.0"
    pip install -r hermes\requirements-nexarm.txt
    python -c "from lerobot.robots.nexarm_follower import NexArmFollower; print('lerobot OK')"
    python -c "import torch; print(torch.__version__, torch.cuda.is_available())"

`pip install -e ".[training,viz]"` does not pull pyserial — that is the separate line above.
torch 2.11.0 and torchvision 0.26.0 are pinned together; a mismatched pair fails with
`torchvision::nms does not exist`. `cuda.is_available()` must print True.

## 4. Cameras and ports

Plug in follower ESP32, leader ESP32, wrist camera, stand camera. Both ESP32s
enumerate identically as USB-SERIAL CH340 — they get named by a teleop test, not by
the port list:

    python -m lerobot.scripts.lerobot_find_port     # predictably, one arm at a time
    python scripts\camera_snapshot.py              # -> outputs\camsnap\cam<N>.jpg

Classify those stills by content, never by index order:

- wrist camera: close-up of the gripper fingers over the cutting mat
- stand/front camera: the whole arm + mat + object
- the one that is a face or a room: the laptop's built-in webcam — never bind it

Then start the dashboard with what you found, no code edits:

    run_dashboard.bat --follower-port COM6 --leader-port COM7 --front-cam 1 --wrist-cam 0

## 5. Copy the data that is not in git

From the old laptop (share, USB drive, or `scp`):

    robocopy "<old>\lerobot-nexarm\outputs\train\nexarm_act_pick3\checkpoints\last\pretrained_model" outputs\train\nexarm_act_pick3\checkpoints\last\pretrained_model /E
    robocopy "<old>\.cache\huggingface\lerobot\local\nexarm_pick3_20261127_080214" "%USERPROFILE%\.cache\huggingface\lerobot\local\nexarm_pick3_20261127_080214" /E

Keep the dataset's timestamped folder name — LeRobot resolves it by that path.

Vosk model for voice control (or copy `models\` across):

    curl -L -o vosk.zip https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
    tar -xf vosk.zip -C models

## 6. First run

    run_dashboard.bat ...        REM terminal 1
    run_voice.bat --commands     REM prints the spoken phrase list, then exits
    run_voice.bat                REM terminal 2 — say "next arm status"

## 7. Verification checklist

| Check | Expected |
|---|---|
| `curl http://127.0.0.1:8000/api/status` | ports, cams, `job.running: false` |
| dashboard → Snapshot cameras | wrist = fingers/mat, front = arm + mat + object |
| dashboard → Teleop on | follower tracks the leader, `shoulder_lift` mirrored |
| `python web\voice_selftest.py` | `0 failure(s)` |
| voice: "next arm status" | speaks the ports and job state |
| `python web\voice.py --probe-mic` | `16000 Hz OK` with a non-zero RMS |

## 8. Expectations

- The trained policy is **rig-specific**: same lighting, same mat, cameras taped,
  object on its taped spot, arm started at `pickup_home`. Move the desk and it will
  miss — re-record rather than retrain blindly (see the skill's record/train/rollout
  section and `references/dataset-review.md`).
- Nothing here involves the Pi/Hailo payload; that is a separate machine.
- Push credentials on the new machine: `git config --global credential.https://github.com.helper wincred`
  then a token via `git credential approve`, or `gh auth login`.
