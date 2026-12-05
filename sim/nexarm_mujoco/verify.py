"""Checks that the model behaves, not just compiles.  python verify.py

1. hold    : sit at the home pose for 2 s -> residual velocity and drift
2. gravity : worst-case static shoulder torque vs. the servo torque limit
3. step    : 0.6 rad step per joint, servo model vs the same PID with no motion profile
4. sweep   : all six channels move at once -> tracking error, torque saturation
5. grasp   : IK to the cube, close, lift 8 cm, shake -> does the cube stay in the jaws
Images are written to out/.
"""

import os

os.environ.setdefault("MUJOCO_GL", "egl")

from pathlib import Path

import calibration as cal
import imageio
import mujoco
import numpy as np
from nexarm_sim import NAMES, NexArmSim

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)


def act(counts):
    return {f"{n}.pos": c for n, c in zip(NAMES, counts, strict=True)}


def run(sim, counts, seconds, log=None):
    for _ in range(round(seconds * sim.fps)):
        sim.send_action(act(counts))
        if log is not None:
            log.append(sim.joint_counts().copy())


def free_view(sim, az=120, el=-20, dist=0.8, look=(0.12, 0, 0.14)):
    cam = mujoco.MjvCamera()
    mujoco.mjv_defaultFreeCamera(sim.model, cam)
    cam.lookat[:] = look
    cam.distance, cam.azimuth, cam.elevation = dist, az, el
    sim.renderer.update_scene(sim.data, camera=cam)
    return sim.renderer.render().copy()


def home_counts():
    return np.array([j.center for j in cal.ARM_JOINTS] + [cal.GRIPPER_COUNT_OPEN], float)


# ---------------------------------------------------------------- 1. hold
def test_hold(sim):
    sim.reset()
    c0 = sim.joint_counts()
    run(sim, home_counts(), 2.0)
    drift = np.abs(sim.joint_counts() - c0)
    print(
        f"1. hold     max|qvel| = {np.abs(sim.data.qvel[:7]).max():.2e} rad/s, "
        f"max drift = {drift.max():.2f} counts"
    )


# ---------------------------------------------------------------- 2. gravity
def test_gravity(sim):
    m, d = sim.model, sim.data
    rng = np.random.default_rng(0)
    worst, reach = 0.0, 0.0
    for _ in range(4000):
        q = rng.uniform(sim.lim[:, 0], sim.lim[:, 1])
        d.qpos[sim.qadr] = q
        d.qvel[:] = 0
        mujoco.mj_forward(m, d)
        t = abs(d.qfrc_bias[sim.vadr[1]])
        if t > worst:
            worst, reach = t, np.hypot(*d.site("pinch").xpos[:2])
    payload = 0.5 * 9.81 * reach
    print(
        f"2. gravity  worst shoulder_lift torque = {worst:.2f} N*m unloaded, "
        f"{worst + payload:.2f} N*m with 500 g at {reach:.2f} m reach; "
        f"limit {cal.SERVO_TORQUE_NM} N*m (30 kg.cm servo would give 2.94)"
    )


# ---------------------------------------------------------------- 3. step
def step_metrics(t, y, y0, y1):
    f = (y - y0) / (y1 - y0)
    t10 = t[np.argmax(f >= 0.1)]
    t90 = t[np.argmax(f >= 0.9)]
    outside = np.where(np.abs(f - 1) > 0.02)[0]
    settle = t[min(outside[-1] + 1, len(t) - 1)] if len(outside) else 0.0
    return (t90 - t10) * 1e3, settle * 1e3, (f.max() - 1) * 100, abs(y[-1] - y1)


def test_step(xml):
    print("3. step     0.6 rad step, per joint (rise 10-90 %, settle to 2 %, overshoot, final error)")
    for i, j in enumerate(cal.ARM_JOINTS):
        row = []
        for ideal in (False, True):
            sim = NexArmSim(xml, cameras=(), ideal_servos=ideal)
            lo, hi = cal.joint_limits_rad(j)
            q0, q1 = (0.0, 0.6) if hi >= 0.6 else (0.0, -0.6)
            start = home_counts()
            goal = start.copy()
            goal[i] = cal.rad_to_counts(j, q1)
            sim.reset(act(start))
            log = []
            run(sim, goal, 2.0, log)
            y = np.array(log)[:, i]
            t = (np.arange(len(y)) + 1) / sim.fps
            row.append(step_metrics(t, y, start[i], goal[i]))
        (r, s, o, e), (ri, si, oi, ei) = row
        print(
            f"   {j.name:14} servo model: rise {r:4.0f} ms settle {s:4.0f} ms overshoot {o:4.1f} % "
            f"err {e:4.1f} cnt | no profile: rise {ri:4.0f} ms settle {si:4.0f} ms overshoot {oi:4.1f} %"
        )


# ---------------------------------------------------------------- 4. sweep
def test_sweep(sim):
    sim.reset()
    goal = home_counts()
    for i, j in enumerate(cal.ARM_JOINTS):
        lo, hi = cal.joint_limits_rad(j)
        goal[i] = cal.rad_to_counts(j, lo + 0.7 * (hi - lo) if i % 2 else lo + 0.3 * (hi - lo))
    goal[5] = (cal.GRIPPER_COUNT_OPEN + cal.GRIPPER_COUNT_CLOSED) / 2
    sat = np.zeros(5)
    n = round(3.0 * sim.fps)
    for _ in range(n):
        sim.send_action(act(goal))
        sat += np.abs(sim.data.ctrl[sim.act]) >= sim.tau_max - 1e-6
    err = np.abs(sim.joint_counts() - goal)
    print(
        "4. sweep    all channels at once, error after 3 s (counts): "
        + ", ".join(f"{n_}={e:.1f}" for n_, e in zip(NAMES, err, strict=True))
        + f"; frames with saturated torque: {int(sat.max())}/{n}"
    )
    imageio.imwrite(OUT / "sweep_pose.png", free_view(sim))


