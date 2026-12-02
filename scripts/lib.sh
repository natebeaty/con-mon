# Shared settings for scripts/*.sh (sourced, not run)

HOST=nbopal                                       # opal3.opalstack.com, see ~/.ssh/config
REMOTE_PATH=/home/natebeaty/apps/con-mon/conmon   # git checkout; uwsgi start/stop scripts live one dir up
VENV=/home/natebeaty/apps/con-mon/env             # used by ../start, uwsgi.ini and the cron jobs
BRANCH=master
SITE_URL=https://con-mon.com/

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Restart uwsgi via the Opalstack app's stop/start scripts. `uwsgi --stop` returns
# before the old processes let go of the port, and a start in that window dies with
# "bind(): Address already in use" (took the site down for 30s on 2026-12-02), so
# wait for them to exit, and retry start until uwsgi is actually running.
restart_remote() {
	ssh "$HOST" bash -s -- "$REMOTE_PATH" <<'REMOTE'
	cd "$1"
	running() { pgrep -u "$(whoami)" -f 'con-mon/env/bin/[u]wsgi --ini' >/dev/null; }
	../stop >/dev/null 2>&1 || true
	for _ in $(seq 40); do running || break; sleep 0.5; done
	running && { echo "✗ old uwsgi still running after 20s" >&2; exit 1; }
	for _ in 1 2 3; do
		../start >/dev/null 2>&1 || true
		sleep 2
		running && { echo "  uwsgi started"; exit 0; }
	done
	echo "✗ uwsgi didn't start, see ~/logs/apps/con-mon/uwsgi.log" >&2
	exit 1
REMOTE
}

# Poll the site until it answers 200 (uwsgi takes a moment to come up)
smoke_check() {
	local code
	for _ in 1 2 3 4 5 6 7 8 9 10; do
		code=$(curl -s -o /dev/null -w '%{http_code}' "$SITE_URL" || true)
		if [ "$code" = 200 ]; then
			echo "✓ $SITE_URL is up"
			return 0
		fi
		sleep 1
	done
	echo "✗ $SITE_URL answered $code after restart" >&2
	return 1
}
