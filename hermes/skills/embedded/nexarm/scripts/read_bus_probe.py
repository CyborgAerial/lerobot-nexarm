#!/usr/bin/env python
"""Read-only probe for a joint that stops following the leader. No pose prompt, no write.

Usage: python read_bus_probe.py --follower-port COM6 --leader-port COM7
Pose both arms visually matched at the FAILING pose (e.g. leader elbow below 90 deg),
hold still, then run. Prints leader / follower / mapped-with-offsets / residual.
Does NOT command positions or rewrite HORN_OFFSET.

Run with the nexarm conda python.
"""
from __future__ import annotations

import argparse
import contextlib
import sys
import time

from lerobot.motors.nexarm import NexArmMotorsBus
from lerobot.motors.nexarm.nexarm import (
    HORN_OFFSET,
    JOINT_NAMES,
    POSITION_MAX,
    POSITION_MIN,
)


def official_map(leader_pos: list[int]) -> list[int]:
    """Same as map_leader_to_follower but computed here for the printout."""
    result = []
    for idx, pos in enumerate(leader_pos):
        p = max(POSITION_MIN, min(POSITION_MAX, int(round(pos))))
        if idx == 1:
            p = 4096 - p
        elif idx == 5:
            p = 2833 + (p - 2048) * 4
            p = max(1195, min(2833, p))
        p += HORN_OFFSET.get(idx, 0)
        result.append(max(POSITION_MIN, min(POSITION_MAX, p)))
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--follower-port", default="COM6")
    ap.add_argument("--leader-port", default="COM7")
    ap.add_argument("--samples", type=int, default=3)
    args = ap.parse_args()

    print("Close teleop/record first. 12 V ON. Pose both arms at the FAILING pose,")
    print("hold still, then this reads. Does not command motion or write offsets.\n")
    try:
        input("Failing pose set and arms still? Enter to read: ")
    except EOFError:
        pass

    fol = NexArmMotorsBus(port=args.follower_port)
    le = NexArmMotorsBus(port=args.leader_port)
    try:
        fol.connect()
        fol.enter_lerobot_mode()
        time.sleep(0.15)
        le.connect()
        le.set_torque(False)
        for _ in range(args.samples):
            lead = le.read_positions(retries=10)
            fpos = fol.read_positions(retries=10)
            mapped = official_map(lead)
            res = [fpos[i] - mapped[i] for i in range(len(JOINT_NAMES))]
            print(f"lead  {lead}")
            print(f"fol   {fpos}   mapped {mapped}   resid {res}")
            time.sleep(0.05)
    finally:
        for bus in (fol, le):
            with contextlib.suppress(Exception):
                bus.disconnect()
    print("\nIf follower elbow is ~0/544/4095 while leader moves, it is pinned on a rail."
          "If it sits just above 544 (e.g. ~614) at END of a joint's travel, it is at its"
          "mechanical floor, not a clamp - keep the trajectory off that band.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\naborted", file=sys.stderr)
        sys.exit(1)
