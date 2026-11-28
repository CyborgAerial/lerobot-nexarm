# Review a NexArm pick dataset before train

Read parquet with the `nexarm` conda Python (`pyarrow` is there; Hermes Python is not). Videos are AV1; decode with `av` from that same env. Front is split across several mp4s — map a global frame index through cumulative frame counts or `meta/episodes` `videos/observation.images.front/from_timestamp`. Do not assume one file. Task text is in `meta/tasks.parquet`, not the README.

Which folder was trained: the job's `pretrained_model/train_config.json` `dataset.root`, not the newest directory name. A Hub 401 on `api/repos/create` after `Stop recording` does **not** mean the take was lost — glob `%USERPROFILE%\.cache\huggingface\lerobot\local\<repo_id>_*` for `meta/info.json`. Do not treat `--repo-id local/foo` as the on-disk path.

## Pass / fail

Fail the set (do not train, do not add steps) if any of these hold:

- Any episode is frozen: action range ~0 on every joint for the full episode, or front shows an empty mat the whole episode.
- Most episodes never grasp or never move while grasping. Do not use elbow Δ alone: a set that starts above the object reaches with shoulder_lift/pan (elbow median ~137 was wrongly called hover). Use arm motion during the closed interval.
- Grasp without lift: an episode can close on the object and carry it a long way via **pan** yet never raise it — the tip stays dragged on the mat the whole hold. Distinguish carry from lift with the vertical joints: motion is only real lift when **elbow_flex + wrist_flex move substantially (hundreds of ticks) while closed**, and the definitive check is a **mid-hold FRONT frame by eye showing an air gap under the tip**. Pan-only closed travel with elbow+wrist flat (~28–99 ticks) is dragging, not picking. Do not score it with a color/centroid pass — a static green region in the scene dominates a screwdriver centroid and reports a flat constant (junk). Cull no-lift episodes from the training subset rather than train the anti-goal (drag traps that sank pick2).
- No grasp cycle. Gripper polarity: **1195 open**, ~2200–2400 closed on the handle, ~2777/2833 closed empty (higher = more closed). A pick starts ≤ ~1400 with empty jaws, rises to ~2300 on the object, and the arm moves while it is closed. Frame-0 state ~2200–2400 means the object was already in the jaws; frame-0 ~2833 is a closed-empty start. Verify polarity on a tick-labelled wrist contact sheet before failing anything on gripper ticks.
- Run `scripts/review_episodes.py <dataset_folder>` for per-episode start aperture, close/release times, held seconds, motion while closed, and home error.
- Start pose is inconsistent. Elbow or wrist_flex start swinging by hundreds of ticks across episodes makes ACT average them into one pose that is over nothing.
- `observation.state` pan or wrist_roll stuck near 512/544 while action for that joint is ~1700–2100. Drop those episodes; do not “fix” them in stats.
- Wrist still, looked at by eye, is a ceiling or a face. A pale grid is not proof of the cutting mat. Do not score wrist frames with a green-pixel or contrast threshold — ceiling and cutting mat both trip it, and a vision pass on a 320×240 still can call the same frame both. Crop and look.

## What a keeper episode looks like

Same start pose as the rest. Front shows the object on the **taped spot of the cutting mat** at frame 0 (not on the tablecloth beside the mat). Wrist shows fingers and the mat, not the ceiling. Trajectory is open → reach → close → lift **clear of the mat** → home, gripper open. An episode that ends mid-travel, shaft still touching the mat, is a partial — fail a practice take that looks like that, and do not let it be the only real episode in a 30-set. A vision pass on a 320×240 still can call the same late wrist frame both "object in gripper" and "on mat / ceiling"; crop and look, then trust front for lift-clear.

## Hub sets

`hf datasets ls --search nexarm` lists other people's captures. Confirm `meta/info.json` (`robot_type`, camera keys, wrist resolution) and `meta/tasks.parquet` before treating one as usable. Same joint names are not this arm's calibration or this desk's scene.
