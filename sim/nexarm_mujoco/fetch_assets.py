"""Download Hiwonder's NexArm URDF and meshes (about 31 MB) into vendor/ and meshes/.

    python fetch_assets.py

They are fetched instead of committed because Hiwonder/NexArm carries no licence
file, and the STLs are large binaries. Pinned to one commit so the model that
build_model.py produces is reproducible.
"""

import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "0eb4fb8d806454fa1ff753f6a5ad305c63acceb4"
DESC = "src/simulations/nexarm_description"
RAW = f"https://raw.githubusercontent.com/Hiwonder/NexArm/{COMMIT}/{DESC}"
LFS = f"https://media.githubusercontent.com/media/Hiwonder/NexArm/{COMMIT}/{DESC}"
LINKS = [
    "base_link", "link1", "link2", "link3", "link4", "link5", "camera_link",
    "gripper_link", "gripper_base_link", "right_jaw_link", "left_jaw_link",
]  # fmt: skip


def fetch(url: str, dst: Path) -> None:
    if dst.exists() and dst.stat().st_size > 0:
        print(f"  have {dst.relative_to(HERE)}")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=120) as r:  # noqa: S310  # nosec B310 - fixed https URL
        data = r.read()
    if data.startswith(b"version https://git-lfs"):
        raise SystemExit(f"{url} returned a Git LFS pointer, not the file")
    dst.write_bytes(data)
    print(f"  got  {dst.relative_to(HERE)} ({len(data) / 1e6:.2f} MB)")


if __name__ == "__main__":
    fetch(f"{RAW}/urdf/nexarm.urdf", HERE / "vendor" / "nexarm.urdf")
    for link in LINKS:
        fetch(f"{LFS}/meshes/{link}.STL", HERE / "meshes" / f"{link}.STL")
    print("done; now run: python build_model.py")
