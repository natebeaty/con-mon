# Shared settings for scripts/*.sh (sourced, not run)

HOST=nbopal                                       # opal3.opalstack.com, see ~/.ssh/config
REMOTE_PATH=/home/natebeaty/apps/con-mon/conmon   # git checkout; uwsgi start/stop scripts live one dir up
VENV=/home/natebeaty/apps/con-mon/env             # used by ../start, uwsgi.ini and the cron jobs
BRANCH=master
SITE_URL=https://con-mon.com/

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Restart uwsgi via the Opalstack app's stop/start scripts. The sleep matters: start
# right after stop has failed to bind before.
RESTART_CMD="cd '$REMOTE_PATH' && { ../stop >/dev/null 2>&1 || true; } && sleep 1 && ../start"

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
