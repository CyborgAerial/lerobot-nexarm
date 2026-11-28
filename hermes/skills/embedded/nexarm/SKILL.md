---
name: nexarm
description: "Use when Hiwonder NexArm LeRobot train/teleop/setup."
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [nexarm, lerobot, robotic-arm, imitation-learning]
    category: embedded
    related_skills: []
---

# Hiwonder NexArm (LeRobot)

## When to Use

Training, teleoperating, recording demos, or installing the LeRobot stack for the user's NexArm **Imitation Learning Advanced** kit (leader + follower).

Official fork: https://github.com/Hiwonder-official/lerobot-nexarm  
Wiki: https://wiki.hiwonder.com/projects/NexArm/en/latest/ → Imitation Learning Version

Clone on this PC: `C:\\Users\\bon3z\\lerobot-nexarm`  
Conda env: `nexarm` (Python 3.12)

## Always

- This kit is **leader–follower imitation learning**, not the K230 vision / phone-app / ROS path. Do not route cameras through the arm controller or the K230.
- Both USB cameras and both ESP32 boards plug into **this Windows laptop** (kit hub is fine). Arms take **12 V from their adapters**; USB is data only.
- Camera names in LeRobot: desk-stand = `front` (workspace), gripper cam = `wrist`. Cover the stand lens to identify indexes — Windows reassigns them after unplug.
- This laptop's **built-in webcam is a third OpenCV index**. Never bind it as `front` or `wrist`. Identify cameras by a still of each index (face = skip), not by 0/1 order. Cover-the-stand-lens is not enough until the webcam is excluded.
- COM numbers and camera indexes from another PC do not transfer. Re-find on this laptop after every plug-in.
- Do not clone Hugging Face `lerobot` on top of the Hiwonder fork already at `C:\\Users\\bon3z\\lerobot-nexarm`.
- Evaluate any dataset (including a zip from another machine) **before** `lerobot-train`. LeRobot v3 metadata can be perfect while wrist is a face, the table is empty, and the gripper never moves.
- Give the user **one Command Prompt line at a time**, and put that pasteable line in the same message — never “then send the next line” without printing it. Do not use Hermes venv, Espressif Python, or WindowsApps `python.exe`.
- Paths here assume Windows user `bon3z`, Miniconda at `%USERPROFILE%\miniconda3` and the clone at `C:\Users\bon3z\lerobot-nexarm`; on another laptop substitute those. `hermes/SETUP-WINDOWS.md` and `hermes/SETUP-UBUNTU.md` in the repo are the per-platform bootstraps, and the launchers plus `web/server.py` resolve their own paths (pass `--follower-port/--leader-port/--front-cam/--wrist-cam` rather than editing code).
- This fork has **no `nexarm` extra** — `pip install -e ".[nexarm]"` prints `does not provide the extra 'nexarm'` and installs nothing extra. Use `pip install -e ".[training,viz]"`: `training` brings the dataset stack **and pyserial**, `viz` brings **rerun-sdk** (teleoperate/record/rollout `import rerun`; without `viz` they fail on import). Voice-only `vosk` + `sounddevice` are always explicit — `sounddevice` also needs the OS PortAudio library (`libportaudio2` on Ubuntu, present by default on Windows).

## Windows conda (this PC)

`conda` is not on Command Prompt PATH. Use:

```bat
C:\\Users\\bon3z\\miniconda3\\Scripts\\conda.exe
C:\\Users\\bon3z\\miniconda3\\Scripts\\activate.bat nexarm
```

New Miniconda blocks creates until TOS is accepted:

```bat
C:\\Users\\bon3z\\miniconda3\\Scripts\\conda.exe tos accept --override-channels --channel https://repo.anaconda.com/pkgs/main
C:\\Users\\bon3z\\miniconda3\\Scripts\\conda.exe tos accept --override-channels --channel https://repo.anaconda.com/pkgs/r
C:\\Users\\bon3z\\miniconda3\\Scripts\\conda.exe tos accept --override-channels --channel https://repo.anaconda.com/pkgs/msys2
```

Create/activate (once):

```bat
cd C:\\Users\\bon3z\\lerobot-nexarm
C:\\Users\\bon3z\\miniconda3\\Scripts\\conda.exe create -n nexarm python=3.12 -y
C:\\Users\\bon3z\\miniconda3\\Scripts\\activate.bat nexarm
pip install -e ".[training,viz]"
pip install "pyserial>=3.5,<4.0"
python -c "from lerobot.robots.nexarm_follower import NexArmFollower; print('OK')"
```

If `activate.bat` is missing from PATH in a fresh window, Anaconda Prompt works the same.

## Launchers, flags and portability

The repo's launchers resolve their own paths — prefer them, or the same flags, over editing constants:

- `run_dashboard.bat [--follower-port COMx --leader-port COMy --front-cam N --wrist-cam N]` does `cd /d "%~dp0"`, finds Miniconda at `%USERPROFILE%\miniconda3` (edit `CONDA_ROOT` inside if it lives elsewhere) and runs `envs\nexarm\python.exe web\server.py ... %*`, refusing with a clear message when the env is missing.
- `run_voice.bat` — same wrapper around `web\voice.py %*`.
- `push_snapshot.bat` — same wrapper around `push_snapshot.py %*`.

