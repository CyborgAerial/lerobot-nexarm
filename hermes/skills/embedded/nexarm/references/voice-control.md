# Voice control: phrases, mishears and the test corpus

Depth for `web/voice.py`. The always-on rules and the pipeline live in SKILL.md's
"Voice control" section; this file is the phrase table and the measured acoustics.

## Spoken command table

| Say | Does |
|---|---|
| `next arm status` | ports, cameras, current job (`GET /api/status`) |
| `next arm pose` | read follower ticks (`POST /api/pose`) |
| `next arm snapshot` | front+wrist still into `web/caps/` |
| `next arm dry run` | policy preview, no arm motion |
| `next arm hold` | keep pose, no goal written |
| `next arm teleop on` / `off` | start/stop the teleoperate subprocess |
| `next arm go home` | stepped move to the recorded pick3 start — asks for a spoken yes first |
| `next arm pick up the screwdriver` | the pick3 ACT rollout — asks first |
| `next arm release` | torque off, goes limp — asks first |
| `next arm stop` | cancel + teleop off; also fires on a bare `stop` / `emergency stop` |

`python web\voice.py --commands` prints this list straight out of `COMMANDS`, so read it
there before quoting a phrase to the user.

## Measured mishears (Vosk small en-us, this mic)

| Spoken | Transcript | Note |
|---|---|---|
| nexarm | `next arm` | always; sometimes `next are` |
| pose | `impose` | the matcher's substring credit covers it |
| teleop on | `telling up on` | |
| teleop off | `telling op off` | |
| release the torque | `release that york` | |
| go to the pickup home pose | `go to the pick up home posts` | |

Every row is a real transcript produced by the corpus below, never a guess about how a
word sounds. Add new rows by adding the phrase to `templates/voice_phrases.txt` and
rebuilding — do not hand-edit the phrase table in `web/voice.py` from imagination.

## Rebuilding the corpus

```
python scripts\synth_test_wavs.py templates\voice_phrases.txt <outdir>
python web\voice.py --scan <outdir>        # transcript + matched intent + score per wav
python web\voice_selftest.py               # text-level parser regression, exits non-zero on failure
```

The synth script speaks each line through Windows SAPI into exactly 16 kHz mono wavs and
already handles two PowerShell traps: trailing argv tokens are not bound to `$args`
(pass a phrase file, not arguments), and `.format()` braces in the PowerShell body must
stay doubled.

## Test modes that must not move the arm

- `--text "next arm status"` — parse one utterance, no audio, no HTTP.
- `--scan <dir>` — transcribe and parse a wav folder.
- `--wav file.wav` — recognise one file and dispatch it, but motion commands are refused
  unless `--allow-motion` is also passed.
- `--probe-mic`, `--level`, `--list-mics`, `--commands` — plumbing and discovery.
