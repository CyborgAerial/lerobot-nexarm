# NexArm on Ubuntu — bootstrap

Counterpart of `SETUP-WINDOWS.md`; same hardware (two ESP32 arm boards, two USB
cameras, two 12 V adapters, an NVIDIA GPU for training), different plumbing. The
code picks its platform behaviour at runtime, so nothing here requires editing.

## 1. Packages

    sudo apt update
    sudo apt install -y git git-lfs python3-pip ffmpeg libportaudio2 espeak-ng v4l-utils curl

    # GPU driver, if the box is new — then reboot
    ubuntu-drivers autoinstall

    # serial access: do this BEFORE plugging the arms in
    sudo usermod -aG dialout "$USER"          # then log out and back in
    groups | tr ' ' '\n' | grep -w dialout    # must print "dialout"

Without the dialout group every port open fails with `PermissionError: [Errno 13]`,
which reads like a missing board.

## 2. Clone

    export GIT_LFS_SKIP_SMUDGE=1     # skip upstream's ~899 test fixtures (tests/artifacts/**)
    git clone https://github.com/CyborgAerial/lerobot-nexarm.git ~/lerobot-nexarm
    cd ~/lerobot-nexarm
    git remote -v                    # origin = your fork, upstream = Hiwonder/lerobot-nexarm, mine = private mirror

## 3. Environment

    conda create -n nexarm python=3.12 -y
    conda activate nexarm
    pip install -e ".[training,viz]"
    pip install "pyserial>=3.5,<4.0"                 # [training] already provides it; harmless
    pip install -r hermes/requirements-nexarm.txt
    python -c "from lerobot.robots.nexarm_follower import NexArmFollower; print('lerobot OK')"
    python -c "import torch; print(torch.__version__, torch.cuda.is_available())"

No conda? A venv works — `sudo apt install python3.12-venv`, then point the `.sh`
launchers at it with `CONDA_ROOT=... ./run_dashboard.sh`. They look in `CONDA_ROOT`
(default `~/miniconda3`), then `~/anaconda3`, `~/miniforge3`, then `conda run -n nexarm`.

`cuda.is_available()` must be True on a GPU box. The pinned torch/torchvision pair is `cu126`.

### No conda? A venv is enough — and on a GPU-less laptop, use CPU wheels

`aspire-01` has no conda, no NVIDIA GPU and 2 cores, so it uses this instead (the
`.sh` launchers find a clone-local `.venv` first, then `~/venvs/nexarm`, then conda):

    cd ~/lerobot-nexarm
    python3 -m venv .venv
    .venv/bin/python -m pip install --upgrade pip setuptools wheel
    # CPU wheels: ~200 MB instead of ~2.5 GB of CUDA libraries this box cannot use
    .venv/bin/python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
    .venv/bin/python -m pip install -e ".[training,viz]"
    .venv/bin/python -m pip install "pyserial>=3.5,<4.0" vosk sounddevice
    .venv/bin/python -c "import torch, lerobot; print(torch.__version__, torch.cuda.is_available())"

### What a CPU-only box is good for

| Works fine | Marginal / don't bother |
|---|---|
| teleop, recording episodes, the dashboard, camera snapshots | training (needs the RTX box — record here, copy the dataset over) |
| voice control (Vosk small model is built for low-end CPUs) | policy rollout/dryrun: ACT inference on 2 cores runs at a few Hz, not 15 |

Recording here may need a lower `--fps` than 15; raise it only until the
`Record loop is running slower` warning stops.

## 4. Devices

**Arms** — `/dev/ttyUSB0`, `/dev/ttyUSB1` (kernel ch341, no driver install). Both
boards are identical and the names can swap between replugs, so either name them by
a teleop test or pin them with a udev rule on the USB **port path** (CH340s usually
have no serial number to key on):

    udevadm info -q property -n /dev/ttyUSB0 | grep ID_PATH     # note it, repeat for the other

    # /etc/udev/rules.d/99-nexarm.rules
    SUBSYSTEM=="tty", KERNEL=="ttyUSB*", ENV{ID_PATH}=="pci-0000:00:14.0-usb-0:3:1.0", SYMLINK+="nexarm-follower"
    SUBSYSTEM=="tty", KERNEL=="ttyUSB*", ENV{ID_PATH}=="pci-0000:00:14.0-usb-0:4:1.0", SYMLINK+="nexarm-leader"

    sudo udevadm control --reload && sudo udevadm trigger

Then pass `--follower-port /dev/nexarm-follower --leader-port /dev/nexarm-leader`,
which survives replugs.

