"""Vendor URDF -> corrected MuJoCo model (nexarm.xml + scene.xml).

    python fetch_assets.py   # once: downloads Hiwonder's URDF + meshes
    python build_model.py

What it changes relative to the vendor URDF (see calibration.py for provenance):
  * masses and inertias scaled so the arm weighs the published 1.3 kg
  * joint limits taken from the vendor servo count ranges
  * armature / damping / frictionloss added to every joint
  * jaw joints given real travel (vendor: lower == upper == 0)
  * pinion joint (gripper_base_joint) welded -- cosmetic, it is hidden in the housing
  * meshes made visual-only; box colliders added (no arm self-collision)
  * torque motors for the 5 arm joints, position actuators for the 2 jaws
  * wrist + front cameras, pinch site, floor, test cube
"""

import math
import re
import tempfile
import xml.etree.ElementTree as ET  # nosec B405 - only parses XML that MuJoCo just wrote
from pathlib import Path

import calibration as cal
import mujoco
import numpy as np
import trimesh

HERE = Path(__file__).resolve().parent
URDF = HERE / "vendor" / "nexarm.urdf"
MESHES = HERE / "meshes"

LINK_RGBA = {
    "base_link": "0.12 0.12 0.13 1",
    "link1": "0.12 0.12 0.13 1",
    "link2": "0.80 0.81 0.84 1",
    "link3": "0.80 0.81 0.84 1",
    "link4": "0.12 0.12 0.13 1",
    "camera_link": "0.20 0.20 0.22 1",
    "link5": "0.12 0.12 0.13 1",
    "gripper_link": "0.12 0.12 0.13 1",
    "gripper_base_link": "0.5 0.5 0.5 1",
    "right_jaw_link": "0.85 0.45 0.10 1",
    "left_jaw_link": "0.85 0.45 0.10 1",
}
# links that get one bounding-box collider (jaws get a pad instead)
BOX_LINKS = ["base_link", "link1", "link2", "link3", "link4", "camera_link", "gripper_link"]
FINGER_X_MIN = 0.012  # jaw-local x beyond which the mesh is finger, not rack


def fmt(v):
    return " ".join(f"{x:.6g}" for x in np.atleast_1d(v))


def raw_mjcf() -> ET.Element:
    """Compile the URDF with MuJoCo and return the dumped MJCF tree."""
    src = URDF.read_text(encoding="utf-8-sig")
    src = re.sub(r"package://[^/]+/meshes/", "", src)
    head = (
        f'<mujoco><compiler meshdir="{MESHES}" angle="radian" '
        f'fusestatic="false" discardvisual="true"/></mujoco>\n'
    )
    src = re.sub(r"(<robot[^>]*>)", r"\1\n" + head, src, count=1)
    with tempfile.TemporaryDirectory() as d:
        u, x = Path(d) / "nexarm.urdf", Path(d) / "raw.xml"
        u.write_text(src)
        mujoco.mj_saveLastXML(str(x), mujoco.MjModel.from_xml_path(str(u)))
        return ET.parse(x).getroot()  # nosec B314 - file written by mj_saveLastXML above


def box_from_bounds(lo, hi, shrink=0.0):
    lo, hi = np.asarray(lo), np.asarray(hi)
    return (lo + hi) / 2, (hi - lo) / 2 - shrink


