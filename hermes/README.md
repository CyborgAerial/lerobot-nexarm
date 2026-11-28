# Hermes NexArm support

Everything the agent needs to work on this rig, kept in the repo so a fresh Hermes
on another laptop can be brought up from a clone.

| Path | What it is |
|---|---|
| `skills/embedded/nexarm/` | the Hermes **skill** — the authoritative procedure set (env setup, teleop / record / train / rollout, web dashboard, voice control, and the pitfalls that cost real debugging time). The agent loads it by name once installed. |
| `SETUP-WINDOWS.md` | bootstrap on Windows: env, dependencies, cameras, COM ports, data to copy, verification checklist. |
| `SETUP-UBUNTU.md` | the same for Ubuntu: apt packages, `dialout`, `/dev/ttyUSB*` + udev names, V4L2/MJPG cameras, espeak-ng voice, `.sh` launchers. |
| `requirements-nexarm.txt` | pinned extras installed on top of the clone's `.[nexarm]` extra. |

## Install the skill on the new machine

The skill is a directory, not a single file — copy the tree so `references/`,
`scripts/` and `templates/` come with it:

    robocopy "<clone>\hermes\skills" "%LOCALAPPDATA%\hermes\skills" /E

Confirm with `hermes skills list | findstr nexarm`. (`hermes skills install <url to
SKILL.md>` also exists, but it fetches only the SKILL.md, leaving the linked scripts
and references behind — prefer the copy.)

## Keeping the repo copy current

The tree here is a snapshot of the skill as it stands. After editing the skill on
either laptop, run `hermes\sync-skill.bat` to copy the *live* skill back over this
one, then commit: `git diff -- hermes` to review, `git add hermes && git commit`.

## Not in git — copy these by hand

| Item | Size | Why |
|---|---|---|
| `outputs\train\nexarm_act_pick3\checkpoints\last\pretrained_model` | 198 MB | the working ACT policy: rollout, dryrun, and the voice "pick up the screwdriver" |
| `%USERPROFILE%\.cache\huggingface\lerobot\local\nexarm_pick3_20261127_080214` | 496 MB | the pick3 dataset: retraining, offline replay, start-pose checks |
| `models\vosk-model-small-en-us-0.15` | 68 MB | Vosk STT for voice control (re-downloadable — see the setup doc) |

The rest of `outputs/` (7.6 GB of earlier runs, including `nexarm_act` and
`nexarm_act_pick2`) is gitignored; copy it only if you want those experiments.

## What does not travel

- **Hermes memory is per-machine and does not sync.** The rig's operating facts
  (ports, camera indexes, pins, failure modes) live in the skill instead, which is
  why it is in this repo.
- Hardcoded paths from the original laptop. The skill documents them; the launchers
  and `web/server.py` derive their own paths at runtime.
