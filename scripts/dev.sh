#!/usr/bin/env bash
# Local dev server with reload, at http://127.0.0.1:5001 (5000 is taken by macOS
# AirPlay). Sets up .venv with uv on first run. uWSGI is skipped locally since
# flask's dev server stands in for it.
#
# Usage: scripts/dev.sh [port]
set -euo pipefail
source "$(dirname "$0")/lib.sh"
cd "$ROOT"

if [ ! -x .venv/bin/flask ]; then
	echo "→ Setting up .venv"
	[ -d .venv ] || uv venv -q
	VIRTUAL_ENV="$ROOT/.venv" uv pip install -q -r <(grep -v '^uWSGI' requirements.txt)
fi
[ -f config.py ] || { echo "Missing config.py -- copy config.py.example and fill it in" >&2; exit 1; }

exec .venv/bin/flask --app app run --port "${1:-5001}" --debug