`web/server.py` spawns every job with `sys.executable` (so it can only ever run in the `nexarm` env, and there is no per-user path to edit) and takes its machine settings as `--follower-port/--leader-port/--front-cam/--wrist-cam`, defaulting to the constants at the top of the file. It prints the resolved settings and warns when the policy checkpoint is missing. Pass flags instead of editing constants; those constants are read at import, so a running dashboard keeps serving the old values until it is restarted.

Writing or porting a `.bat`: text echoed inside an `if (...)` / `for (...)` block must not contain `(` or `)` — cmd parses the whole block before evaluating the condition, so a stray paren ends the block early with `. was unexpected at this time.` even when that branch never runs. In Python, `global X` must appear before any use of `X` in the function (`SyntaxError: name 'X' is used prior to global declaration`) — put it at the top of `main()` when argparse defaults read module-level constants.

## Hardware connect

1. Follower ESP32 USB → hub or laptop.
2. Leader ESP32 USB → hub or laptop.
3. Wrist camera USB → PC.
4. Stand camera USB → PC.
5. CH340 driver if COM ports do not appear.

If cameras drop frames or COM ports shuffle, put cameras on the hub and each arm on its own laptop USB port.

## Find ports and cameras

With `(nexarm)` active in the clone dir:

```bat
python -m lerobot.scripts.lerobot_find_port
python -m lerobot.scripts.lerobot_find_cameras opencv
```

Both ESP32s enumerate as USB-SERIAL CH340 with **no follower/leader label**. If the follower does not track in teleop, swap `--follower-port` / `--leader-port`. Plug one arm at a time only when you need to name the ports without a teleop test.

Do not run `lerobot_find_port` while both arms are already plugged in — it blocks on unplug. List ports from the `nexarm` env with `serial.tools.list_ports` and print `device` + `description`. Both ESP32s are identical CH340s; name them by teleop, not by the list.

OpenCV often lists **three** indexes (wrist, laptop webcam, stand). Run `scripts/camera_snapshot.py` (warms ~30 frames each, saves `outputs/camsnap/cam<N>.jpg`; first DirectShow frame is often black from auto-exposure) and classify those stills by content: wrist = close-up gripper fingers/mat, front = full arm + mat + object, laptop webcam = the odd index. Confirm mapping by content, never by 0/1/2 order. If a vision pass can't read a still, the webcam is the index not showing the robot view. See `scripts/camera_snapshot.py`.

## Resume (this RTX laptop)

Do not train or resume `outputs/train/nexarm_act`. Do not append to an existing dataset folder; every capture is a **new** `--repo-id`. A one-episode practice (`--num-episodes 1`, new id) is reviewed before any 30-episode run.

The working checkpoint is `outputs/train/nexarm_act_pick3` (40k steps, `--batch_size=8`, trained on the 11 clean-lift episodes of `local/nexarm_pick3`): the live rollout reached, closed on the handle, lifted the tip clear and carried. Keep the pick3 rig (taped camera/mat, taped screwdriver spot, mid-range-elbow home, same lighting) or the policy loses its scene. `outputs/train/nexarm_act_pick2` replays its own data but missed on the arm once the rig no longer matched. What each run was, which episodes were culled and why, and the dryrun false-alarm: `references/training-history.md`.

Last-known (re-snapshot cameras if USB was unplugged):
- Follower `COM6`, leader `COM7` (swap only if follower does not track).
- `--wrist-cam 0` (320x240), `--front-cam 1` (640x480). Index 2 was the laptop webcam on 2026-11-28 — the two USB cams and the built-in webcam swap indexes on replug, so re-run `scripts\camera_snapshot.py` and classify the stills by content instead of trusting an earlier number.
- The one place the live mapping is written down for the dashboard/voice path is `FRONT_CAM, WRIST_CAM` at the top of `web/server.py`; every dashboard movement (teleop, rollout, dryrun, snapshot) and therefore every voice command inherits it. The example scripts' argparse defaults were also moved to front 1 / wrist 0 — the fork shipped 0/1, which swaps them on this rig. Both constants are read at import, so an already-running dashboard keeps serving the old indexes until it is restarted — kill the process listening on the port and relaunch it, rather than re-snapshotting to "fix" a still you already corrected.
- `corrupt read 0/4095` spam is OK if the follower is not jittering.

```bat
C:\Users\bon3z\miniconda3\Scripts\activate.bat nexarm
cd /d C:\Users\bon3z\lerobot-nexarm
python examples/nexarm/teleoperate.py --follower-port COM6 --leader-port COM7 --front-cam 1 --wrist-cam 0 --fps 30
```

Do not start `record.py` from this section. Record only after teleop previews pass, using the record line in the next section and a new `--repo-id`.

