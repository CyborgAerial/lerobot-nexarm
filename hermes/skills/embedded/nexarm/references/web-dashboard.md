# NexArm web dashboard

A dependency-free browser UI that drives the arm by spawning the repo scripts as subprocesses. Files live in the repo: `web/index.html` (front-end), `web/server.py` (stdlib HTTP backend), `web/cam_snapshot.py`, `examples/nexarm/torque_off.py`, `examples/nexarm/go_to_pose.py`, `run_dashboard.bat` (launcher).

## Why stdlib, not FastAPI

The `nexarm` conda env has no `fastapi`/`uvicorn`. Rather than install new packages into the trained ML env, the backend is `http.server` + `json` only — it imports fine with `python -c "import sys; sys.path.insert(0,'.'); import web.server"`. Keep it dependency-free.

## Run

```bat
C:\Users\bon3z\lerobot-nexarm\run_dashboard.bat
```

then open http://127.0.0.1:8000. It must run in the `nexarm` env (it imports the Hiwonder fork). Standalone test: `python web/server.py --host 127.0.0.1 --port 8123`.

## Serial lock (the load-bearing rule)

Only ONE arm command runs at a time. The backend keeps a single `_active` job and refuses a new one (HTTP 409) while one is running — teleop, rollout, dryrun, snapshot and pose are all mutually exclusive because two processes opening COM6 simultaneously is how the arm jams. `/api/pose` and `/api/hold` also refuse while a job runs; pose reads the follower directly when idle.

## Voice front-end

`web/voice.py` (+ launcher `run_voice.bat`, parser regression `web/voice_selftest.py`) is a client of this API, not a second arm driver: it POSTs to these endpoints and never opens COM6, so the serial lock above still decides who moves the arm. Keep it that way — a voice command that opened the port itself would be able to collide with a teleop or rollout job. See the "Voice control" section of SKILL.md.

## Endpoints

| Endpoint | Action |
|---|---|
| GET `/api/status` | ports, cams, active job, movements, recent captures |
| POST `/api/teleop {on}` | start/stop `teleoperate.py` subprocess |
| POST `/api/rollout` | `rollout.py` on the pick3 checkpoint, `--strategy base --duration 30` |
| POST `/api/dryrun` | `dryrun_policy.py` (reads pose+cams, no arm motion) |
| POST `/api/snapshot` | `cam_snapshot.py` → `web/caps/` |
| POST `/api/hold` | SAFE STOP — sends NO position write (a rail read can't slam the base) |
| POST `/api/release` | `torque_off.py` — follower goes limp, 12 V stays on |
| POST `/api/goto` | moved to named pose or ad-hoc joint goals via `go_to_pose.py` (stepped + bound-limited, see below) |
| POST `/api/pose` | read follower ticks (idle only) |
| POST `/api/cancel` | stop active job |
| GET `/api/cap/<name>`, GET `/` | serve captured still / front-end |

## Hard rules baked into the backend

- `hold` and any stop never write a goal — keep the current pose by not commanding. Writing a read-back goal at stop is what slams the base from a 0/4095 rail.
- Backend is read-only on motor config: it can run the trained policy, snapshot, release and hold, but never rewrites HORN_OFFSET.

## Safe absolute move (`go_to_pose.py`)

The one position-goal command and the only safe way to send it: `POST /api/goto` with either `{"pose": "pickup_home"}` (named poses in `NAMED_POSES`, e.g. the recorded pick3 start) or ad-hoc joint goals `{"pan":2000,"elbow":1800}`. It is stepped + bound-limited because a raw goal write is how a rail slam happens:

1. Read the follower's real pose first (CMD 96 retries) past the 0/4095/544 rail junk; refuse if a read stays on a rail.
2. Ramp toward the goal in `MAX_STEP` (80-tick) increments at ~40 Hz — no joint ever jumps, and nothing drives past the rail (clamps at it, not over it).
3. Any live read that rails mid-travel ABORTS the drive rather than command a 0 base into a wall.

Only joints you pass move; omitted joints hold. Torque stays on at the end (12 V must be on for the move). The dashboard card is kind `goto`; both `goto` and `teleop` are serial-locked so they can't collide.

## Pitfall: goto joints use the LONG LeRobot flag names

`go_to_pose.py`'s argparse flags are derived from `JOINT_NAMES`, i.e. the **long** names (`--shoulder_pan`, `--shoulder_lift`, `--wrist_flex`, ...), not the short record keys (`pan`, `lift`, `wflex`, ...). If the caller builds the command with short names, argparse exits **rc 2, no move** — `error: unrecognized arguments: --pan 2355 --wrist_flex ...`. Map short→long before building the subprocess args (`pan→shoulder_pan`, ...). WATCH OUT: this failure is invisible when the arm already sits at the goal pose — a no-op move looks like success and the rc-2 job still "completed". Always read the job's rc and log tail (the History panel now persists them) rather than trusting "it didn't visibly move".

The dashboard was once reported broken because an earlier "verified" goto test had passed only because the arm was already at the target pose: the real regression (short-flag name bug) was latent and masked until tested with the arm somewhere else. Test a goto with a start pose that differs from the goal.

## Pitfall: the go-to ramp must converge on tolerance, not exact equality

Follower encoder reads jitter a few ticks, so a ramp loop that breaks only when `read == goal` never settles: it reaches within a couple ticks, keeps writing the goal, and burns the whole settle timeout — logging `timeout waiting to settle` while `final:` shows every joint a few ticks from target (a DONE move mislabeled as stuck). Converge on `|live − goal| <= TOL` (12 ticks): once a joint is within TOL stop commanding it, and break when all targets are converged. Same loop used to take the full 60 s timeout for a small move; after the tolerance fix a comparable move finished in ~7 s. A short move to a pose the arm already holds should return in seconds — if a goto takes tens of seconds and logs `timeout waiting to settle`, that is the exact-equality loop, not a slow arm.

## Quirk

`http.server`'s `log_message` is overridden to a no-op so the access log doesn't spam the console. Subprocesses launch with `CREATE_NO_WINDOW` so no console window pops per job. Job stdout is tailed (last ~50 lines, rolled to 64 KB) so the front-end shows live progress without a shell.

## Pitfall: pose panel shows `undefined`

`/api/pose` returns joints under the **full LeRobot names** (`shoulder_pan`, `shoulder_lift`, `elbow_flex`, `wrist_flex`, `wrist_roll`, `gripper`), but the dashboard's first cut looked them up under short labels (`pan`, `lift`, `elbow`, `wflex`, `wroll`, `grip`), so every tick rendered `undefined`. Map long→short explicitly in the front-end (`fullNames[i]` → short label `names[i]`) — do not assume a short form matches what the API emits. Symptom: an otherwise-working panel shows `undefined` while the page still reports "connected" — that is a front-end key mismatch, not a backend/hardware fault.

A started server is NOT an "it works" signal — the dashboard was once reported as an error/browser refused because nothing was actually listening on port 8000 (a test instance had been stopped). Before blaming the front-end, `curl http://127.0.0.1:8000/api/status` and confirm the server is up.

## Persisted job logs

Completed job stdout is written to `web/jobs/<jobid>.log` with metadata in `<jobid>.json` (rc, start/end, command); the front-end's Run-history panel reads `/api/history` and keeps the newest 30. This is what makes the goto/joint-name and convergence bugs diagnosable after the fact — the in-RAM tail that the active-job panel showed is lost the moment the job slot frees, so do not expect to reconstruct a finished run from `/api/status`. A child subprocess's stdout is block-buffered when it is a pipe, so its progress prints flush only on exit — tail lag is normal mid-run.
</｜DSML｜parameter