"""Open or close only the gripper, leaving the arm's pose untouched.

Polarity on this kit (from the pick3 episodes): 1195 = open, higher = more
closed; ~2780 = jaws met with nothing between them, ~2200-2400 = closed on
a thick handle. A THIN tool (a small hemostat) lets the jaws nearly shut —
~2700-2710 — which is the same aperture empty jaws reach, so the tick count
alone cannot prove a grip. Ask the operator, or watch the jaws.

  python examples/nexarm/gripper.py --follower-port /dev/ttyUSB1 --action open
  python examples/nexarm/gripper.py --follower-port /dev/ttyUSB1 --action close

The other five joints are written back at the pose read at start (frozen), so
a gripper command holds the pose instead of drifting it. A close that stalls
on an object is SUCCESS (it is gripping); an open that stalls is a jam.
"""
from __future__ import annotations

import argparse
import contextlib
import time

from lerobot.motors.nexarm import NexArmMotorsBus
from lerobot.motors.nexarm.nexarm import JOINT_NAMES, POSITION_MAX, POSITION_MIN

MAX_STEP = 40         # gripper ticks per loop — gentle, no jaw slam
LOOP_S = 0.02
RAIL = 5
GRIP_IDX = JOINT_NAMES.index("gripper")
OPEN_TICKS = 1200     # jaws apart (pick3 open value is 1195)
CLOSE_TICKS = 2780    # jaws commanded together; stalls on whatever is between
TOL = 15
STALL_TICKS = 3
STALL_LOOPS = 10


def read_sane(bus, label):
    rail = []
    for attempt in range(8):
        pos = bus.read_positions(retries=10)
        rail = [JOINT_NAMES[i] for i, v in enumerate(pos) if v <= RAIL or v >= POSITION_MAX - RAIL]
        if not rail:
            return pos
        print(f"  {label} read {attempt + 1} rails {rail}: {pos} — retrying")
        time.sleep(0.1)
    raise SystemExit(f"refusing to drive {label}: stuck on rail(s) {rail}. Re-plug or power-cycle 12 V.")


def main():
    ap = argparse.ArgumentParser(description="Open/close the gripper only; hold the arm pose.")
    ap.add_argument("--follower-port", default="COM6")
    ap.add_argument("--action", choices=("open", "close"), required=True)
    ap.add_argument("--open", dest="open_ticks", type=int, default=OPEN_TICKS)
    ap.add_argument("--close", dest="close_ticks", type=int, default=CLOSE_TICKS)
    ap.add_argument("--hold-sec", type=float, default=0.3)
    args = ap.parse_args()

    goal = args.open_ticks if args.action == "open" else args.close_ticks
    goal = max(POSITION_MIN, min(POSITION_MAX, goal))

    print(f"connect & enter lerobot mode ({args.action} -> {goal})...")
    bus = NexArmMotorsBus(port=args.follower_port)
    bus.connect()
    try:
        bus.enter_lerobot_mode()
        time.sleep(0.15)
        pose = read_sane(bus, "follower")
        hold = list(pose)  # frozen arm pose; only the gripper moves
        print("start:", dict(zip(JOINT_NAMES, pose)))
        start = pose[GRIP_IDX]

        if abs(goal - start) <= TOL:
            print(f"gripper already at {start} (goal {goal})")
            print("GRIPPER_DONE")
            return

        cur = start
        best = abs(goal - cur)
        stall = 0
        settled = False
        t0 = time.time()
        while True:
            step = max(-MAX_STEP, min(MAX_STEP, goal - cur))
            nxt = goal if abs(goal - cur) <= MAX_STEP else cur + step
            hold[GRIP_IDX] = int(nxt)
            bus.write_positions([int(v) for v in hold])
            time.sleep(LOOP_S)
            cur = read_sane(bus, "follower")[GRIP_IDX]
            err = abs(goal - cur)
            if err <= TOL:
                break
            if best - err >= STALL_TICKS:
                best, stall = err, 0
            else:
                stall += 1
                if stall >= STALL_LOOPS:
                    settled = True
                    break
            if time.time() - t0 > 12:
                print("timeout waiting for the gripper")
                break
        aperture = read_sane(bus, "follower")[GRIP_IDX]
        moved = aperture - start
        print(f"gripper: {start} -> {aperture} (goal {goal}, moved {moved})")
        time.sleep(args.hold_sec)

        if settled and err > 200:
            if args.action == "close":
                print(f"closed on something: aperture {aperture} — gripping")
                print("GRIPPER_DONE")
            else:
                print(f"BLOCKED opening: aperture stuck at {aperture} {err} short of {goal}")
                raise SystemExit(3)
        elif err > 200:
            print(f"WARN gripper {err} ticks short of {goal}")
            print("GRIPPER_PARTIAL")
        else:
            # A thin tool (hemostat handle) stops the jaws at almost the same
            # aperture as empty jaws, so name the aperture instead of implying
            # the jaws were empty.
            print(f"gripper {args.action}; arm pose unchanged "
                  f"(aperture {aperture}, {err} short of {goal})")
            print("GRIPPER_DONE")
    finally:
        with contextlib.suppress(Exception):
            bus.disconnect()
        print("torque stays on; arm holds this pose.")


if __name__ == "__main__":
    main()