`nexarm` has torch 2.11.0+cu126 and torchvision 0.26.0+cu126 (RTX 4060, driver 566.07). Pin those together; torchvision 0.29.1+cu126 breaks against torch 2.11 (`torchvision::nms does not exist`).

## Teleop → record → train → rollout

Replace COM numbers and camera indexes with the find output.

```bat
python examples/nexarm/teleoperate.py --follower-port COM6 --leader-port COM7 --front-cam 1 --wrist-cam 0 --fps 30
```

Confirm follower tracks, `shoulder_lift` is mirrored, gripper maps, and Rerun shows **front (mat)** = workspace and **wrist (fingers)** = gripper+mat. `nexarm` OpenCV is headless — there are no OpenCV windows. If a preview is a person, stop — that is the laptop webcam. If those views are swapped, fix indexes **before** recording. Prompt should print `front: shape=` and `wrist: shape=`; `camera frames missing: wrist=` means USB dropped the wrist.

`examples/nexarm/record.py` must pass `--dataset.push_to_hub=false` (it does now). Without that flag, `lerobot_record` uploads after the local save and 401s on `huggingface.co/api/repos/create` with no Hub token. The traceback is **after** the capture: look under `%USERPROFILE%\.cache\huggingface\lerobot\local\<repo>_<YYYYMMDD>_<HHMMSS>` — `local/nexarm_practice1` is not a folder named exactly that. Do not `huggingface-cli login` just to finish a local record.

```bat
python examples/nexarm/record.py --follower-port COM6 --leader-port COM7 --front-cam 1 --wrist-cam 0 --fps 15 --repo-id local/nexarm_pick3 --task "Pick up the screwdriver" --num-episodes 30 --episode-time 15 --reset-time 20
```

**`--fps` sets the cameras only; `--dataset.fps` sets what the dataset is stamped with, and record.py now passes it** (`--dataset.fps={args.fps}`). Before that fix every capture was stamped 30 fps regardless: `pick3`'s `info.json` says 30, its videos are encoded 30, and its 15,750 frames are exactly 450 per 15 s episode — so if that data really was captured at 15 Hz, its playback and timestamps run at 2× wall-clock. A dataset stamped at the rate you actually sustained keeps training and rollout timing consistent (`lerobot_record`'s own default is 30).

Pass `--fps 15`, not the default 30: this laptop's Python record loop (2 cameras + serial + encode) cannot sustain 30 Hz — it logs `Record loop is running slower (N Hz) than the target FPS` and solves control at ~12 Hz, an unstable aliased loop with a ~2/3 silent frame-drop in every episode. Record at the fps the loop actually sustains (15) so control stays stable and timestamps match real capture; a pick is still smooth at 15 fps. If you see that slower-than-target warning, drop `--fps` until it stops.

Replace COM numbers and camera indexes with this plug-in. New `--repo-id` every capture — never append to a folder already trained or reviewed as hover. `record.py`'s argparse default is 50; the line above is 30. For a motion check use `--num-episodes 1` and a throwaway id (`local/nexarm_practiceN`), then review before a 30.

Thirty completed episodes beat fifty bad ones. One object, one taped spot, one home pose (gripper open, arm clear of the mat). Do not move the stand camera, mat, or lighting mid-dataset. Each kept episode is open → reach → close → lift the tip clear of the mat → hold → set back on the tape → same home, gripper open. A tip still touching the mat at the end is not a keep.

During the reset window, Left arrow or `r` discards the take (`clear_episode_buffer`). Right arrow or `n` ends early and keeps it. Esc or `q` stops and saves what was already kept. Press `r` for a miss, a bump, a gripper that started closed, a frozen/jittering joint, an empty mat, or a wrist view that is ceiling or a face. Do not keep a warm-up episode.

Do not start `record.py` until teleop previews are verified.

Before training, judge the demos, not `info.json`. A 50-episode / ~15k-frame v3 set can still be hover. Skip train unless most episodes actually reach and lift. Procedure: `references/dataset-review.md`.

A browser dashboard exists to run the arm from a UI instead of scripts: status, joint pose, teleop toggle, rollout, dryrun, snapshot, safe-hold, torque release, and a stepped absolute move to a named pose. `run_dashboard.bat`. It must run in the `nexarm` env. Backend is stdlib-only (`fastapi` is NOT in the env — keep it that way) and serializes all commands so two jobs never open COM6 together. The position-goal endpoint is genuinely safe (stepped ramp, rail-abort) — see `references/web-dashboard.md`. A voice front-end (`run_voice.bat`, `web/voice.py`) drives that same HTTP surface — see "Voice control".

Unzipped local sets need `--dataset.root` pointing at the dataset folder (`meta/info.json` inside it). This fork writes `local/<name>` as `%USERPROFILE%\.cache\huggingface\lerobot\local\<name>_<YYYYMMDD>_<HHMMSS>`. `repo_id=local/<name>` without `root` looks for the un-timestamped path and misses. Glob the prefix; do not invent the folder from the `--repo-id` string.