# ---------------------------------------------------------------- 5. grasp
def ik(sim, target, iters=300, seeds=20):
    """Damped least squares on the pinch site: position + gripper pointing straight down.
    Best of several random seeds, so a failure means unreachable, not a bad start."""
    rng = np.random.default_rng(1)
    best = None
    for s in range(seeds):
        q0 = np.array([0.0, 0.6, -1.2, 1.2, 0.0]) if s == 0 else rng.uniform(sim.lim[:, 0], sim.lim[:, 1])
        res = _ik_once(sim, target, q0, iters)
        if best is None or res[1] + 0.01 * np.radians(res[2]) < best[1] + 0.01 * np.radians(best[2]):
            best = res
    return best


def _ik_once(sim, target, q, iters):
    m, d = sim.model, sim.data
    sid = m.site("pinch").id
    q = np.clip(q, sim.lim[:, 0], sim.lim[:, 1])
    jp, jr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
    for _ in range(iters):
        d.qpos[sim.qadr] = q
        mujoco.mj_kinematics(m, d)
        mujoco.mj_comPos(m, d)
        mujoco.mj_jacSite(m, d, jp, jr, sid)
        x_axis = d.site_xmat[sid].reshape(3, 3)[:, 0]  # finger direction
        e = np.concatenate([target - d.site_xpos[sid], 0.3 * np.cross(x_axis, [0, 0, -1])])
        jac = np.vstack([jp[:, sim.vadr], 0.3 * jr[:, sim.vadr]])
        q = q + jac.T @ np.linalg.solve(jac @ jac.T + 1e-4 * np.eye(6), e)
        q = np.clip(q, sim.lim[:, 0], sim.lim[:, 1])
    d.qpos[sim.qadr] = q
    mujoco.mj_kinematics(m, d)
    x_axis = d.site_xmat[sid].reshape(3, 3)[:, 0]
    return q, np.linalg.norm(target - d.site_xpos[sid]), np.degrees(np.arccos(-x_axis[2]))


def test_grasp(sim):
    m, d = sim.model, sim.data
    sim.reset()
    cube0 = d.body("cube").xpos.copy()
    poses = {}
    for name, dz in (("above", 0.07), ("grasp", 0.0)):
        q, perr, tilt = ik(sim, cube0 + [0, 0, dz])
        poses[name] = [cal.rad_to_counts(j, a) for j, a in zip(cal.ARM_JOINTS, q, strict=True)]
        print(
            f"5. grasp    IK '{name}': position error {perr * 1e3:.2f} mm, finger tilt from vertical {tilt:.1f} deg"
        )
    sim.reset()
    g_open, g_closed = cal.GRIPPER_COUNT_OPEN, cal.GRIPPER_COUNT_CLOSED
    frames = []
    for pose, grip, secs in (
        ("above", g_open, 1.5),
        ("grasp", g_open, 1.2),
        ("grasp", g_closed, 1.0),
        ("above", g_closed, 1.5),
    ):
        run(sim, poses[pose] + [grip], secs)
        frames.append(free_view(sim, az=150, el=-25, dist=0.55, look=(0.2, 0, 0.06)))
    obs = sim.get_observation()
    lift = d.body("cube").xpos[2] - cube0[2]
    gap = (cal.JAW_STROKE_M - (d.qpos[sim.jaw_q[0]] - d.qpos[sim.jaw_q[1]]) / 2) * 2
    forces = []
    for pad in ("right_jaw_pad", "left_jaw_pad"):
        f6, tot = np.zeros(6), 0.0
        for k in range(d.ncon):
            c = d.contact[k]
            if {m.geom(c.geom1).name, m.geom(c.geom2).name} == {pad, "cube"}:
                mujoco.mj_contactForce(m, d, k, f6)
                tot += f6[0]
        forces.append(tot)
    rel0 = d.site("pinch").xpos - d.body("cube").xpos
    # shake: swing the base +/-0.5 rad while holding
    for s in (+1, -1, 0):
        p = list(poses["above"])
        p[0] = cal.rad_to_counts(cal.ARM_JOINTS[0], 0.5 * s)
        run(sim, p + [g_closed], 1.0)
    slip = np.linalg.norm((d.site("pinch").xpos - d.body("cube").xpos) - rel0)
    print(
        f"            cube lifted {lift * 1e3:.1f} mm; pad gap {gap * 1e3:.1f} mm (cube is 30.0); "
        f"pad forces {forces[0]:.1f} / {forces[1]:.1f} N; gripper.pos reads {obs['gripper.pos']:.0f} "
        f"(commanded {g_closed}); slip after base swing {slip * 1e3:.2f} mm"
    )
    imageio.imwrite(OUT / "grasp_sequence.png", np.hstack(frames))
    imageio.imwrite(OUT / "grasp_cameras.png", np.hstack([obs["front"], obs["wrist"]]))
    return lift, slip


if __name__ == "__main__":
    xml = Path(__file__).resolve().parent / "scene.xml"
    sim = NexArmSim(xml)
    test_hold(sim)
    test_gravity(sim)
    test_step(xml)
    test_sweep(sim)
    lift, slip = test_grasp(sim)
    ok = lift > 0.06 and slip < 0.003
    print("RESULT:", "grasp held" if ok else "GRASP FAILED")