def build() -> None:
    if not URDF.exists() or not (MESHES / "base_link.STL").exists():
        raise SystemExit("URDF/meshes missing: run `python fetch_assets.py` first")
    root = raw_mjcf()
    root.set("model", "nexarm")
    comp = root.find("compiler")
    comp.attrib.clear()
    comp.attrib.update(angle="radian", meshdir="meshes", autolimits="true")
    ET.SubElement(root, "option", timestep="0.002", integrator="implicitfast")

    default = ET.Element("default")
    root.insert(2, default)
    d = ET.SubElement(default, "default", {"class": "visual"})
    ET.SubElement(d, "geom", type="mesh", contype="0", conaffinity="0", group="2", mass="0")
    d = ET.SubElement(default, "default", {"class": "collision"})  # arm vs world only
    ET.SubElement(
        d, "geom", type="box", contype="2", conaffinity="1", group="3", rgba="0.2 0.6 1 0.25", mass="0"
    )
    d = ET.SubElement(default, "default", {"class": "pad"})
    ET.SubElement(
        d,
        "geom",
        type="box",
        contype="4",
        conaffinity="1",
        group="3",
        rgba="1 0.3 0.3 0.4",
        mass="0",
        condim="4",
        friction="2 0.05 0.001",
        solref="0.002 1",
        solimp="0.95 0.99 0.001",
    )

    by_mj = {j.mj_joint: j for j in cal.ARM_JOINTS}
    pad_local = {}
    for body in root.iter("body"):
        name = body.get("name")
        inert = body.find("inertial")
        inert.set("mass", f"{float(inert.get('mass')) * cal.MASS_SCALE:.6g}")
        inert.set("diaginertia", fmt(np.array(inert.get("diaginertia").split(), float) * cal.MASS_SCALE))

        g = body.find("geom")
        g.attrib.pop("type", None)
        g.set("class", "visual")
        g.set("rgba", LINK_RGBA[name])
        g.set("name", f"{name}_visual")

        # mesh vertices are expressed in the link frame (URDF visual origin is 0)
        verts = trimesh.load(MESHES / f"{name}.STL").vertices
        if name in BOX_LINKS:
            pos, size = box_from_bounds(verts.min(0), verts.max(0), shrink=0.001)
            ET.SubElement(
                body,
                "geom",
                {"class": "collision", "name": f"{name}_col", "pos": fmt(pos), "size": fmt(size)},
            )
        if name.endswith("_jaw_link"):
            finger = verts[verts[:, 0] > FINGER_X_MIN + 0.008]
            pos, size = box_from_bounds(finger.min(0), finger.max(0))
            ET.SubElement(
                body, "geom", {"class": "pad", "name": f"{name[:-5]}_pad", "pos": fmt(pos), "size": fmt(size)}
            )
            pad_local[name] = (pos, size)

        j = body.find("joint")
        if j is None:
            continue
        jn = j.get("name")
        j.attrib.pop("actuatorfrcrange", None)
        j.attrib.pop("limited", None)
        if jn in by_mj:
            spec = by_mj[jn]
            lo, hi = cal.joint_limits_rad(spec)
            j.set("range", f"{lo:.4f} {hi:.4f}")
            j.set("armature", str(spec.armature))
            j.set("damping", str(spec.damping))
            j.set("frictionloss", str(spec.frictionloss))
        elif jn == "gripper_base_joint":
            body.remove(j)  # weld the hidden pinion
        elif jn == "right_jaw_joint":  # sits at -y, closes toward +y
            j.set("range", f"0 {cal.JAW_STROKE_M}")
            j.attrib.update(armature="0.002", damping="8", frictionloss="0.5")
        elif jn == "left_jaw_joint":  # sits at +y, closes toward -y
            j.set("range", f"{-cal.JAW_STROKE_M} 0")
            j.attrib.update(armature="0.002", damping="8", frictionloss="0.5")

    # ---- sites and cameras
    grip = next(b for b in root.iter("body") if b.get("name") == "gripper_link")
    rpos, rsize = pad_local["right_jaw_link"]
    rjaw = next(b for b in grip if b.get("name") == "right_jaw_link")
    pinch = np.array(rjaw.get("pos").split(), float) + rpos
    pinch[1] = 0.0  # midway between the pads
    ET.SubElement(grip, "site", name="pinch", pos=fmt(pinch), size="0.004", rgba="0 1 0 0.6", group="4")

    cam_body = next(b for b in root.iter("body") if b.get("name") == "camera_link")
    cv = trimesh.load(MESHES / "camera_link.STL").vertices
    t = math.radians(cal.WRIST_CAM_TILT_DEG)
    ET.SubElement(
        cam_body,
        "camera",
        name="wrist",
        pos=fmt(
            [
                cv[:, 0].max() + 0.001,
                (cv[:, 1].min() + cv[:, 1].max()) / 2,
                (cv[:, 2].min() + cv[:, 2].max()) / 2,
            ]
        ),
        xyaxes=fmt([0, -1, 0, math.sin(t), 0, math.cos(t)]),
        fovy=str(cal.CAM_FOVY_DEG),
    )

    # ---- actuators
    act = ET.SubElement(root, "actuator")
    for spec in cal.ARM_JOINTS:
        ET.SubElement(
            act, "motor", name=spec.name, joint=spec.mj_joint, ctrlrange=f"{-spec.torque} {spec.torque}"
        )
    ET.SubElement(
        act,
        "position",
        name="jaw_right",
        joint="right_jaw_joint",
        kp="1500",
        kv="5",
        ctrlrange=f"0 {cal.JAW_STROKE_M}",
        forcerange=f"{-cal.JAW_FORCE_N} {cal.JAW_FORCE_N}",
    )
    ET.SubElement(
        act,
        "position",
        name="jaw_left",
        joint="left_jaw_joint",
        kp="1500",
        kv="5",
        ctrlrange=f"{-cal.JAW_STROKE_M} 0",
        forcerange=f"{-cal.JAW_FORCE_N} {cal.JAW_FORCE_N}",
    )

    ET.indent(root, "  ")
    (HERE / "nexarm.xml").write_text(
        "<!-- Generated by build_model.py from the Hiwonder NexArm URDF. Do not hand-edit;\n"
        "     change calibration.py and rebuild. Provenance of every number: calibration.py -->\n"
        + ET.tostring(root, encoding="unicode")
        + "\n"
    )

    (HERE / "scene.xml").write_text(SCENE)
    m = mujoco.MjModel.from_xml_path(str(HERE / "scene.xml"))
    arm_mass = sum(m.body_mass[i] for i in range(m.nbody) if m.body(i).name != "cube")
    print(
        f"built nexarm.xml + scene.xml: nbody={m.nbody} njnt={m.njnt} nu={m.nu} "
        f"arm mass={arm_mass:.3f} kg (target {cal.PRODUCT_MASS_KG})"
    )
    for i in range(m.njnt):
        if m.jnt_limited[i]:
            print(f"  {m.joint(i).name:16} range {m.jnt_range[i][0]:+.4f} .. {m.jnt_range[i][1]:+.4f}")