On this 8 GB RTX laptop start `--batch_size=8` (32 with two cameras OOMs). CUDA torch must actually be installed in `nexarm` before `--policy.device=cuda`.

```bat
pip install -e ".[training,viz]"
python -m lerobot.scripts.lerobot_train --dataset.repo_id=local/nexarm_pick --dataset.root=<dataset_folder> --policy.type=act --policy.device=cuda --output_dir=outputs/train/nexarm_act --batch_size=8 --steps=100000 --save_freq=25000
```

This fork's `lerobot-record` is teleop-only.

To train on a subset, pass `--dataset.episodes=[1,2,...]` (no spaces) with `--dataset.root`; pick2 trains on 1–29 into `outputs/train/nexarm_act_pick2`; pick3 trained its 11-episode clean-lift subset the same way. Smoke-test any new train line with `--steps=20 --save_freq=10` first (about 1 minute; proves dataset load, CUDA and the `last` junction). The smoke test's steps/s is a warmup floor — sustained throughput is far higher (measured ~4.9 steps/s at batch 8 on an 11-ep subset, vs ~2.6 on pick2's 29 eps; the more episodes, the more data-loading per step). Size `--steps` for the session goal: 100k ≈ many hours, so it will not finish a same-session record→train→test; on a small subset fewer steps (e.g. 40k ≈ ~2–2.5 h) is both the same-session choice and safer against overfitting.

Deploy with rollout; pass `--strategy base` (the script default `sentry` demands a dataset repo). `rollout.py` stops after `--duration` seconds (default 30) and sets `--return_to_initial_position=false`: the startup pose read can be a 0/4095 rail, and driving back to it at shutdown would slam the arm. Pose the follower first with teleop at the dataset's start pose, Ctrl+C (torque holds), then rollout. Read that start pose from the data, do not assume "hover above the object": compare mean `observation.state` at frame 2 with the pose at the first closed-gripper frame and look at a few front start frames. In pick2 the two poses are identical (jaws open, already lowered around the handle), so there is no reach in the data; a rollout started from a hover closes on air, then lifts, pans and releases exactly as recorded. Before any rollout run `examples/nexarm/dryrun_policy.py` (no policy actions sent) at the posed start: it prints the live pose, the first action chunk and the arm drift before the gripper closes, and saves what the cameras saw to `outputs/dryrun`. Put that live front/wrist frame beside a recorded start frame and check camera viewpoint, object square on the mat and lighting; also check the live pose sits inside the recorded start range. A 29-episode ACT fits its training episodes to ~5 ticks yet missed twice on the arm when the front camera had been moved, the screwdriver was one grid square off and the start pose was outside the recorded range. A policy that replays training data offline but misses live is a rig mismatch, not a training fault. Before rollout, an offline overfit check (does the trained policy reproduce its own frames) isolates model quality from rig mismatch — `examples/nexarm/offline_replay.py <pretrained_model_dir> <dataset_root> [episodes]`. It must feed BOTH cameras (ACT is image-gated; a state-only check produces meaningless numbers). Read its whole-chunk L1 as a trend, not an absolute: comparing a full 100-step chunk to the single recorded timestep inflates error — the executed t=0 action is the right comparison. Run it on a known-good baseline (e.g. pick2) alongside the new policy so you compare like-for-like. The first follower read after connect is junk (e.g. 828/4095/4095/4095/544/4095); never use read 0 as a pose. `--policy-path` must be the checkpoint's `pretrained_model` dir, not the job `output_dir`:

```bat
python examples/nexarm/rollout.py --follower-port COM19 --policy-path outputs/train/nexarm_act/checkpoints/last/pretrained_model
```

## Voice control (`web/voice.py`)

Speak commands to the arm. Launcher `run_voice.bat` (or `python web\voice.py`) **in the `nexarm` env, with the dashboard already running** in another window: it is a pure HTTP client of `web/server.py` and never opens COM6 itself, so the dashboard's serial lock stays the single source of truth. Cross-check the dashboard once at startup (it speaks a warning if `/api/status` is unreachable).

Pipeline: mic (sounddevice) -> Vosk small en-us, fully offline -> wake + fuzzy intent match -> spoken confirm for anything that moves -> dashboard POST -> spoken result. TTS is Windows SAPI through ONE long-lived PowerShell child (no pip); `say()` blocks until that child prints its `SPOKEN` marker, and the mic is stopped while it talks, so the assistant does not hear itself (verified: no echo, stream live again after every line).

Installed into `nexarm` (keep these out of the torch pin): `vosk 0.3.45`, `sounddevice 0.5.6`, plus the 40 MB model at `models/vosk-model-small-en-us-0.15` (from alphacephei `vosk-model-small-en-us-0.15.zip`). `models/`, `web/caps/`, `web/jobs/`, `web/voice.log` are gitignored.

The phrase table, the measured mishears (`pose` -> `impose`, `teleop` -> `telling op`, `release the torque` -> `release that york`) and the wav-corpus rebuild recipe are in `references/voice-control.md` — read it before touching the phrase table, the matcher or the intent thresholds.

