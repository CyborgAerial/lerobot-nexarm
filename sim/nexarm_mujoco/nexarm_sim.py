"""Simulated NexArm follower with the same observation/action keys as the real
LeRobot driver (lerobot_robot_nexarm_follower.NexArmFollower):

    obs    = {"shoulder_pan.pos": counts, ..., "gripper.pos": counts, "front": HxWx3, "wrist": HxWx3}
    action = {"shoulder_pan.pos": counts, ..., "gripper.pos": counts}

Positions are raw encoder counts (0..4095), exactly what the driver reads and
writes, so a policy or dataset moves between sim and robot without rescaling.

Each joint is driven by a servo model, not an ideal position actuator:
    goal counts -> trapezoid (speed + acceleration limit) -> first-order lag -> PID torque
"""

from __future__ import annotations

import os
from pathlib import Path

if not os.environ.get("DISPLAY"):  # headless: render offscreen on the GPU
    os.environ.setdefault("MUJOCO_GL", "egl")

import calibration as cal
import mujoco
import numpy as np

HERE = Path(__file__).resolve().parent
NAMES = [j.name for j in cal.ARM_JOINTS] + [cal.GRIPPER_NAME]


class NexArmSim:
    def __init__(
        self,
        xml: str | Path | mujoco.MjModel = HERE / "scene.xml",
        fps: int = cal.CAM_FPS,
        cameras: tuple[str, ...] = ("front", "wrist"),
        width: int = cal.CAM_W,
        height: int = cal.CAM_H,
        motion_speed: int = cal.MOTION_SPEED,
        motion_acc: int = cal.MOTION_ACC,
        ideal_servos: bool = False,
    ):
        self.model = xml if isinstance(xml, mujoco.MjModel) else mujoco.MjModel.from_xml_path(str(xml))
        self.data = mujoco.MjData(self.model)
        self.fps = fps
        self.dt = self.model.opt.timestep
        self.substeps = round(1.0 / (fps * self.dt))
        self.cameras = cameras
        self.renderer = mujoco.Renderer(self.model, height, width) if cameras else None
        self.ideal = ideal_servos  # skip shaper + lag (for comparison only)

        m = self.model
        self.qadr = np.array([m.joint(j.mj_joint).qposadr[0] for j in cal.ARM_JOINTS])
        self.vadr = np.array([m.joint(j.mj_joint).dofadr[0] for j in cal.ARM_JOINTS])
        self.act = np.array([m.actuator(j.name).id for j in cal.ARM_JOINTS])
        self.jaw_q = np.array([m.joint("right_jaw_joint").qposadr[0], m.joint("left_jaw_joint").qposadr[0]])
        self.jaw_act = np.array([m.actuator("jaw_right").id, m.actuator("jaw_left").id])
        self.tau_max = np.array([j.torque for j in cal.ARM_JOINTS])
        self.kp, self.ki, self.kd = (
            g * self.tau_max for g in (cal.KP_PER_TORQUE, cal.KI_PER_TORQUE, cal.KD_PER_TORQUE)
        )
        self.lim = np.array([cal.joint_limits_rad(j) for j in cal.ARM_JOINTS])
        self.vmax = float(motion_speed)  # counts/s
        self.amax = float(motion_acc) * cal.ACC_UNIT_COUNTS_PER_S2  # counts/s^2
        self.reset()

    # ------------------------------------------------------------------ state
    def reset(self, counts: dict[str, float] | None = None) -> dict:
        """Reset to the URDF zero pose (arm standing, gripper open) or to given counts."""
        mujoco.mj_resetData(self.model, self.data)
        start = np.array([j.center for j in cal.ARM_JOINTS] + [cal.GRIPPER_COUNT_OPEN], float)
        if counts:
            for i, n in enumerate(NAMES):
                start[i] = counts.get(f"{n}.pos", start[i])
        q = np.array([cal.counts_to_rad(j, c) for j, c in zip(cal.ARM_JOINTS, start[:5], strict=True)])
        self.data.qpos[self.qadr] = np.clip(q, self.lim[:, 0], self.lim[:, 1])
        jaw = cal.gripper_counts_to_jaw(start[5])
        self.data.qpos[self.jaw_q] = [jaw, -jaw]
        self.goal = start.copy()  # commanded counts
        self.ref = start.copy()  # trapezoid output
        self.ref_v = np.zeros(6)
        self.lag = start.copy()  # after first-order lag
        self.integ = np.zeros(5)  # integral term, N*m
        mujoco.mj_forward(self.model, self.data)
        return self.get_observation()

    def joint_counts(self) -> np.ndarray:
        """Encoder reading for the 6 channels, as (unrounded) counts."""
        arm = [
            cal.rad_to_counts(j, q) for j, q in zip(cal.ARM_JOINTS, self.data.qpos[self.qadr], strict=True)
        ]
        jaw = (self.data.qpos[self.jaw_q[0]] - self.data.qpos[self.jaw_q[1]]) / 2
        return np.array(arm + [cal.jaw_to_gripper_counts(jaw)])

    def get_observation(self) -> dict:
        counts = np.clip(np.round(self.joint_counts()), 0, cal.ENCODER_COUNTS - 1)
        obs = {f"{n}.pos": float(c) for n, c in zip(NAMES, counts, strict=True)}
        for cam in self.cameras:
            self.renderer.update_scene(self.data, camera=cam)
            obs[cam] = self.renderer.render().copy()
        return obs

    # ------------------------------------------------------------------ control
    def send_action(self, action: dict[str, float]) -> dict[str, float]:
        """Set goal counts (clamped like the driver) and advance one frame (1/fps)."""
        for i, n in enumerate(NAMES):
            if f"{n}.pos" in action:
                self.goal[i] = min(max(int(round(float(action[f"{n}.pos"]))), 0), cal.ENCODER_COUNTS - 1)
        for _ in range(self.substeps):
            self._servo_tick()
            mujoco.mj_step(self.model, self.data)
        return {f"{n}.pos": float(g) for n, g in zip(NAMES, self.goal, strict=True)}

    def _servo_tick(self) -> None:
        dt = self.dt
        if self.ideal:
            self.lag[:] = self.goal
        else:
            # trapezoid: accelerate toward the goal, capped by top speed and by the
            # braking curve sqrt(2*a*err) so it stops on the goal without overshoot
            err = self.goal - self.ref
            v_des = np.sign(err) * np.minimum(self.vmax, np.sqrt(2 * self.amax * np.abs(err)))
            self.ref_v += np.clip(v_des - self.ref_v, -self.amax * dt, self.amax * dt)
            step = self.ref_v * dt
            done = np.abs(step) >= np.abs(err)
            self.ref = np.where(done, self.goal, self.ref + step)
            self.ref_v = np.where(done, 0.0, self.ref_v)
            # first-order lag of the servo's internal loop
            self.lag += (self.ref - self.lag) * (dt / cal.SERVO_LAG_S)

        q = self.data.qpos[self.qadr]
        qd = self.data.qvel[self.vadr]
        target = np.array(
            [cal.counts_to_rad(j, c) for j, c in zip(cal.ARM_JOINTS, self.lag[:5], strict=True)]
        )
        e = np.clip(target, self.lim[:, 0], self.lim[:, 1]) - q
        self.integ = np.clip(self.integ + self.ki * e * dt, -0.5 * self.tau_max, 0.5 * self.tau_max)
        tau = self.kp * e - self.kd * qd + self.integ  # D on measured velocity only
        self.data.ctrl[self.act] = np.clip(tau, -self.tau_max, self.tau_max)

        jaw = cal.gripper_counts_to_jaw(self.lag[5])
        self.data.ctrl[self.jaw_act] = [jaw, -jaw]

    def close(self) -> None:
        if self.renderer is not None:
            self.renderer.close()


if __name__ == "__main__":
    sim = NexArmSim()
    obs = sim.reset()
    print({k: (v if not hasattr(v, "shape") else v.shape) for k, v in obs.items()})