SCENE = f"""<!-- Test scene: NexArm on a table plane with one 30 mm cube and a front camera.
     Front camera pose and both fields of view are assumed; match them to your real cameras. -->
<mujoco model="nexarm_scene">
  <include file="nexarm.xml"/>
  <statistic center="0.15 0 0.15" extent="0.6"/>
  <visual>
    <global offwidth="1280" offheight="960"/>
    <headlight ambient="0.35 0.35 0.35" diffuse="0.5 0.5 0.5" specular="0 0 0"/>
  </visual>
  <asset>
    <texture name="grid" type="2d" builtin="checker" rgb1="0.82 0.80 0.76" rgb2="0.74 0.72 0.68"
             width="256" height="256"/>
    <material name="table" texture="grid" texrepeat="8 8" reflectance="0.05"/>
  </asset>
  <worldbody>
    <light pos="0.2 0 1.2" dir="0 0 -1" diffuse="0.6 0.6 0.6"/>
    <geom name="table" type="plane" size="1 1 0.05" material="table" contype="1" conaffinity="1"
          friction="1 0.05 0.001"/>
    <camera name="front" pos="0.62 0 0.36" xyaxes="0 1 0 -0.5 0 0.866" fovy="{cal.CAM_FOVY_DEG}"/>
    <body name="cube" pos="0.24 0 0.015">
      <freejoint name="cube"/>
      <geom name="cube" type="box" size="0.015 0.015 0.015" mass="0.03" rgba="0.85 0.15 0.15 1"
            contype="1" conaffinity="7" condim="4" friction="2 0.05 0.001"
            solref="0.002 1" solimp="0.95 0.99 0.001"/>
    </body>
  </worldbody>
</mujoco>
"""

if __name__ == "__main__":
    build()
