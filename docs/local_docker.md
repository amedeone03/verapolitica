# Local Docker (macOS and Windows)

Cross-platform way to run VeraPolitica with Docker only — no Bash, no local
Python venv, and no production secrets.

Use this for collaborator onboarding and smoke tests. For the production-like
stack (strict secrets, `VERAPOLITICA_ENV=production`), see
[production_containers.md](production_containers.md).

## Requirements

- Docker Desktop (macOS or Windows) with the Compose plugin
- Free port `8000` on localhost

Check:

```bash
docker compose version
```

PowerShell:

```powershell
docker compose version
```

## Start (recommended)

From the repository root:

**macOS / Linux**

```bash
docker compose -f compose.dev.yaml up --build
```

**Windows PowerShell**

```powershell
docker compose -f compose.dev.yaml up --build
```

No `.env` copy is required. `compose.dev.yaml` sets `VERAPOLITICA_ENV=development`
and local-only admin/session values that production Settings reject on purpose.

Optional overrides: copy `.env.docker.example` to `.env.docker` (gitignored).

```bash
cp .env.docker.example .env.docker
```

```powershell
Copy-Item .env.docker.example .env.docker
```

Stop with `Ctrl+C`, or in another terminal:

```bash
docker compose -f compose.dev.yaml down
```

```powershell
docker compose -f compose.dev.yaml down
```

Reset the Postgres volume (wipes local Docker DB data):

```bash
docker compose -f compose.dev.yaml down -v
```

```powershell
docker compose -f compose.dev.yaml down -v
```

## What starts

| Service | Role |
| --- | --- |
| `db` | PostgreSQL 16 on `127.0.0.1:5432` |
| `migrate` | `alembic upgrade head`, then exits |
| `seed` | publishes one welcome feed post (idempotent), then exits |
| `web` | FastAPI / gunicorn on `127.0.0.1:8000` |

After a fresh start, `/app/` shows the seeded welcome post. Demo redazione
members are available because the stack runs in development with demo UI on.
Full unified-demo politicians still use the non-Docker path in the README
(`prepare_unified_demo` + `run_unified_demo.sh`).

### Postgres from IntelliJ / DataGrip

| Field | Value |
| --- | --- |
| Host | `localhost` |
| Port | `5432` |
| User | `verapolitica` |
| Password | `verapolitica` |
| Database | `verapolitica` |
| Auth | Username & password (not “No auth”) |

Only while `compose.dev.yaml` is running. Production-like `compose.yaml` still
does **not** publish `5432`.

## URLs

| What | URL |
| --- | --- |
| Citizen app | http://127.0.0.1:8000/app/ |
| Redazione (editorial) | http://127.0.0.1:8000/redazione/ |
| Health (liveness) | http://127.0.0.1:8000/health/live |
| Health (readiness) | http://127.0.0.1:8000/health/ready |
| API docs (dev only) | http://127.0.0.1:8000/docs |

Redazione demo sign-in tokens (development only): see
[redazione.md](redazione.md) — Redattore / Verificatore / Caporedattore demo.

Admin API bearer (local Docker default):

`local-docker-dev-admin-key-24c`

## Environment variables

Defaults live in `compose.dev.yaml`. Important ones:

| Variable | Local Docker default | Notes |
| --- | --- | --- |
| `VERAPOLITICA_ENV` | `development` | Must stay non-production for this stack |
| `VERAPOLITICA_ADMIN_API_KEY` | `local-docker-dev-admin-key-24c` | Local only |
| `VERAPOLITICA_SESSION_SECRET` | `local-docker-dev-session-secret-32chars!!` | Local only |
| `VERAPOLITICA_ENABLE_DEMO_UI` | `true` | Enables demo redazione members |
| `VERAPOLITICA_DATABASE_URL` | Compose service `db` | Set by compose; do not point at SQLite here |
| `POSTGRES_*` | `verapolitica` | Compose DB credentials only |

Do not commit `.env.docker`. Do not reuse these secrets on a VPS.

## Do not confuse with production compose

| Goal | Command |
| --- | --- |
| Everyday local Docker | `docker compose -f compose.dev.yaml up --build` |
| Production-like local / VPS prep | Copy `.env.production.example` → `.env.production`, fill **24+** admin key and **32+** session secret, then `./scripts/run_production_compose.sh up --build` |

Plain `docker compose up --build` (no `-f`) uses `compose.yaml`, which loads
`.env.production` with `VERAPOLITICA_ENV=production`. If that file is a bare
copy of the example, `migrate` fails with:

```text
production requires VERAPOLITICA_ADMIN_API_KEY of at least 24 characters;
production requires VERAPOLITICA_SESSION_SECRET of at least 32 characters
```

That is expected. Use `compose.dev.yaml` for collaborator machines, or finish
filling `.env.production` for the production-like stack.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| PowerShell runs WSL for `*.sh` | Do not use the shell demos; use `docker compose -f compose.dev.yaml up --build` |
| `migrate` fails on production secrets | You started `compose.yaml` without filled secrets — switch to `compose.dev.yaml` |
| Port 8000 in use | Stop the other process, or change the host port mapping in `compose.dev.yaml` |
| Stale schema / odd DB state | `docker compose -f compose.dev.yaml down -v` then `up --build` again |
| `env_file: .env.docker` warnings | Harmless when the optional file is missing (Compose `required: false`) |
| `Directory '/app/frontend/demo' does not exist` | Fixed in current `main`: that folder is not in the image; `/app` and `/redazione` still start. Pull latest and rebuild |
| Feed still empty after pull | `docker compose -f compose.dev.yaml down -v` then `up --build` (old volume predated seed) |
| IDE: connection refused on 5432 | Pull latest (port is published on `compose.dev.yaml`); use user/password `verapolitica` |
| Need full demo politicians | Use the Python unified demo on a machine with a venv (README) |
| Host Postgres already on 5432 | Stop the host service or the other compose stack before `up`; see README troubleshooting |
| Mixing SQLite demo URL with Docker | Compose sets Postgres; do not export a SQLite `VERAPOLITICA_DATABASE_URL` into the `web` container |

## Security note

`compose.dev.yaml` intentionally weakens nothing in production validation.
Production still refuses short keys, demo redazione tokens, relative raw
storage, and `VERAPOLITICA_ENABLE_DEMO_UI=true`. Keep using
`.env.production` + `compose.yaml` for deploy rehearsal.