Anything marked **[asks first]** speaks its intent and waits for a spoken yes (`no` always beats `yes`); no answer, no arm motion. While a job runs the mic stays open and `stop` cancels it. `python web\voice.py --commands` prints the full phrase list.

- The wake word is **not** a Vosk word: "nexarm" is out of vocabulary, so the small model always returns `next arm` (`pose` -> `impose`, `teleop` -> `telling op`, `torque` -> `york`). The parser keys on those real transcripts — do not "fix" it with a `--grammar` of the literal word, and do not rewrite the phrase list from how you think it will be heard. `--scan <wavdir>` transcribes a folder and shows intent + score for exactly this reason.
- The wake word's transcription is **speaker- and engine-dependent**, so the alias set is not portable. Vosk hears SAPI-David's "nexarm" as `next arm`; fed espeak-ng's (the Ubuntu TTS) it comes back as `some ...` / `that's on ...` — every command then fails the wake gate and is ignored (fail-safe, nothing moves). Recalibrate on each new machine from the real voice: `python web/voice.py --verbose --level`, say the wake word, read the `[hear]` partials, then add those tokens to `WAKE_HEADS`. Measured on aspire-01: with the wake gate bypassed, espeak audio still resolved status/snapshot/dry run/pick up the screwdriver/release correctly, so it is the wake gate that needs the machine's own tokens, not the intent table.
- Free-form + fuzzy scoring is the default; `--grammar` scores in-grammar phrases 1.00 but turns the mishears into `[unk]` (teleop phrasings then fail), so leave it off.
- `--no-wake` is genuinely dangerous (measured: 10 of 18 ordinary sentences map to a command) — only for a quiet room with `--mute`.
- Test without touching the arm: `--text "next arm status"`, `web\voice_selftest.py` (parser regression over 19 real Vosk transcripts + 14 distractors + the yes/no reader), `--wav file.wav` (motion commands refused unless `--allow-motion`), `--probe-mic`, `--level`.
- Rebuild the audio corpus instead of trusting remembered transcripts: copy the phrase list out of this skill (`templates/voice_phrases.txt`), then `python scripts\synth_test_wavs.py voice_phrases.txt outputs\voicewavs` speaks each line through Windows SAPI into exactly 16 kHz mono wavs, and `python web\voice.py --scan outputs\voicewavs` prints the transcript each one really produced plus the intent it matched. Add every new mishear to that phrase file — never edit the phrase table from guesswork about how a word sounds.
- Mic: MME `Microphone Array (Realtek)` = sounddevice index 1 and it accepts 16 kHz directly (the Listener falls back to 48k/44.1k + numpy resample). `wake_word.capture: client` / the Jarvis profile are a different stack — this does not use Hermes' wake ear.
- The rollout start-pose guard reads the live pose and refuses unless every joint is within 400 ticks of `pickup_home`; that is a pose check only — **it does not look at the cameras**. Run `next arm snapshot` and eyeball it before any voice rollout.
- The SAPI speech child in `web/voice.py` is a Python `.format()` template: braces in the PowerShell body stay doubled and the voice line placeholder is `{voice_line}`. Renaming or adding a placeholder without updating the `.format(...)` call raises `KeyError` while `Speaker()` is constructed — that traceback is a template/argument mismatch, not a missing voice and not a dead mic.

## GitHub mirrors

- `CyborgAerial/lerobot-nexarm` — **public fork** (fork of `Hiwonder/lerobot-nexarm`): full upstream history, LFS shared with the parent, takes ordinary `git push`. Local remotes: `origin` = that fork, `upstream` = `Hiwonder/lerobot-nexarm`, `mine` = the private mirror. `Hiwonder-official/lerobot-nexarm` now **redirects** (the GitHub API answers `Moved Permanently` with `api.github.com/repositories/1293296608/...`), so use the `Hiwonder/` spelling for anything that cannot follow redirects.
- `CyborgAerial/lerobot-nexarm-snapshot` — **private mirror** of the working state. It cannot take the real history (upstream's `tests/artifacts/**` Git LFS objects were never downloaded here and GitHub rejects a push referencing them), so `push_snapshot.bat` / `python push_snapshot.py` builds a fixture-free snapshot commit and force-updates it; `--dry-run` previews. Run it after committing — it uploads the *working tree*, not HEAD.
- GitHub credentials live in Windows Credential Manager via git's `wincred` helper (github.com scoped), so pushes never prompt.
- Nothing large is tracked: `outputs/` (7.6 G of training runs), `models/`, `web/caps`, `web/jobs` are gitignored.
- The repo also carries the agent's own tooling in `hermes/`: `hermes/skills/embedded/nexarm/` is this skill copied whole (a directory, so `references/`, `scripts/` and `templates/` travel too), `hermes/SETUP-NEW-LAPTOP.md` is the bootstrap for a fresh machine, `hermes/requirements-nexarm.txt` the measured pins, `hermes\sync-skill.bat` copies the live skill back over the repo copy.
- Install the skill on a machine by copying the tree — `robocopy "<clone>\hermes\skills" "%LOCALAPPDATA%\hermes\skills" /E`. `hermes skills install <url to SKILL.md>` fetches only that one file and leaves the linked scripts and references behind.
- After editing the skill on either machine, run `hermes\sync-skill.bat`, review `git diff -- hermes`, commit: the two copies drift otherwise.
- Clone a fresh machine with `set GIT_LFS_SKIP_SMUDGE=1` before `git clone` — upstream's ~899 LFS test fixtures are large and no NexArm work touches them.
- Three things git cannot carry, copy them by hand: the policy checkpoint (`outputs\train\nexarm_act_pick3\checkpoints\last\pretrained_model`, ~198 MB), the pick3 dataset (`%USERPROFILE%\.cache\huggingface\lerobot\local\nexarm_pick3_*`, ~496 MB) and the Vosk model (~68 MB, re-downloadable).

## Linux / Ubuntu (the second laptop)

Every Windows-only piece picks its Linux answer at runtime — no code edits on the Ubuntu box:

| Windows | Linux |
|---|---|
| `backend=Cv2Backends.DSHOW` on each camera config | `default_capture_backend()` (`lerobot.cameras.configs`) → DSHOW on Windows, **V4L2** on Linux; used by teleoperate/record/rollout/dryrun/`cam_snapshot`/`camera_snapshot` |
| TTS via PowerShell + SAPI child | `web/voice.py` tries `espeak-ng`, then `espeak`, then `spd-say -w`, then console-only. `sudo apt install espeak-ng`; `--voice en-gb`, `--rate` maps onto espeak speed |
| `run_*.bat` + `%~dp0` + `%USERPROFILE%\miniconda3` | `run_dashboard.sh`, `run_voice.sh`, `push_snapshot.sh`, `hermes/sync-skill.sh`; env found as a clone-local `.venv`, else `~/venvs/nexarm`, else a conda env (`CONDA_ROOT`, default `~/miniconda3`) |
| `COM6` / `COM7` | `/dev/ttyUSB0` / `/dev/ttyUSB1` — ch341 is in-tree, no driver needed |
| `mklink /J` for `checkpoints/last` | plain symlinks work; the Developer-Mode workaround is Windows-only |
| `subprocess.CREATE_NO_WINDOW` | already guarded by `os.name == "nt"` |

Linux traps, roughly in the order they bite:
- `sudo usermod -aG dialout $USER` **and re-login**, or every port open raises PermissionError (`groups` to confirm).
- The two CH340s are still interchangeable and the `/dev/ttyUSB*` names can swap between replugs. Name them by a teleop test, or pin them with a udev rule on the USB port path (`hermes/SETUP-UBUNTU.md` has the rule).
- Cameras are `/dev/video0..N`; integer indexes behave as on Windows. `scripts/camera_snapshot.py` sets MJPG on Linux so two cameras fit on one USB bus. Identify every index by content — the laptop's built-in cam is the one to drop.
- Audio: `sudo apt install libportaudio2 espeak-ng`; check `python web/voice.py --probe-mic`, then `--list-mics` and `--mic N` if the default input is wrong.
- `espeak-ng -w` writes 22.05 kHz wavs; `voice.transcript_of_wav` resamples, so the phrase-corpus regression still runs on Linux.
- Frame budget differs per machine: pass `--fps 15` and raise it only until the `Record loop is running slower` warning stops.

## Pitfalls

- Do not treat phone-app action groups as policy training — that is replay, not ACT.
- Follower still during teleop: wrong COM port, firmware missing LeRobot bridge CMD 68, or needs a power cycle.
- `ModuleNotFoundError: serial` means the env was built with the nonexistent `[nexarm]` extra (or a bare `-e .`) instead of `[training,viz]`, so pyserial never arrived — `pip install "pyserial>=3.5,<4.0"`, do not reinstall the whole env. Same class of failure for `import rerun`: that is the missing `viz` extra.
- `C:\\Espressif\\tools\\python\\python.exe: ... No module named 'lerobot'` means Command Prompt used Espressif Python instead of the conda env. Re-run `C:\\Users\\bon3z\\miniconda3\\Scripts\\activate.bat nexarm` so the prompt shows `(nexarm)`, then `where python` must list `C:\\Users\\bon3z\\miniconda3\\envs\\nexarm\\python.exe` first. Do not use Espressif, Hermes, or WindowsApps Python.
- Index numbers do not survive a replug: after one, index 2 showed the laptop webcam and index 1 the stand camera (a voice-triggered snapshot caught it — the still was the operator's face, and a rollout would have gone into the policy blind on the `front` view). Classify every index by its still with `scripts/camera_snapshot.py`, then fix `FRONT_CAM, WRIST_CAM` in `web/server.py`; do not assume yesterday's mapping or the fork's 0/1 defaults, and restart the dashboard so the new constants take effect. The rollout start-pose guard only proves the arm is at the recorded start — it never looks at the cameras, so snapshot and eyeball the front view before a rollout.
- Swapped `front`/`wrist` trains a policy that cannot see the table. Judge Rerun `front (mat)` / `wrist (fingers)`. A leftover `rerun.exe` with no teleop python is a crash spawn — ignore it.
- Do not use LeRobot `log_rerun_data` (dotted `observation.wrist` stays on 3D/welcome). Do not call `rr.set_time_sequence` (rerun-sdk 0.33 only has `rr.set_time(..., sequence=)`). Do not `cv2.imshow`: `nexarm` is `opencv-python-headless` and `cvShowImage` aborts after logging front, so wrist never reaches Rerun. Log both cameras to Rerun only. Do not add `--no-display`. First frames can be black ~1 s. Face = laptop webcam (index 1); ceiling = wrist pointed up.
- On this Windows laptop, OpenCV `backend=ANY` (default) tries FFmpeg DirectShow listing and fails (`Failed to open OpenCVCamera(0)`). Pin `backend=Cv2Backends.DSHOW` (700). Two kit cams cannot both open at 640x480 (USB bandwidth — second index fails). `NexArmFollower.connect` must open **wrist then front** (320x240 then 640x480); iterating `cameras.values()` in dict order is not enough if someone listed front first. Wrist is mounted inverted — `rotation=180` on `wrist` in teleoperate/record/rollout. Never use the laptop webcam index as a robot camera. One cam failing must not abort the whole `get_observation` loop or the other cam looks “fine” while wrist is dead.
- Binding the laptop webcam as `wrist` trains ACT on the operator's face. Three OpenCV indexes on this PC is normal; the face still is the one to drop.
- Follower gripper polarity: **1195 = fully open**, ~2200–2400 = closed on the screwdriver handle, ~2777 state / 2833 action = fully closed empty. Higher tick is MORE CLOSED. An earlier version of this skill had it inverted and failed five good open-start takes; when the user says the jaws were open and the wrist still shows them spread, believe that over a remembered tick rule. Prove polarity from the data before judging: a contact sheet of wrist frames labelled with ticks, plus the load gap (action − state stays tens to hundreds of ticks while squeezing an object, ~0 at the free open stop). A keeper starts ≤ ~1400 with empty jaws, closes to ~2300, moves the arm while closed (lift), releases back to ~1195. Score with `scripts/review_episodes.py`.
- Reach is not elbow-only. Takes that start above the object reach with shoulder_lift/pan; an elbow Δ threshold calls those hover. Judge arm motion while the gripper is closed, then confirm lift on the front camera.
- Do not run LeRobot `calibrate()` or rewrite `HORN_OFFSET` for the gripper. Gripper is not a horn: `follower = clamp(2833 + (leader − 2048) × 4, 1195, 2833)`. Leader raw below ~1638 writes 1195, which is the **open** stop. Start the episode with empty, open jaws. Do not record while the screwdriver is still in the gripper — Ctrl+C leaves torque on, so jaws hold; teleop-open until it drops onto the tape, or unplug **12 V** (not USB) to go limp and pull it out.
- Drop a frozen episode and any episode whose `observation.state` pan or wrist_roll sits near 512/544 while the matching action is ~2000. Those reads are stuck encoders; the policy treats them as real joint state.
- Wrist stills must be judged by eye, not by a color or contrast score. A pale grid plus a green blob is both the ceiling (camera pointed up, episode frozen) and the cutting mat (camera pointed down). Confirm fingers-and-mat, not ceiling, on the first and a late episode before training.
- `lerobot-record --policy.path=...` does not run inference here — use `examples/nexarm/rollout.py`. A path of `outputs/train/<job>` without `checkpoints/<step>/pretrained_model` will not load weights.
- Rollout that twitches, never reaches the object, and never closes the gripper is the dataset, not a short train. Do not resume that job. Re-record with the same start pose, object on the mat every episode, and open → reach → close → lift clear of the mat → home.
- A Hub dataset with `robot_type: nexarm_follower` and the same six joint names is not this desk. Public sets (bowl stack, block-in-cup, candy) use other cameras, other objects, and usually a 640×480 wrist; this kit records wrist at 320×240, and local horn offsets mean their ticks are not these ticks. `Hiwonder-robot/cube_to_plate` is SO-ARM101 (`handeye`, not `wrist`) — do not train the NexArm on it. Use Hub sets as a format check only. Search with `hf datasets ls --search nexarm`.
- The leader is not supposed to look identical to the follower. Teleop sends `map_leader_to_follower`, not raw leader ticks: shoulder_lift is `4096 - pos`, gripper is scaled and clamped to [1195, 2833], then `HORN_OFFSET` is applied and the result is clamped to [0, 4095]. Judge a match by mapped goal minus follower pose, not by raw leader ticks. A follower that stops turning while the leader still moves is a joint pinned on that rail — read both buses before changing offsets. Do not remeasure one joint's offset from a pose where another joint is on the stop, but first tell an end-of-travel stall from a clamp: when the leader goes past a joint's LOWER reach and the follower freezes at just above the 544 corrupt-read floor (e.g. elbow ~614) while the mapped goal is hundreds of ticks higher, that is the follower flat against its OWN mechanical travel floor, not a 4095 clamp and not a bad offset. No single HORN_OFFSET value tracks through that band (this kit's elbow measured −858 then −1093 at two poses = ~235-tick lash, so it is not a constant anyway). Diagnose with `scripts/read_bus_probe.py` at the failing pose. Keep the recording home pose and trajectory in the elbow mid-range (leader elbow ~1600–2100) so the low-angle dead zone is never in the data — a policy trained only on mid-range elbow is only ever asked to replay mid-range elbow.
- Do not start `teleoperate.py` while mapped pan goal and follower pan differ by more than a couple hundred ticks. The first loop still drives toward the leader; `MAX_STEP_TICKS` (80) at 30 Hz is a continuous catch-up turn of up to ~1–2 s, not a freeze. Warn before the teleop line. Hand-match with **12 V unplugged**, or accept that the first seconds turn the follower toward the leader. Stay out of the sweep until it is tracking, not catching up. A step cap slows a wrong goal; it does not make a wrong offset safe.
- 12 V on with teleop **not** running is a slow gravity fold, not a slam — no LeRobot hold. Let it rest; do not start teleop while it is still folding. Unplug **12 V** (not USB) to go limp on purpose.
- Ctrl+C must not `read_positions()` then write that as a goal: COM6 rails (0/4095/544) slam the base into the operator. `disconnect()` holds `_last_goal` (or sanitized `_prev_positions`), leaves torque on, and does not `exit_lerobot_mode`. Default `disable_torque_on_disconnect=False`. Stay clear on stop. Do not restart teleop until the arm is still and the prompt is back.
- This kit's `HORN_OFFSET` after the official ID2/ID6 map, measured at a visually matched upright pose (follower COM6 minus official_map(leader COM7)): holds **elbow_flex, wrist_flex AND wrist_roll** — all three. Current (measured at the pick3 home pose): `{2:-858 elbow, 3:+100 wrist_flex, 4:+1070 wrist_roll}`; pose-to-pose drift is large (elbow read −858 then −1093 at two "matched" poses = ~235-tick lash, not a clean constant), so re-measure at the pose you will record from. A tilt mismatch that looks like a fixed offset usually means wrist_flex is missing from HORN_OFFSET — include all three (`--apply elbow_flex,wrist_flex,wrist_roll`). Do **not** keep ID1 pan `-2048` at this pose — pan residual is ~5–73 ticks and `-2048` maps the goal to 0 (base slam). Do not apply +1024 on ID3 (clips at 4095); wrist_roll +1070 on a high leader goal can still clamp past 4095 → follower pins partway and stops, which an offset won't fix. Parse CMD 96 as the last six int16s (`retries=10`). Copy lives in OneDrive `Builds/Nexarm Robot Arm/lerobot-nexarm`; patch BOTH files to keep in sync (same dict). Re-read both buses before rewriting offsets; COM6 raw can sit on 0/4095/544 until CMD 68. Remeasure with `python examples/nexarm/measure_horn_offsets.py --follower-port COM6 --leader-port COM7 --apply elbow_flex,wrist_flex,wrist_roll` (print-only). Close teleop first. Do not `--write` pan. Gripper is not a horn.
- Follower shoulder_pan sometimes ignores a position write even with torque enabled and LeRobot mode entered. A 200-tick nudge moved the readback; later writes of −204 and −80 ticks left it at 700, and a 12 V power cycle did not change that read. If a base write does not move the readback, stop commanding it — do not retry a larger move. An open teleop window holds both CH340s (`PermissionError` / access denied). `FileNotFoundError` on a COM port means that board dropped — list ports again; one CH340 means one arm is unplugged, and the arms cannot match until both are back. Last-known follower `COM6` / leader `COM7` only holds while both stay plugged.
- Follower torque-off does not stick after the serial port closes. A one-shot `set_torque(False)` then `disconnect()` re-locks the arm. Hold the follower port open and repeat CMD 98 until the pose is done. Do not start teleop while that hold owns the port. A follower pan near 0 with the leader at mid-range is the base on the software stop — do not remeasure other offsets from that pose, and do not turn the follower around to the leader's raw tick. Counterclockwise against that stop is end of travel; move the base the other way. Do not accept "they look the same" — read both buses.
- Train local: `--policy.push_to_hub=false --dataset.video_backend=pyav` (torchcodec wants FFmpeg 4; this PC has FFmpeg 8). Windows without Developer Mode cannot `symlink_to` `checkpoints/last` (WinError 1314) after save_freq. `update_last_checkpoint` uses `mklink /J` and must `unlink`/`rmdir` the junction — never `shutil.rmtree` (junctions look like dirs). After a crash, retarget `last` with `rmdir checkpoints\last` then `mklink /J ...\last ...\050000`. Resume: `--resume=true --config_path=outputs/train/nexarm_act/checkpoints/last/pretrained_model/train_config.json`.
