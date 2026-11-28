#!/usr/bin/env python
"""Remeasure HORN_OFFSET the same way this kit's elbow/roll values were taken.

Do not run while teleop or record owns COM6/COM7.

Pose: both arms visually matched, upright, clear of the software pan stop.
Follower pan near 0 with the leader at mid-range is the stop — do not measure
from that pose. COM6 raw can sit on 0 / 4095 / 544 until CMD 68; this script
enters LeRobot mode on the follower and rejects rail reads.

Offset for joint i = follower[i] - official_map(leader)[i]
  official_map: ID2 (lift) mirrored 4096-pos; ID6 (gripper) scaled to
  [1195, 2833]; no HORN_OFFSET.

Default apply joints: elbow_flex (idx 2) and wrist_roll (idx 4) only.
Do NOT apply pan: a ~73-tick residual at the matched pose is correct;
pan -2048 was from an earlier pose (follower ~496 / leader ~2544) and
mapped the goal to 0 (base slam). Do not apply +1024 on elbow (clips 4095).
Gripper is the scaled map, not a horn.

This script prints a suggested HORN_OFFSET dict. It does not write nexarm.py
unless you pass --write.

Usage (one Command Prompt line, from C:\\Users\\bon3z\\lerobot-nexarm with nexarm):
  python examples/nexarm/measure_horn_offsets.py --follower-port COM6 --leader-port COM7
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

# Same rails the follower sanitizer treats as corrupt packet reads.
RAIL_MARGIN = 5
# Joints this kit actually stores in HORN_OFFSET after the official map.
DEFAULT_APPLY = ("elbow_flex", "wrist_roll")
# Pan residual under this is "matched enough"; do not invent a pan offset.
PAN_OK = 200
# Known-bad pan offset from the old folded pose.
FORBIDDEN_PAN = -2048


def official_map(leader_pos: list[int]) -> list[int]:
    """ID2/ID6 map only — no HORN_OFFSET. This is what offsets are measured against."""
    result = []
    for idx, pos in enumerate(leader_pos):
        p = max(POSITION_MIN, min(POSITION_MAX, int(round(pos))))
        if idx == 1:
            p = 4096 - p
        elif idx == 5:
            p = 2833 + (p - 2048) * 4
            p = max(1195, min(2833, p))
        result.append(max(POSITION_MIN, min(POSITION_MAX, p)))
    return result


def is_rail(value: int) -> bool:
    return value <= RAIL_MARGIN or value >= POSITION_MAX - RAIL_MARGIN


def read_clean(bus: NexArmMotorsBus, label: str, samples: int, delay_s: float) -> list[int]:
    rows: list[list[int]] = []
    for i in range(samples):
        pos = bus.read_positions(retries=10)
        rails = [JOINT_NAMES[j] for j, v in enumerate(pos) if is_rail(v)]
        print(f"  {label} sample {i + 1}/{samples}: {pos}" + (f"  RAIL {rails}" if rails else ""))
        rows.append(pos)
        time.sleep(delay_s)
    # Per-joint median; drop rail samples for that joint.
    out = []
    for j, name in enumerate(JOINT_NAMES):
        vals = [row[j] for row in rows if not is_rail(row[j])]
        if not vals:
            raise SystemExit(
                f"{label} {name} only returned rail ticks (0/4095). "
                "Follower needs CMD 68 (this script already sends it). "
                "Do not rewrite offsets from rails. Re-plug COM or power-cycle 12 V."
            )
        vals.sort()
        out.append(vals[len(vals) // 2])
    return out


def fmt_dict(offsets: dict[int, int]) -> str:
    if not offsets:
        return "{}"
    lines = ["HORN_OFFSET = {"]
    for idx, tick in offsets.items():
        sign = f"{tick:+d}" if tick else "0"
        lines.append(f"    {idx}: {tick},  # ID{idx + 1} {JOINT_NAMES[idx]} {sign}")
    lines.append("}")
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Remeasure NexArm HORN_OFFSET at a matched upright pose")
    p.add_argument("--follower-port", default="COM6")
    p.add_argument("--leader-port", default="COM7")
    p.add_argument("--samples", type=int, default=5)
    p.add_argument("--delay", type=float, default=0.05)
    p.add_argument(
        "--apply",
        default=",".join(DEFAULT_APPLY),
        help="Comma joints to put in HORN_OFFSET (default elbow_flex,wrist_roll). Never include gripper.",
    )
    p.add_argument(
        "--write",
        action="store_true",
        help="Overwrite HORN_OFFSET in src/lerobot/motors/nexarm/nexarm.py (default: print only).",
    )
    p.add_argument("-y", "--yes", action="store_true", help="Skip the pose-confirm prompt.")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    apply_names = [s.strip() for s in args.apply.split(",") if s.strip()]
    for name in apply_names:
        if name not in JOINT_NAMES:
            raise SystemExit(f"unknown joint {name!r}; choose from {JOINT_NAMES}")
        if name == "gripper":
            raise SystemExit("gripper is the scaled map, not a horn — do not apply an offset")
        if name == "shoulder_pan":
            print(
                "WARNING: applying pan is how -2048 slammed the base. "
                "Only keep pan if residual is hundreds of ticks at a matched upright pose, not ~73."
            )

    print("Close teleop/record first (they own the COM ports).")
    print("12 V ON, USB data only. Stay out of the sweep.")
    print("Pose: leader and follower LOOK THE SAME, upright, bases NOT on the pan stop.")
    print("Do not measure from a folded / gravity-rest pose.")
    if not args.yes:
        try:
            ok = input("Arms matched upright? type yes: ").strip().lower()
        except EOFError:
            ok = ""
        if ok != "yes":
            raise SystemExit("aborted")

    follower = NexArmMotorsBus(port=args.follower_port)
    leader = NexArmMotorsBus(port=args.leader_port)
    try:
        follower.connect()
        follower.enter_lerobot_mode()
        time.sleep(0.15)
        leader.connect()
        # Leader stays torque-off so you can hold the pose; follower torque is
        # left alone (do not command positions — this is a read-only measure).
        leader.set_torque(False)

        print("\nReading buses (CMD 96, last six int16s, retries=10)...")
        lead = read_clean(leader, "leader", args.samples, args.delay)
        fol = read_clean(follower, "follower", args.samples, args.delay)
    finally:
        for bus in (follower, leader):
            with contextlib.suppress(Exception):
                bus.disconnect()

    mapped = official_map(lead)
    residual = [fol[i] - mapped[i] for i in range(len(JOINT_NAMES))]

    print("\n--- buses ---")
    print("lead  ", lead)
    print("fol   ", fol)
    print("mapped", mapped, "  (official ID2/ID6, no HORN_OFFSET)")
    print("resid ", residual, "  (fol - mapped)")
    print("\nper joint:")
    print(f"{'joint':<16} {'idx':>3} {'lead':>6} {'fol':>6} {'mapped':>7} {'resid':>7}  note")
    suggested: dict[int, int] = {}
    for i, name in enumerate(JOINT_NAMES):
        note = ""
        if name == "gripper":
            note = "scaled map, not horn"
        elif name == "shoulder_lift":
            note = "mirrored 4096-pos"
        elif name == "shoulder_pan" and abs(residual[i]) < PAN_OK:
            note = f"~{residual[i]} ticks — do NOT apply (old -2048 slammed base)"
        elif name == "elbow_flex" and residual[i] > 500:
            note = "do not apply +1024 (clips 4095)"
        if name in apply_names:
            if name == "shoulder_pan" and residual[i] == FORBIDDEN_PAN:
                note = "REFUSED: -2048 is the known slam"
            elif name == "shoulder_pan" and abs(residual[i]) < PAN_OK:
                note = "skipped (small pan residual)"
            else:
                suggested[i] = int(residual[i])
                note = (note + " APPLY").strip()
        print(f"{name:<16} {i:3d} {lead[i]:6d} {fol[i]:6d} {mapped[i]:7d} {residual[i]:7d}  {note}")

    print("\ncurrent HORN_OFFSET in nexarm.py:")
    print(fmt_dict(dict(HORN_OFFSET)))
    print("\nsuggested HORN_OFFSET from this pose:")
    print(fmt_dict(suggested))

    if 0 in suggested and suggested[0] == FORBIDDEN_PAN:
        raise SystemExit("refusing to write pan -2048")

    if args.write:
        patch_horn_offset(suggested)
        print("\nwrote src/lerobot/motors/nexarm/nexarm.py — restart teleop to use it.")
    else:
        print("\nprint-only. Pass --write to replace HORN_OFFSET in nexarm.py.")
        print("Copy lives in OneDrive Builds/Nexarm Robot Arm/lerobot-nexarm; keep that in sync by hand.")


def patch_horn_offset(suggested: dict[int, int]) -> None:
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "src" / "lerobot" / "motors" / "nexarm" / "nexarm.py"
    text = path.read_text(encoding="utf-8")
    start = text.find("HORN_OFFSET = {")
    if start < 0:
        raise SystemExit(f"HORN_OFFSET block not found in {path}")
    end = text.find("}", start)
    if end < 0:
        raise SystemExit(f"HORN_OFFSET closing brace not found in {path}")
    new_block = fmt_dict(suggested)
    path.write_text(text[:start] + new_block + text[end + 1 :], encoding="utf-8")
    print(f"updated {path}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\naborted", file=sys.stderr)
        sys.exit(1)