**Cameras** — `/dev/video0..N`; integer indexes work exactly as on Windows:

    v4l2-ctl --list-devices
    v4l2-ctl -d /dev/video2 --list-formats-ext | grep -A3 MJPG    # confirm 640x480 MJPG
    python scripts/camera_snapshot.py                             # -> outputs/camsnap/cam<N>.jpg

Classify the stills by content: wrist = gripper fingers over the mat, front = whole
arm + mat + object, a face/room = the laptop's built-in webcam (never bind it). The
script sets MJPG on Linux so both cameras fit on one USB bus; if the front camera
still fails to open, try it on a different port before changing indexes.

**Audio** — `sudo apt install libportaudio2 espeak-ng`, then:

    python web/voice.py --probe-mic        # 16000 Hz OK + level
    python web/voice.py --list-mics        # and --mic N if the default input is wrong

## 5. Run it

    ./run_dashboard.sh --follower-port /dev/ttyUSB0 --leader-port /dev/ttyUSB1 --front-cam 2 --wrist-cam 0
    # then open http://127.0.0.1:8000

    ./run_voice.sh --commands     # prints the spoken phrase list, then exits
    ./run_voice.sh                # say "next arm status"

## 6. Copy the data that is not in git

Same three items as the Windows doc, over ssh/rsync:

    rsync -av --progress <old-laptop>:"~/lerobot-nexarm/outputs/train/nexarm_act_pick3/checkpoints/last/pretrained_model" \
        ~/lerobot-nexarm/outputs/train/nexarm_act_pick3/checkpoints/last/pretrained_model
    rsync -av --progress <old-laptop>:"~/.cache/huggingface/lerobot/local/nexarm_pick3_20261127_080214" \
        ~/.cache/huggingface/lerobot/local/nexarm_pick3_20261127_080214
    # Vosk model for voice control (68 MB), or copy models/ across:
    curl -L -o /tmp/vosk.zip https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
    tar -xf /tmp/vosk.zip -C models

Keep the dataset's timestamped folder name — LeRobot resolves it by that path.

## 7. Verification

| Check | Expected |
|---|---|
| `curl http://127.0.0.1:8000/api/status` | ports, cams, `job.running: false` |
| dashboard → Snapshot cameras | wrist = fingers/mat, front = arm + mat + object |
| dashboard → Teleop on | follower tracks the leader, `shoulder_lift` mirrored |
| `python web/voice_selftest.py` | `0 failure(s)` |
| voice: "next arm status" | speaks the ports and job state (espeak-ng) |
| `python web/voice.py --probe-mic` | `16000 Hz OK`, non-zero RMS |
| `python -c "import torch; print(torch.cuda.is_available())"` | `True` |

## 8. What differs from Windows, and why it just works

- **Camera backend**: every camera config used to hardcode `backend=700` (DirectShow).
  They now call `default_capture_backend()` (`lerobot.cameras.configs`), which returns
  DSHOW on Windows and **V4L2** on Linux.
- **Voice output**: Windows used a PowerShell/SAPI child; on Linux `web/voice.py` uses
  `espeak-ng`, else `espeak`, else `spd-say -w`, else console-only. `--voice en-gb`,
  and `--rate` maps onto espeak speed. No SAPI voice names.
- **Launchers**: `run_dashboard.sh`, `run_voice.sh`, `push_snapshot.sh`,
  `hermes/sync-skill.sh` replace the `.bat` files; `.gitattributes` forces LF so they
  run after a checkout.
- **`checkpoints/last`** is a real symlink — the Windows Developer-Mode/`mklink`
  workaround is not needed.
- **Video decode**: if torchcodec complains about the distro's FFmpeg, training already
  passes `--dataset.video_backend=pyav`.
- **Frame budget** differs per machine: keep `--fps 15` and only raise it until the
  `Record loop is running slower` warning stops.
- Expect the trained policy to miss on a different desk — it is rig-specific (lighting,
  mat, taped camera, object spot). Re-record rather than retrain blindly; the skill's
  record/train/rollout section is the procedure.

## 9. Pushing from this machine

Cloning and pulling need no credentials (the fork is public); pushing does:

    # a token stored once (writes ~/.git-credentials — use a PAT with repo+workflow)
    git config --global credential.helper store
    git push                 # username = your GitHub login, password = the PAT
    # ...or, if you prefer the CLI:  gh auth login

Remotes on the clone: `origin` = `CyborgAerial/lerobot-nexarm` (your fork — ordinary
`git push` works), `upstream` = `Hiwonder/lerobot-nexarm` (for pulling upstream
updates), `mine` = the private mirror that `./push_snapshot.sh` force-updates.

After editing the skill on this machine, run `./hermes/sync-skill.sh` to copy the live
skill back into the repo, then commit and push — that keeps the two laptops' skills
from drifting.
