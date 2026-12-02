Con-Mon
=======

![con-mon](https://raw.githubusercontent.com/natebeaty/con-mon/master/static/img/con-mon.png)

Flask app to help frazzled cartoonists keep track of the myriad of conventions in a year.

<https://con-mon.com/>

## Local dev

Copy `config.py.example` to `config.py` and fill it in, then:

```bash
scripts/db-sync.sh   # pull the production db into db/app.db (local copy kept in wrk/db/)
scripts/dev.sh       # dev server at http://127.0.0.1:5001 (sets up .venv with uv on first run)
```

Admin is at `/admin/`. Cron jobs run as `python cronjobs.py social`.

## Deploying

Work goes straight to `master`.

```bash
scripts/release.sh            # push master, then deploy
scripts/deploy.sh             # deploy what's already pushed: pull on server, pip install if
                              # requirements.txt changed (or --install), restart uwsgi, check site
scripts/migrate.sh            # apply alembic migrations locally
scripts/migrate.sh --production   # ...on the server (confirms, backs up the db first)
scripts/server-venv.sh        # rebuild the server venv on a newer python (old one kept)
```

Server settings (host, paths) are in `scripts/lib.sh`. Migrations are never run by deploys; new
ones are flagged after a pull. New migration: `.venv/bin/alembic revision -m "add column foo"`.
