#!/usr/bin/env bash
# Apply pending alembic migrations.
#
#   scripts/migrate.sh                # local db/app.db
#   scripts/migrate.sh --production   # server db (asks to confirm, backs up the db first)
#
# New migration: .venv/bin/alembic revision -m "add column foo", edit it, run locally.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
cd "$ROOT"

case "${1:-}" in
	"")
		.venv/bin/alembic upgrade head
		.venv/bin/alembic current
		;;
	--production)
		echo "Pending on production:"
		ssh "$HOST" "cd '$REMOTE_PATH' && '$VENV/bin/alembic' history -r current:head 2>/dev/null | grep -v '(current)' || true"
		read -rp "Back up db/app.db and run 'alembic upgrade head' on PRODUCTION? Type 'yes': " confirm
		[ "$confirm" = yes ] || { echo "Aborted."; exit 1; }
		stamp=$(date +%Y%m%d-%H%M%S)
		ssh "$HOST" "cd '$REMOTE_PATH' && cp -p db/app.db db/app.db.bak-$stamp && '$VENV/bin/alembic' upgrade head && '$VENV/bin/alembic' current"
		echo "✓ Migrated (backup: $REMOTE_PATH/db/app.db.bak-$stamp)"
		;;
	*)
		echo "Usage: $0 [--production]" >&2
		exit 1
		;;
esac
