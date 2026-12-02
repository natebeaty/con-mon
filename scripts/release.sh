#!/usr/bin/env bash
# Release: push master, then deploy it (scripts/deploy.sh). Refuses to run from
# another branch or with uncommitted changes to tracked files, so what ships is
# exactly what's committed.
#
# Usage: scripts/release.sh [--install]
set -euo pipefail
source "$(dirname "$0")/lib.sh"
cd "$ROOT"

if [ "$(git branch --show-current)" != "$BRANCH" ]; then
	echo "Not on $BRANCH" >&2
	exit 1
fi
if ! git diff --quiet || ! git diff --cached --quiet; then
	echo "Uncommitted changes -- commit or stash first:" >&2
	git status --short --untracked-files=no >&2
	exit 1
fi

git push origin "$BRANCH"
bash "$(dirname "$0")/deploy.sh" "$@"
