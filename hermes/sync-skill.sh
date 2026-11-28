#!/usr/bin/env bash
# Copy the LIVE nexarm skill on this machine back into the repo, so skill edits
# travel with the code. Linux/macOS counterpart of hermes/sync-skill.bat.
# Review with `git diff -- hermes`, then commit and push.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"                 # .../hermes
repo="$(cd "$here/.." && pwd)"
src="${HERMES_HOME:-$HOME/.hermes}/skills/embedded/nexarm"
dst="$here/skills/embedded/nexarm"

if [ ! -f "$src/SKILL.md" ]; then
  echo "No live nexarm skill at $src" >&2
  echo "Install it first:" >&2
  echo "  mkdir -p \"$(dirname "$src")\" && cp -r \\"$here/skills/embedded/nexarm\\" \"$(dirname "$src")/\"" >&2
  exit 1
fi
mkdir -p "$dst"
rsync -a --delete --exclude __pycache__ --exclude '*.pyc' "$src/" "$dst/" 2>/dev/null \
  || { rm -rf "$dst"; cp -r "$src" "$dst"; rm -rf "$dst/__pycache__"; }
echo "Repo copy refreshed from $src"
echo "Review with:  git -C \\"$repo\\" diff -- hermes"
