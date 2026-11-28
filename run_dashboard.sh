#!/usr/bin/env bash
# Launch the NexArm web dashboard (stdlib HTTP, one arm job at a time).
# Linux/macOS counterpart of run_dashboard.bat|exec "$PY" web/server.py --host 127.0.0.1 --port 8000 "$@".
# Pass machine settings straight through, e.g.:
#   ./run_dashboard.sh --follower-port /dev/ttyUSB0 --leader-port /dev/ttyUSB1 --front-cam 2 --wrist-cam 0
# Then open http://127.0.0.1:8000
# Needs the `nexarm` conda env; override its location with CONDA_ROOT.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0" 2>/dev/null || echo "$0")")"

find_python() {
  # 1) a venv for this clone (no conda needed), then a shared one, then an active one
  for cand in "$PWD/.venv/bin/python" "$HOME/venvs/nexarm/bin/python" \
              "${VIRTUAL_ENV:-/nonexistent}/bin/python"; do
    [ -x "$cand" ] && { printf '%s' "$cand"; return 0; }
  done
  # 2) a conda env named nexarm
  for cand in "${CONDA_ROOT:-$HOME/miniconda3}/envs/nexarm/bin/python" \
              "$HOME/anaconda3/envs/nexarm/bin/python" \
              "$HOME/miniforge3/envs/nexarm/bin/python"; do
    [ -x "$cand" ] && { printf '%s' "$cand"; return 0; }
  done
  if command -v conda >/dev/null 2>&1; then
    p="$(conda run -n nexarm python -c 'import sys; print(sys.executable)' 2>/dev/null | tail -1)"
    [ -x "${p:-}" ] && { printf '%s' "$p"; return 0; }
  fi
  return 1
}

PY="$(find_python || true)"
if [ -z "${PY:-}" ]; then
  echo "No nexarm python found. Create one of:" >&2
  echo "  python3 -m venv .venv && .venv/bin/pip install -e \".[nexarm,training]\"   # no conda needed" >&2
  echo "  conda create -n nexarm python=3.12                        # set CONDA_ROOT if not ~/miniconda3" >&2
  echo "Details: hermes/SETUP-UBUNTU.md" >&2
  exit 1
fi
exec "$PY" web/server.py --host 127.0.0.1 --port 8000 "$@"