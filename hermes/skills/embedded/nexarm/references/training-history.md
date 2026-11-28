# NexArm run history

What each training job was and what it taught, kept out of SKILL.md so the always-on
rules stay short. Read this when deciding whether to retrain, resume, or retest an old
checkpoint.

## nexarm_act — do not train or resume

The first full-set job. Reserved: SKILL.md's Resume section keeps the rule that this
output dir is not a training or resume target.

## nexarm_pick2 (eps 1–29, 100k steps)

- First failed as hover on an inverted gripper rule. Re-scored on the correct polarity
  (1195 = open), eps 1–29 are a consistent grasp → lift → carry → place; ep 0 is a
  closed-start warm-up, drop it.
- Practice1–5 were failed on that same wrong rule. Their real faults were slow approach,
  low lift, or ending while still holding.
- Verdict: replays its training data offline, but missed twice on the arm once the rig no
  longer matched the recordings.

## nexarm_pick3 — the working checkpoint

- 35 episodes captured at `--fps 15`, screwdriver on a taped spot, one mid-range-elbow
  home pose. Only **11 of 35** actually lifted the tip clear of the mat
  (eps 9,10,11,13,14,15,17,19,22,28,33). The other 24 grasped and pivoted in place with
  the tip dragged along the mat — their low elbow + wrist_flex motion while closed is the
  signature.
- Trained on that 11-episode subset: 40k steps, `--batch_size=8`, ~2 h, ~4.9 steps/s.
- Offline replay against its own frames: all-6 mean L1 ~226 ticks / gripper ~528 (pick2
  for comparison: ~122 / ~388). Looser is expected at 40k steps on 11 episodes, and
  whole-chunk L1 overstates the error of the executed t=0 action.
- Live rollout verdict: **SOLVED** — held the start, reached onto the handle, closed
  ~2300, lifted the tip clear, carried.
- The dryrun's "does not accept this start pose" line is calibrated for pick2's
  jaws-already-on-the-handle demos. For a clear-start pick it is a FALSE ALARM: the
  pre-close arm drift (elbow ~964→1568, wflex ~2558→2971) *is* the registered reach.
- Keep the rig: taped camera/mat, taped screwdriver spot, mid-range-elbow home, same
  lighting. The scene is part of the policy.
