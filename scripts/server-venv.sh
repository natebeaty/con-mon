#!/usr/bin/env bash
# Rebuild the server's virtualenv from scratch on a given (or the newest available)
# python, install requirements.txt, check the app imports, and restart.
#
# First needed Dec 2026: the security updates require python 3.11+ (dnspython 2.9).
#
# The old venv is moved aside to .venv-old-<stamp> rather than deleted, and put
# back automatically if the install or import check fails. (Venvs can't be built
# under one name and renamed -- console scripts like bin/uwsgi hardcode their
# path -- so the new one is built in place.) The running uwsgi keeps serving from
# the modules it already loaded until the restart at the end.
#
# Usage: scripts/server-venv.sh [python]   e.g. python3.13, or /usr/bin/python3.12
set -euo pipefail
source "$(dirname "$0")/lib.sh"

python=${1:-}

echo "→ Checking $HOST"
ssh "$HOST" bash -s -- "$REMOTE_PATH" "$VENV" "$python" <<'REMOTE'
set -euo pipefail
cd "$1"; venv=$2; python=${3:-}  # ssh drops empty args
if [ -z "$python" ]; then
	for v in 3.13 3.12 3.11; do
		if command -v "python$v" >/dev/null 2>&1; then python="python$v"; break; fi
	done
fi
echo "  current venv:  $venv ($("$venv/bin/python" --version 2>&1 || echo missing))"
echo "  new python:    ${python:-none found} ($("${python:-false}" --version 2>&1 || true))"
echo "  ../start runs: $(grep -Eo '[^ "'"'"']*(uwsgi|python)[^ "'"'"']*' ../start | head -3 | tr '\n' ' ')"
REMOTE

read -rp "Rebuild $VENV with that python and restart? Type 'yes': " confirm
[ "$confirm" = yes ] || { echo "Aborted."; exit 1; }

ssh "$HOST" bash -s -- "$REMOTE_PATH" "$VENV" "$python" <<'REMOTE'
set -euo pipefail
cd "$1"; venv=$2; python=${3:-}  # ssh drops empty args
if [ -z "$python" ]; then
	for v in 3.13 3.12 3.11; do
		if command -v "python$v" >/dev/null 2>&1; then python="python$v"; break; fi
	done
fi
[ -n "$python" ] || { echo "✗ No python 3.11+ found; pass one: scripts/server-venv.sh /path/to/python" >&2; exit 1; }

old="$venv-old-$(date +%Y%m%d-%H%M%S)"
mv "$venv" "$old"
restore() {
	echo "✗ Failed -- restoring the old venv" >&2
	rm -rf "$venv"
	mv "$old" "$venv"
}
trap restore ERR

echo "→ Creating $venv with $("$python" --version)"
"$python" -m venv "$venv"
"$venv/bin/pip" install -q --upgrade pip
echo "→ Installing requirements (uWSGI compiles, give it a minute)"
"$venv/bin/pip" install -q -r requirements.txt
echo "→ Import check"
"$venv/bin/python" -c "import app, cronjobs"
"$venv/bin/pip" check

trap - ERR
echo "✓ New venv ready; old one kept at $old"
REMOTE

echo "→ Restarting uwsgi"
restart_remote
smoke_check
