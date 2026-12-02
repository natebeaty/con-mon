#!/usr/bin/env bash
# Pull the production sqlite db down into db/app.db. The current local copy is
# kept in wrk/db/ first. Uses sqlite's online .backup on the server when sqlite3
# is installed there (a consistent copy even mid-write), else a plain copy.
#
# Usage: scripts/db-sync.sh
set -euo pipefail
source "$(dirname "$0")/lib.sh"
cd "$ROOT"

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT

echo "→ Fetching db from $HOST"
ssh "$HOST" "cd '$REMOTE_PATH' && if command -v sqlite3 >/dev/null 2>&1; then t=\$(mktemp) && sqlite3 db/app.db \".backup '\$t'\" && cat \"\$t\" && rm -f \"\$t\"; else cat db/app.db; fi" > "$tmp"

if [ "$(sqlite3 "$tmp" 'pragma integrity_check')" != ok ]; then
	echo "✗ Downloaded db failed integrity check, local db untouched" >&2
	exit 1
fi

if [ -f db/app.db ]; then
	mkdir -p wrk/db
	backup="wrk/db/app.db.$(date +%Y%m%d-%H%M%S)"
	cp -p db/app.db "$backup"
	echo "  local copy saved to $backup"
fi
mv "$tmp" db/app.db
trap - EXIT
echo "✓ db/app.db updated ($(sqlite3 db/app.db 'select count(*) from condate') condates, latest $(sqlite3 db/app.db 'select max(start_date) from condate'))"
