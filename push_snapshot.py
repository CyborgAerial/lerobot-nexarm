#!/usr/bin/env python
"""Push the current working state of this clone to the private GitHub mirror.

The public full-history fork lives at CyborgAerial/lerobot-nexarm and takes
ordinary git pushes. This script is for the *private* mirror
(CyborgAerial/lerobot-nexarm-snapshot), which cannot receive this clone's real
history: upstream tracks ~899 test fixtures under tests/artifacts/** through Git
LFS and GitHub's pre-receive hook rejects any push referencing LFS objects the
remote does not already have (they are large and were never downloaded here).
So this snapshots the working tree as a single commit without those fixture
files and pushes that instead.

    python push_snapshot.py              # snapshot + push
    python push_snapshot.py --dry-run    # build the snapshot, push nothing
    python push_snapshot.py -m "note"    # add a line to the commit message

Each snapshot is a standalone commit, so the push is forced (--force-with-lease)
and the remote branch always mirrors the latest working state. Your working
tree, index and HEAD are left exactly as they were.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent
REMOTE = "mine"
BRANCH = "main"
URL = "https://github.com/CyborgAerial/lerobot-nexarm-snapshot"

# Files matched by the LFS filters in .gitattributes — never included in a snapshot.
LFS_PATTERNS = [
    re.compile(r"\.(mp4|stl|bag|arrow|memmap|safetensors)$", re.I),
    re.compile(r"^tests/artifacts/cameras/.*\.png$", re.I),
]


def git(*args: str, check: bool = True, quiet: bool = True) -> str:
    p = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    if check and p.returncode:
        sys.stderr.write((p.stdout or "") + (p.stderr or ""))
        raise SystemExit(f"git {' '.join(args)} failed with {p.returncode}")
    # git writes ref/progress lines to stderr — keep them when the caller wants detail
    return ((p.stdout or "") + (p.stderr or "")).strip() if not quiet else (p.stdout or "").strip()


def is_lfs_path(path: str) -> bool:
    return any(rx.search(path) for rx in LFS_PATTERNS)


def main() -> int:
    ap = argparse.ArgumentParser(description="Snapshot the working tree to the private repo")
    ap.add_argument("--dry-run", action="store_true", help="build the commit, push nothing")
    ap.add_argument("-m", "--message", default="", help="extra line for the commit message")
    ap.add_argument("--remote", default=REMOTE)
    args = ap.parse_args()

    head_before = git("rev-parse", "HEAD")
    staged_before = git("diff", "--cached", "--name-only")

    # 1. stage everything so the tree reflects the working directory, not HEAD
    git("add", "-A")
    dirty = bool(git("diff", "--cached", "--name-only") or git("status", "--short"))
    try:
        paths = [p for p in git("ls-files").splitlines() if is_lfs_path(p)]
        for p in paths:
            git("rm", "--cached", "-q", "--ignore-unmatch", p)
        tree = git("write-tree")
    finally:
        # 2. hand the repo back exactly as we found it, whatever happened
        git("reset", "-q", "--mixed", "HEAD")
        if staged_before:
            git("add", "--", *staged_before.splitlines())

    msg = [
        "Working state of the NexArm rig (snapshot)",
        "",
        f"Snapshot of the working tree taken {_dt.datetime.now():%Y-%m-%d %H:%M}.",
    ]
    if args.message:
        msg += ["", args.message]
    msg += [
        "",
        f"Omits {len(paths)} upstream Git LFS fixture file(s) under tests/artifacts/** — "
        "GitHub refuses a push referencing LFS objects the remote does not already have.",
    ]
    commit = git("commit-tree", tree, "-m", "\n".join(msg))

    print(f"snapshot commit : {commit}")
    print(f"files in tree   : {git('ls-tree', '-r', '--name-only', tree).count(chr(10)) + 1}")
    print(f"lfs files held back: {len(paths)}")
    print(f"working tree    : {'had uncommitted changes' if dirty else 'clean'}"
          f" (HEAD still {head_before[:8]})")

    git("fetch", "-q", args.remote, check=False)
    cmd = ["push", "--force-with-lease"] + (["--dry-run"] if args.dry_run else [])
    out = git(*cmd, args.remote, f"{commit}:refs/heads/{BRANCH}", check=False, quiet=False)
    print(out or "(no output)")

    if args.dry_run:
        print("\n--dry-run: nothing was pushed")
        return 0

    remote_sha = git("ls-remote", "--heads", args.remote, f"refs/heads/{BRANCH}")
    ok = remote_sha.split("\t")[0] == commit if remote_sha else False
    print(f"\nverified remote {BRANCH} = {remote_sha.split(chr(9))[0] if remote_sha else '(none)'}")
    print(f"{'done' if ok else 'MISMATCH — check the push output above'}: {URL}/commit/{commit}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
