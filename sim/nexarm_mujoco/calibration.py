"""Single source of truth for every NexArm constant used by the sim.

Each value is tagged with where it comes from:
  [vendor]   read from Hiwonder source (file named in the comment)
  [derived]  computed from vendor numbers plus a stated assumption
  [assumed]  a guess -- measure on your arm and replace it

  [kit]      measured on this kit's real arm (file named in the comment)

Files referenced:
  bus     = this repo: src/lerobot/motors/nexarm/nexarm.py and
            src/lerobot/robots/nexarm_follower/config_nexarm_follower.py
  kit     = this repo: examples/nexarm/gripper.py
  ros     = Hiwonder/NexArm  src/driver/servo_controller/config/servo_controller.yaml
  qt      = Hiwonder/NexArm  software/nexarm-ros-software/nexarm_qt/ui/{servo_tab,arm_3d_widget}.py
  urdf    = Hiwonder/NexArm  src/simulations/nexarm_description/urdf/nexarm.urdf
  product = hiwonder.com NexArm spec table
"""

import math
from dataclasses import dataclass

# ---------------------------------------------------------------- encoder
ENCODER_COUNTS = 4096  # [vendor] bus: 12-bit, 0..4095
# [derived] 12-bit encoder over one full turn (HX-30HM is sold as a 360 deg
# magnetic-encoder servo). Vendor sources DISAGREE, see README "Open conflicts":
#   ros yaml : 626.8 / 591.5 / 624.6 / 586.9 for joints 1-4
#   qt/firmware: 240 deg span (977.8) for joints 1, 5, 6; 360 deg for 2-4
COUNTS_PER_RAD = ENCODER_COUNTS / (2 * math.pi)  # 651.9


@dataclass(frozen=True)
class Joint:
    name: str  # key used by the LeRobot driver ("<name>.pos")  [vendor] bus
    mj_joint: str  # joint name in the URDF / MJCF                  [vendor] urdf
    center: int  # encoder count at URDF zero                     [vendor] ros `init`
    sign: int  # +1: counts increase with URDF angle            [vendor] ros min/max order
    count_lo: int  # usable count range                             [vendor] qt SERVO_RANGES
    count_hi: int
    counts_per_rad: float = COUNTS_PER_RAD
    torque: float = 6.0  # N*m, see SERVO_TORQUE_NM
    armature: float = 0.01  # kg*m^2 reflected rotor+gearbox inertia [assumed]
    damping: float = 0.15  # N*m*s/rad                              [assumed]
    frictionloss: float = 0.08  # N*m                                    [assumed]


# [vendor] product page: "65 kg.cm" servos = 6.37 N*m stall. The follower plugin
# README names the servo HX-30HM, which retails as 30 kg.cm (2.94 N*m). Conflict
# is unresolved; 6.0 is used because 2.94 cannot hold the published 500 g payload
# at full reach (see verify.py static-torque printout).
SERVO_TORQUE_NM = 6.0

# Centres are Hiwonder's nominal values. This kit's leader/follower pair needs
# HORN_OFFSET (bus) of -858 / +100 / +1070 counts on elbow_flex / wrist_flex /
# wrist_roll, so at least one arm's horns are not at nominal. Check the
# follower's centres for those three joints before trusting sim poses.
ARM_JOINTS = [
    Joint("shoulder_pan", "joint1", 2048, +1, 341, 3755, armature=0.02),
    Joint("shoulder_lift", "joint2", 2048, -1, 1195, 2901, armature=0.02),
    Joint("elbow_flex", "joint3", 1198, -1, 1024, 3072, armature=0.015),
    Joint("wrist_flex", "joint4", 1200, +1, 683, 3413, armature=0.008),
    # ros yaml has no ticks_per_rad for joint5 and qt gives the opposite sign;
    # sign here follows ros (min < max => not flipped).
    Joint("wrist_roll", "joint5", 2048, +1, 1024, 3072, armature=0.004, damping=0.05, frictionloss=0.04),
]
# The URDF gives every revolute joint the same +/-2.09 rad limit. That is a
# placeholder: the vendor count ranges above put wrist_flex at +3.39 rad and
# shoulder_pan at +/-2.62 rad, and top-down grasps need wrist_flex > 2.09.
# Limits therefore come from the count ranges, not the URDF.

