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
- Paths here assume Windows user `bon3z`, Miniconda at `%USERPROFILE%\miniconda3` and the clone at `C:\Users\bon3z\lerobot-nexarm`; on another laptop substitute those. `hermes/SETUP-NEW-LAPTOP.md` in the repo is the bootstrap, and the `.bat` launchers plus `web/server.py` resolve their own paths (pass `--follower-port/--leader-port/--front-cam/--wrist-cam` rather than editing code).
- `pip install -e ".[nexarm]"` does **not** pull `pyserial`. After that extra, always `pip install "pyserial>=3.5,<4.0"` before importing the robot.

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
pip install -e ".[nexarm]"
pip install "pyserial>=3.5,<4.0"
python -c "from lerobot.robots.nexarm_follower import NexArmFollower; print('OK')"
```

If `activate.bat` is missing from PATH in a fresh window, Anaconda Prompt works the same.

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

Do not train or resume `outputs/train/nexarm_act`. Do not append to an existing dataset folder; every capture is a **new** `--repo-id`. A one-episode practice (`--num-episodes 1`, new id) is reviewed before any 30-episode run. `nexarm_pick2` was first failed as hover on an inverted gripper rule; re-scored, eps 1–29 are consistent grasp → lift → carry → place (ep 0 is a closed-start warm-up, drop it). Practice1–5 were failed for "closed start" on the same wrong rule; their real faults were slow approach, low lift, or ending while still holding.

Status: `outputs/train/nexarm_act_pick2` (pick2 eps 1–29, 100k steps) replays its training data but missed twice on the arm because the rig no longer matched the recordings. `local/nexarm_pick3` (35 eps, `--fps 15`, screwdriver taped spot, one mid-range-elbow home pose) was captured and trained: only **11 of 35** episodes actually lifted the tip clear of the mat (eps 9,10,11,13,14,15,17,19,22,28,33 — the rest performed grasp-and-pivot-in-place with the tip dragged on the mat, the gripes being their low elbow+wfac motion while closed). Trained that 11-episode subset, 40k steps (`--batch_size=8`, ~2 h, ~4.9 steps/s) into `outputs/train/nexarm_act_pick3`; offline replay against its own frames: all-6 mean L1 ~226 ticks / gripper ~528 (looser than pick2's ~122/~388 — expected at 40k on 11 eps; offline whole-chunk L1 overstates the executed t=0 error). **Live rollout verdict: SOLVED.** Dryrun at the posed start showed pose inside the recorded envelope (L1 ~6–20), live front/wrist viewpoints + screwdriver placement matched the recording frames, and the policy's pre-close arm motion was its registered REACH (elbow 964→1568, wflex 2558→2971) — the dryrun's "does not accept this start pose" line is calibrated for pick2's jaws-already-on-handle demos and is a FALSE ALARM for a clear-start pickle where pre-close drift IS the reach. The real rollout (30 s, `--strategy base`) held start, reached onto the handle, closed ~2300, lifted the tip clear and carried — both the reach and lift pick2 lacked. `outputs/train/nexarm_act_pick3` (40k) is the working checkpoint; keep the pick3 rig (taped camera/mat, taped screwdriver spot, mid-range-elbow home, same lighting) to preserve it.

Last-known (re-snapshot cameras if USB was unplugged):
- Follower `COM6`, leader `COM7` (swap only if follower does not track).
- `--wrist-cam 0` (320x240), `--front-cam 1` (640x480). Index 2 was the laptop webcam on 2026-11-28 — the two USB cams and the built-in webcam swap indexes on replug, so re-run `scripts\camera_snapshot.py` and classify the stills by content instead of trusting an earlier number.
- The one place the live mapping is written down for the dashboard/voice path is `FRONT_CAM, WRIST_CAM` at the top of `web/server.py`; every dashboard movement (teleop, rollout, dryrun, snapshot) and therefore every voice command inherits it. The example scripts' argparse defaults were also moved to front 1 / wrist 0 — the fork shipped 0/1, which swaps them on this rig. Both constants are read at import, so an already-running dashboard keeps serving the old indexes until it is restarted — kill the process listening on the port and relaunch it, rather than re-snapshotting to "fix" a still you already corrected.
- `corrupt read 0/4095` spam is OK if the follower is not jittering.

```bat
C:\Users\bon3z\miniconda3\Scripts\activate.bat nexarm
cd /d C:\Users\bon3z\lerobot-nexarm
python examples/nexarm/teleoperate.py --follower-port COM6 --leader-port COM7 --front-cam 2 --wrist-cam 0 --fps 30
```

Do not start `record.py` from this section. Record only after teleop previews pass, using the record line in the next section and a new `--repo-id`.

`nexarm` has torch 2.11.0+cu126 and torchvision 0.26.0+cu126 (RTX 4060, driver 566.07). Pin those together; torchvision 0.29.1+cu126 breaks against torch 2.11 (`torchvision::nms does not exist`).

## Teleop → record → train → rollout

Replace COM numbers and camera indexes with the find output.

```bat
python examples/nexarm/teleoperate.py --follower-port COM6 --leader-port COM7 --front-cam 2 --wrist-cam 0 --fps 30
```

Confirm follower tracks, `shoulder_lift` is mirrored, gripper maps, and Rerun shows **front (mat)** = workspace and **wrist (fingers)** = gripper+mat. `nexarm` OpenCV is headless — there are no OpenCV windows. If a preview is a person, stop — that is the laptop webcam. If those views are swapped, fix indexes **before** recording. Prompt should print `front: shape=` and `wrist: shape=`; `camera frames missing: wrist=` means USB dropped the wrist.

`examples/nexarm/record.py` must pass `--dataset.push_to_hub=false` (it does now). Without that flag, `lerobot_record` uploads after the local save and 401s on `huggingface.co/api/repos/create` with no Hub token. The traceback is **after** the capture: look under `%USERPROFILE%\.cache\huggingface\lerobot\local\<repo>_<YYYYMMDD>_<HHMMSS>` — `local/nexarm_practice1` is not a folder named exactly that. Do not `huggingface-cli login` just to finish a local record.

```bat
python examples/nexarm/record.py --follower-port COM6 --leader-port COM7 --front-cam 2 --wrist-cam 0 --fps 15 --repo-id local/nexarm_pick3 --task "Pick up the screwdriver" --num-episodes 30 --episode-time 15 --reset-time 20
```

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
pip install -e ".[nexarm,training]"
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

| Say | Does |
|---|---|
| `next arm status` | ports, cameras, current job (GET /api/status) |
| `next arm pose` | read follower ticks (POST /api/pose) |
| `next arm snapshot` | front+wrist still into `web/caps/` |
| `next arm dry run` | policy preview, no arm motion |
| `next arm hold` | keep pose, no goal written |
| `next arm teleop on` / `off` | start/stop the teleoperate subprocess |
| `next arm go home` | stepped move to the recorded pick3 start **[asks first]** |
| `next arm pick up the screwdriver` | the pick3 ACT rollout **[asks first]** |
| `next arm release` | torque off (goes limp) **[asks first]** |
| `next arm stop` | cancel + teleop off — also fires on a bare `stop` / `emergency stop` |

Anything marked **[asks first]** speaks its intent and waits for a spoken yes (`no` always beats `yes`); no answer, no arm motion. While a job runs the mic stays open and `stop` cancels it. `python web\voice.py --commands` prints the full phrase list.

- The wake word is **not** a Vosk word: "nexarm" is out of vocabulary, so the small model always returns `next arm` (`pose` -> `impose`, `teleop` -> `telling op`, `torque` -> `york`). The parser keys on those real transcripts — do not "fix" it with a `--grammar` of the literal word, and do not rewrite the phrase list from how you think it will be heard. `--scan <wavdir>` transcribes a folder and shows intent + score for exactly this reason.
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

## Pitfalls

- Do not treat phone-app action groups as policy training — that is replay, not ACT.
- Follower still during teleop: wrong COM port, firmware missing LeRobot bridge CMD 68, or needs a power cycle.
- `ModuleNotFoundError: serial` after a successful `[nexarm]` install means pyserial was never in that extra — install it; do not reinstall the whole env.
- `C:\\Espressif\\tools\\python\\python.exe: ... No module named 'lerobot'` means Command Prompt used Espressif Python instead of the conda env. Re-run `C:\\Users\\bon3z\\miniconda3\\Scripts\\activate.bat nexarm` so the prompt shows `(nexarm)`, then `where python` must list `C:\\Users\\bon3z\\miniconda3\\envs\\nexarm\\python.exe` first. Do not use Espressif, Hermes, or WindowsApps Python.
- Index numbers do not survive a replug: after one, index 2 showed the laptop webcam and index 1 the stand camera (a voice-triggered snapshot caught it — the still was the operator's face, and a rollout would have gone into the policy blind on the `front` view). Classify every index by its still with `scripts/camera_snapshot.py`, then fix `FRONT_CAM, WRIST_CAM` in `web/server.py`; do not assume yesterday's mapping or the fork's 0/1 defaults.
- Swapped `front`/`wrist` trains a policy that cannot see the table. Judge Rerun `front (mat)` / `wrist (fingers)`. A leftover `rerun.exe` with no teleop python is a crash spawn — ignore it.
- Do not use LeRobot `log_rerun_data` (dotted `observation.wrist` stays on 3D/welcome). Do not call `rr.set_time_sequence` (rerun-sdk 0.33 only has `rr.set_time(..., sequence=)`). Do not `cv2.imshow`: `nexarm` is `opencv-python-headless` and `cvShowImage` aborts after logging front, so wrist never reaches Rerun. Log both cameras to Rerun only. Do not add `--no-display`. First frames can be black ~1 s. Face = laptop webcam (index 1); ceiling = wrist pointed up.
- Voice rollout can be refused on a rig the browser UI would happily run: the pose guard only proves the arm is at the recorded start. The front camera is the usual culprit — on 2026-11-28 (pick3 checkpoint, arm exactly at `pickup_home`, wrist cam correct at mat+fingers) index 2 was showing the room (window, chair), which fails a rollout that looks fine in the pose read. Snapshot before believing a voice rollout is ready.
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
