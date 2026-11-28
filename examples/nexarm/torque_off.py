"""Release follower torque so the arm goes limp, but WITHOUT a read-then-write
that could slam the base. Connects, enters LeRobot mode, sends one torque-off,
and leaves the port open long enough for the pose to complete (skill: a one-shot
set_torque(False) then disconnect re-locks — the hold must own the port + repeat CMD 98).

SAFE on this kit: 12 V stays ON (servos unpowered/limp). Never read_positions()
and write that as a goal (0/4095 rails slam the base).

Usage: python examples/nexarm/torque_off.py --follower-port COM6 --hold-sec 3
"""
import argparse
import contextlib
import time

from lerobot.motors.nexarm import NexArmMotorsBus


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--follower-port", default="COM6")
    ap.add_argument("--hold-sec", type=float, default=3.0,
                    help="seconds to hold torque-off before disconnecting (repeat CMD 98)")
    args = ap.parse_args()

    bus = NexArmMotorsBus(port=args.follower_port)
    print("connecting...")
    bus.connect()
    try:
        print("entering LeRobot mode...")
        bus.enter_lerobot_mode()
        time.sleep(0.15)
        print("releasing torque (CMD 98)...")
        done = bus.set_torque(False)
        # Repeat for the hold window so the servo really stays off while the bus
        # is still open (skill: torque-off does not stick after port closes).
        deadline = time.time() + args.hold_sec
        count = 1
        while time.time() < deadline:
            time.sleep(0.4)
            if count % 3 == 0:
                with contextlib.suppress(Exception):
                    bus.set_torque(False)
            count += 1
        print(f"torque released; held for {args.hold_sec}s; arm is limp (12 V still on).")
    finally:
        with contextlib.suppress(Exception):
            bus.disconnect()
    print("TORQUE_OFF_DONE")


if __name__ == "__main__":
    main()
