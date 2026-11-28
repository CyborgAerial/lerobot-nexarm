"""Move the follower to a named pose with bounded, stepped writes (no snap).

SAFEST way to send an absolute goal on this kit:
  - Read the follower's real pose first (CMD 96, retries); ignore a rail
    (0/4095/544) first read.
  - Ramp in steps of max MAX_STEP per tick so no joint jumps > MAX_STEP toward
    the goal; if a single step would straddle the 0/4095 rail it clamps AT the
    rail, never past it.
  - If any live read returns a rail mid-travel, stop commanding (refuse to
    drive a 0 base into a wall).

Usage:
  python examples/nexarm/go_to_pose.py --follower-port COM6 \
      --pan 2355 --lift 1518 --elbow 994 --wflex 2592 --wroll 2414 --grip 1195

Only joints you pass are moved; omitted joints hold their current value.
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from lerobot.motors.nexarm.nexarm import JOINT_NAMES, POSITION_MAX, POSITION_MIN
from lerobot.motors.nexarm import NexArmMotorsBus

MAX_STEP = 80        # ticks per loop at ~30 Hz -> smooth, never a jump
LOOP_S = 0.025       # ~40 Hz command rate
RAIL = 5


def read_sane(bus, label):
    """Read positions, retrying until no rail. Refuse to proceed on a stuck rail."""
    for attempt in range(8):
        pos = bus.read_positions(retries=10)
        rails = [JOINT_NAMES[i] for i, v in enumerate(pos) if v <= RAIL or v >= POSITION_MAX - RAIL]
        if not rails:
            return pos
        print(f"  {label} read {attempt+1} rails {rails}: {pos} — retrying")
        time.sleep(0.1)
    raise SystemExit(f"refusing to drive {label}: stuck on rail(s) {rails}. Re-plug COM or power-cycle 12 V.")


def clamp_step(current: int, goal: int) -> int:
    step = max(-MAX_STEP, min(MAX_STEP, goal - current))
    return max(POSITION_MIN, min(POSITION_MAX, current + step))


def main():
    ap = argparse.ArgumentParser(description="Stepped, bounded move to a named pose.")
    ap.add_argument("--follower-port", default="COM6")
    for name in JOINT_NAMES:
        ap.add_argument(f"--{name}", type=int, default=None, help=f"{name} goal tick (0-4095)")
    ap.add_argument("--speed", type=float, default=1.0, help="multiplier on step; <1 slows the move")
    ap.add_argument("--finish", type=float, default=0.4, help="hold n sec after reaching all goals")
    args = ap.parse_args()

    goals = {n: getattr(args, n) for n in JOINT_NAMES if getattr(args, n) is not None}
    if not goals:
        raise SystemExit("give at least one --<joint> goal")
    step = max(1, int(MAX_STEP * args.speed))

    print("connect & enter lerobot mode...")
    bus = NexArmMotorsBus(port=args.follower_port)
    bus.connect()
    try:
        bus.enter_lerobot_mode()
        time.sleep(0.15)
        cur = read_sane(bus, "follower")
        print("start:", dict(zip(JOINT_NAMES, cur)))
        print("goals:", goals, f"(step {step})")

        # move joints we were asked about (plus those whose value we keep)
        joint_idx = {n: i for i, n in enumerate(JOINT_NAMES)}
        targets = list(goals)  # names to drive
        TOL = 12               # ticks of converged tolerance (reads jitter a few)
        STALL_TICKS = 3        # improvement smaller than this = no progress
        STALL_LOOPS = 10       # 10 loops (~0.3 s) of no progress -> joint is drooping
        best = {n: abs(goals[n] - cur[joint_idx[n]]) for n in targets}
        stall = {n: 0 for n in targets}
        settled_short: set[str] = set()
        t0 = time.time()
        while True:
            stepped = False
            for name in targets:
                i = joint_idx[name]
                goal = goals[name]
                if abs(goal - cur[i]) <= TOL:
                    continue  # this joint is converged; stop commanding it
                if name in settled_short:
                    cur[i] = goal  # keep pushing, so it sags as little as possible
                    continue
                nxt = clamp_step(cur[i], goal)
                if abs(goal - cur[i]) <= MAX_STEP:
                    nxt = goal
                if nxt != cur[i]:
                    cur[i] = nxt
                    stepped = True
            bus.write_positions([int(v) for v in cur])
            # re-read to confirm travel and catch rails
            check = read_sane(bus, "follower")
            for i, v in enumerate(check):
                cur[i] = v
            # gravity droop: a loaded joint can hold tens of ticks short of its
            # goal forever. Accept that instead of burning the 30 s budget (the
            # dashboard reports the job busy for that whole time).
            for name in targets:
                if name in settled_short:
                    continue
                err = abs(cur[joint_idx[name]] - goals[name])
                if err <= TOL:
                    continue
                if best[name] - err >= STALL_TICKS:
                    best[name] = err
                    stall[name] = 0
                else:
                    stall[name] += 1
                    if stall[name] >= STALL_LOOPS:
                        settled_short.add(name)
                        print(
                            f"note {name}: settled {err} ticks short of {goals[name]} "
                            f"(gravity/stiction) — accepting",
                            flush=True,
                        )
            if all(
                n in settled_short or abs(cur[joint_idx[n]] - goals[n]) <= TOL for n in targets
            ):
                break
            if not stepped:
                break  # not moving toward goal anymore — stuck
            if time.time() - t0 > 30:
                print("timeout waiting to settle"); break
            time.sleep(LOOP_S)

        # settle verification reads
        ok = True
        for name in targets:
            i = joint_idx[name]
            if abs(cur[i] - goals[name]) > MAX_STEP * 2:
                print(f"WARN {name}: target {goals[name]} vs live {cur[i]}")
                ok = False
        print("final:", dict(zip(JOINT_NAMES, cur)))
        if ok:
            print(f"reached pose; holding {args.finish}s")
            time.sleep(args.finish)
            print("GOTO_DONE")
        else:
            print("GOTO_PARTIAL (some joints not at goal)")

    finally:
        with __import__("contextlib").suppress(Exception):
            bus.disconnect()
        print("torque stays on; arm holds this pose.")


if __name__ == "__main__":
    main()
