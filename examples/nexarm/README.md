# NexArm example scripts

Run these in order. Ports and camera indexes are discovered per machine — on
Linux `/dev/ttyUSB0` / `/dev/ttyUSB1` and `/dev/videoN`, on Windows `COM6` /
`COM7`; indexes change on every replug, so classify cameras by the still they
produce rather than by number. `python examples/nexarm/preflight.py` does that
discovery read-only and prints the two commands you need.

| Script | What it does | Touches the arm? |
|---|---|---|
| `preflight.py` | packages, groups, ports, a CMD 96 position read per arm, camera stills, sim compile | read only |
| `teleoperate.py` | leader drives follower live, Rerun preview at 30 fps | yes, moves |
| `record.py` | teleoperated episodes → a LeRobot dataset (use `--fps 15` on a laptop) | yes, moves |
| `dryrun_policy.py` | prints live pose, first action chunk and pre-close drift; saves camera frames | no motion |
| `rollout.py` | runs a trained policy (`--strategy base`) | yes, moves |
| `offline_replay.py` | check a trained policy reproduces its own recorded frames (needs both cameras) | no motion |
| `gripper.py` | open/close the jaws alone | yes, small |
| `go_to_pose.py` | stepped move to a named absolute pose | yes, moves |
| `torque_off.py` | release torque so the arm can be posed by hand | yes, goes limp |
| `read_bus_probe.py` / `read_startpose.py` / `measure_horn_offsets.py` | read or scratch poses on the bus, offsets | read / probe |
| `review_episodes.py` | score a dataset's episodes (reach, lift, gripper polarity) | no |
| `lift_sweep.py`, `cmp_start.py`, `extract_mid.py`, `extract_scan.py` | dataset analysis helpers | no |

Typical first session:

```bash
python examples/nexarm/preflight.py --follower /dev/ttyUSB0 --leader /dev/ttyUSB1 --cams 0 1 2
python examples/nexarm/teleoperate.py --follower-port /dev/ttyUSB0 --leader-port /dev/ttyUSB1 --front-cam 1 --wrist-cam 0 --fps 30
python examples/nexarm/record.py --follower-port /dev/ttyUSB0 --leader-port /dev/ttyUSB1 --front-cam 1 --wrist-cam 0 --fps 15 --repo-id local/nexarm_practice --num-episodes 1
```

Safety: Ctrl+C leaves torque on at the last goal (intentional). Unplug **12 V**,
not USB, to make the arm limp. Stay clear while it is tracking.

Full procedure and pitfalls: [`NEXARM-LAPTOP.md`](../../NEXARM-LAPTOP.md).