# ---------------------------------------------------------------- gripper
GRIPPER_NAME = "gripper"
GRIPPER_COUNT_OPEN = 1195  # [kit] "1195 = open, higher = more closed"
GRIPPER_COUNT_CLOSED = 2780  # [kit] jaws met with nothing between them
GRIPPER_COUNT_MAX = 2833  # [vendor] bus: upper clamp of the leader mapping
# [derived] URDF zero pose has the finger pads 50.8 mm apart (inner faces at
# y = -/+0.0254 in the STLs), so each jaw needs 25.4 mm to touch. Cross-check:
# 1585 counts = 2.43 rad on a ~10 mm pinion (gripper_base_link is 20.4 mm
# across) = 24 mm. A caliper reading of the real max opening replaces this.
JAW_STROKE_M = 0.0254  # per jaw, open -> pads touching
JAW_FORCE_N = 30.0  # [assumed] pinch force cap per jaw

# ---------------------------------------------------------------- motion profile
MOTION_SPEED = 2000  # [vendor] NexArmFollowerConfig.motion_speed, counts/s
MOTION_ACC = 100  # [vendor] NexArmFollowerConfig.motion_acc, register units
# [derived] register addresses 41/42/46 match the Feetech STS map, where one
# acc unit = 100 counts/s^2. Unit is not confirmed for the HX-30HM.
ACC_UNIT_COUNTS_PER_S2 = 100.0
SERVO_LAG_S = 0.03  # [assumed] first-order lag, fit to a step
# torque = KP*(target - q) - KD*qd + KI*integral, as multiples of joint torque
KP_PER_TORQUE = 10.0  # [assumed/tuned]
KI_PER_TORQUE = 2.0
KD_PER_TORQUE = 0.05

# ---------------------------------------------------------------- mass
PRODUCT_MASS_KG = 1.3  # [vendor] product page, follower arm
URDF_MASS_KG = 0.4037  # [vendor] urdf sum; equals mesh volume x 1000 kg/m^3,
#   i.e. SolidWorks default density, not real masses
MASS_SCALE = PRODUCT_MASS_KG / URDF_MASS_KG  # [derived] uniform scale; distribution is [assumed]

# ---------------------------------------------------------------- cameras
CAM_W, CAM_H, CAM_FPS = 640, 480, 30  # [vendor] follower README
CAM_FOVY_DEG = 55.0  # [assumed] measure your lenses
# [derived] the camera_link mesh is a bar on link4 with a vertical front face,
# so the lens points straight along the forearm. The URDF models the ROS kit's
# camera; if your LeRobot kit mounts a different wrist camera, change this and
# the camera pos in build_model.py.
WRIST_CAM_TILT_DEG = 0.0


def joint_limits_rad(j: Joint) -> tuple[float, float]:
    """Vendor count range mapped to radians about the URDF zero pose."""
    a = j.sign * (j.count_lo - j.center) / j.counts_per_rad
    b = j.sign * (j.count_hi - j.center) / j.counts_per_rad
    return min(a, b), max(a, b)


def counts_to_rad(j: Joint, counts: float) -> float:
    return j.sign * (counts - j.center) / j.counts_per_rad


def rad_to_counts(j: Joint, rad: float) -> float:
    return j.center + j.sign * rad * j.counts_per_rad


def gripper_counts_to_jaw(counts: float) -> float:
    """Gripper encoder counts -> per-jaw travel in metres (0 = open)."""
    f = (GRIPPER_COUNT_OPEN - counts) / (GRIPPER_COUNT_OPEN - GRIPPER_COUNT_CLOSED)
    return min(max(f, 0.0), 1.0) * JAW_STROKE_M


def jaw_to_gripper_counts(jaw_m: float) -> float:
    f = min(max(jaw_m / JAW_STROKE_M, 0.0), 1.0)
    return GRIPPER_COUNT_OPEN - f * (GRIPPER_COUNT_OPEN - GRIPPER_COUNT_CLOSED)
