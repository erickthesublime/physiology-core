#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
# Serialize launcher sessions; the lock remains held by the server process.
exec 9>anatomy/.launch.lock
flock -n 9 || { echo "Another physiology launcher is active." >&2; exit 1; }
command -v python >/dev/null || { echo "Missing python. On Arch: sudo pacman -S --needed python" >&2; exit 1; }
python anatomy/geometry.py activate
if [[ ! -f anatomy/generated/manifest.json || ! -f anatomy/generated/right_upper_limb.glb ]]; then
  echo "Anatomical assets missing. Run bash anatomy/fetch.sh first." >&2; exit 1
fi
for cmd in python npm node; do command -v "$cmd" >/dev/null || { echo "Missing $cmd. On Arch: sudo pacman -S --needed python nodejs npm" >&2; exit 1; }; done
[[ -x .venv/bin/python ]] || python -m venv .venv
if [[ ! -f .venv/.physiology-deps || backend/requirements.txt -nt .venv/.physiology-deps ]]; then
  .venv/bin/python -m pip install -r backend/requirements.txt
  touch .venv/.physiology-deps
fi
if [[ ! -d frontend/node_modules || ! -f frontend/node_modules/.physiology-deps || frontend/package-lock.json -nt frontend/node_modules/.physiology-deps ]]; then
  (cd frontend && npm ci --no-audit --no-fund && touch node_modules/.physiology-deps)
fi
(cd frontend && npm run build)
echo "Physiology: http://127.0.0.1:8765 — Ctrl+C to stop"
exec .venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8765
