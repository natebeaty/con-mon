#!/usr/bin/env bash
# Deploy: pull master on the server, pip install if requirements.txt changed in the
# pull (or with --install), restart uwsgi, and check the site answers.
#
# Doesn't push -- scripts/release.sh pushes master and then runs this.
# Never runs migrations: if the pull brought new alembic versions it says so, and
# you apply them as a separate step with scripts/migrate.sh --production.
#
# Usage: scripts/deploy.sh [--install]
set -euo pipefail
source "$(dirname "$0")/lib.sh"

install=
for arg in "$@"; do
	case "$arg" in
		--install) install=1 ;;
		*) echo "Usage: $0 [--install]" >&2; exit 1 ;;
	esac
done

echo "→ Deploying '$BRANCH' to $HOST:$REMOTE_PATH"
ssh "$HOST" bash -s -- "$REMOTE_PATH" "$VENV" "$BRANCH" "$install" <<'REMOTE'
set -euo pipefail
cd "$1"; venv=$2; branch=$3; install=${4:-}  # ssh drops empty args

before=$(git rev-parse HEAD)
git pull -q --ff-only origin "$branch"
after=$(git rev-parse HEAD)
if [ "$before" = "$after" ]; then
	echo "  already at $(git log --oneline -1)"
else
	git log --oneline "$before..$after" | sed 's/^/  /'
fi

if [ -n "$install" ] || ! git diff --quiet "$before" "$after" -- requirements.txt; then
	echo "→ Installing requirements"
	"$venv/bin/pip" install -q -r requirements.txt
fi

if ! git diff --quiet "$before" "$after" -- alembic/versions; then
	echo "⚠ New alembic migrations came down -- apply with: scripts/migrate.sh --production"
fi
REMOTE

echo "→ Restarting uwsgi"
restart_remote
smoke_check
echo "✓ Deployed"
