#!/usr/bin/env python
"""Voice-control regression test (no mic, no arm).

Text-level checks of the intent parser, the yes/no reader and the panic word.
Transcripts in the command table are REAL Vosk output for SAPI-synthesised
speech (the offline model hears "nexarm" as "next arm", "pose" as "impose",
"teleop" as "telling op"), so this pins what the live recognizer actually says.

  python web/voice_selftest.py            # parser only
  python web/voice_selftest.py --wavs DIR # also transcribe+parse every wav
"""
import argparse
from pathlib import Path

import voice as v

# (utterance, expected intent or None to mean "not for us")
CASES = [
    ("next arm status", "status"),
    ("next are impose", "pose"),
    ("next arm stop", "stop"),
    ("next arm hold", "hold"),
    ("next arm take a snapshot", "snapshot"),
    ("next arm dry run", "dryrun"),
    ("next arm telling up on", "teleop_on"),
    ("next arm telling op off", "teleop_off"),
    ("next arm go home", "home"),
    ("next arm go to the pick up home posts", "home"),
    ("next arm pick up the screwdriver", "rollout"),
    ("next arm run the policy", "rollout"),
    ("next arm release that york", "release"),
    ("next arm go limp", "release"),
    # gripper: verb+nouns, plus the ways Vosk mangles "gripper" (jar / grabber / griper)
    ("next arm open the gripper", "gripper_open"),
    ("next arm open the jaws", "gripper_open"),
    ("next arm open the jar", "gripper_open"),
    ("next arm open the grabber", "gripper_open"),
    ("next arm close the gripper", "gripper_close"),
    ("next arm close the jaws", "gripper_close"),
    ("next arm grip it", "gripper_close"),
    ("next arm cancel", "stop"),
    ("next arm what is your status", "status"),
    ("stop", "stop"),                       # panic word needs no wake word
    ("next arm obey", None),                # nonsense stays nonsense
    ("next arm", "noop"),                   # wake word with no command
]

# Ordinary speech that must NOT move the arm even with the wake word in earshot.
IGNORE = [
    "let us talk about something else entirely",
    "the weather is nice today",
    "i will go to the store later",
    "please stop by the shop on your way home",
    "that is a nice pose for the camera",
    "hold on a second i need to think",
    "release the pressure from the tire",
    "the status of the project is unclear",
    "run the policy review meeting tomorrow",
    "go home and sleep",
    "let me hold your hand",
    "the arm looks good today",
    "next time we should try the elbow",
    "stop the music",
]

YESNO = [("yes", "yes"), ("yeah", "yes"), ("yep", "yes"), ("do it", "yes"),
         ("go ahead", "yes"), ("sure", "yes"), ("correct", "yes"),
         ("no", "no"), ("nope", "no"), ("do not", "no"), ("no thanks", "no"),
         ("stop", "no"), ("hmm", None), ("what time is it", None)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wavs", help="folder of 16k mono wavs to transcribe + parse")
    ap.add_argument("--model", default=str(v.DEFAULT_MODEL))
    args = ap.parse_args()

    fails = 0
    print("== command utterances ==")
    for text, want in CASES:
        m = v.parse(text)
        got = None if m is None else m.name
        ok = got == want
        fails += 0 if ok else 1
        extra = "" if m is None else f"  {m.score:.2f} via {m.key!r}"
        print(f"  {'ok  ' if ok else 'FAIL'} {text!r:44} -> {got} (want {want}){extra}")

    print("== must be ignored ==")
    for text in IGNORE:
        m = v.parse(text)
        ok = m is None
        fails += 0 if ok else 1
        print(f"  {'ok  ' if ok else 'FAIL'} {text!r:50} -> {None if m is None else m.name}")

    print("== yes / no ==")
    for text, want in YESNO:
        got = v.yes_no(text)
        ok = got == want
        fails += 0 if ok else 1
        print(f"  {'ok  ' if ok else 'FAIL'} {text!r:18} -> {got} (want {want})")

    if args.wavs:
        print(f"== wavs in {args.wavs} ==")
        lis = v.Listener(Path(args.model))
        for w in sorted(Path(args.wavs).glob("*.wav")):
            t = lis.transcript_of_wav(w)
            m = v.parse(t)
            print(f"  {w.name} {t!r} -> {None if m is None else m.name}")

    print(f"\n{fails} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
