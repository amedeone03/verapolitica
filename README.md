# VeraPolitica

An evidence-first civic-tech platform for structured, verifiable, and accessible
Italian political information.

VeraPolitica collects official and public sources, keeps raw evidence, and
publishes only reviewed records. Politicians do not edit their own public
profiles. Automation and optional AI can prepare drafts; they never become
public truth by themselves.

<!-- Screenshot placeholder: add a public citizen-archive image here (for example docs/images/public-profile.png) once a cleared screenshot of /app/ is available. Do not use admin or editorial UI. -->

## At a glance

| | Current, verified figure | Source |
| --- | --- | --- |
| Territorial reference | 20 regions, 7,894 current municipalities | ISTAT workbook in [territorial-sources.md](docs/territorial-sources.md) (state through 21 February 2026) |
| Ask VeraPolitica evaluation | 54 synthetic cases (deterministic baseline 54/54); 45 real-corpus cases | [ask_verapolitica_evaluation.md](docs/ask_verapolitica_evaluation.md) |
| Schema | Alembic head `l0c8e5f49a67` (civic follows) | [database-and-migrations.md](docs/database-and-migrations.md) |
| Release | PRE-VPS release candidate — backend is production-oriented; first VPS is not live | [production_deployment.md](docs/production_deployment.md) |

These numbers describe documented reference data, an engineering benchmark, and
release status. They are not a claim about live production coverage or model accuracy.

## Implemented features (M0–M8)

| Milestone | What shipped |
| --- | --- |
| **M0** | Evidence pipeline foundations, public/admin API contracts, SQLite demos |
| **M1–M2** | Official collectors (Senato, Camera, Governo), matching, drafts, human review |
| **M3** | Promise tracking, evidence-backed assessments, scoring methodology |
| **M4** | Territorial data (ISTAT / DAIT), public search, civic referendums & glossary |
| **M5** | Redazione console (`/redazione`), four-eyes / admin publish rules |
| **M6** | Ask VeraPolitica + Spiegami (retrieval-first; optional LLM wording) |
| **M7** | AI Newsroom Scout → Writer → Auditor — **draft-only** as «Assistente AI» |
| **M7.1** | Scout relevance ranking, Writer prompt v2, one corrective retry |
| **M8** | Civic account follows + authenticated `/feed/following` |
| **Infra** | PostgreSQL + Alembic, Docker Compose (dev + production-like), Caddy/HTTPS target, backups |

### Public product surface

- **Political profiles** — Published identity, career, positions, and citations from official sources.
- **Official-source ingestion** — Senato, Camera, Governo, ISTAT, and DAIT collectors feed one source-independent pipeline.
- **Promise tracking** — Explicit pledges are stored separately from legislative proposals and shown with a public status.
- **Evidence-backed assessments** — Published verdicts cite official excerpts; they are not LLM-authored public truth.
- **Ask VeraPolitica** — Retrieval-first answers over published data, with a deterministic fallback.
- **Spiegami questa promessa** — Read-only explanation of an already published pledge assessment.
- **Human editorial review** — Drafts, identity uncertainty, and publications require an explicit human decision.
- **AI Newsroom (manual)** — Operator CLI drafts pending news posts; never auto-publishes.
- **Civic follows** — Signed-in citizens can follow politicians / topics and read `/feed/following`.
- **Municipal and regional data** — ISTAT territories and current office-holder feeds, without inventing politicians from names.
- **Public search** — One read-only search across published politicians, proposals, territories, and civic records.
- **Production infrastructure** — PostgreSQL, Docker Compose, Alembic migrations, Caddy/HTTPS target, and backups.

## Architecture

Deterministic processing is the main path. AI is optional and sits beside it.

```mermaid
flowchart TD
  A[Official / public sources] --> B[Collectors / ingestion]
  B --> C[Normalization and validation]
  C --> D[Draft / editorial layer]
  D --> E[Human review]
  E --> F[Published structured data]
  F --> G[Public API / web app]
  F --> H[Ask / Spiegami / Search / Feed]
  I[AI Newsroom CLI] --> D
  J[Optional LLM wording] --> H
```

Where optional AI may assist:

- extraction of unstructured official documents into **reviewable drafts only**
- synthesis of Ask / Spiegami answers from **already published** facts
- Scout → Writer → Auditor newsroom drafts credited to **Assistente AI** (pending only)
- never auto-publication of politician profiles, pledges, assessments, or news

Raw responses are stored. Meaningful changes are detected with canonical hashes.
Unsafe identity matches become review cases instead of guessed links.
Details: [architecture.md](docs/architecture.md), [data-model.md](docs/data-model.md).

### Data integrity and editorial model

- **Raw sources are preserved.** Ingested payloads stay on disk with hashes.
- **Published records carry evidence.** Visible facts point back to official citations.
- **Draft and published are separate.** Pending, rejected, and unpublished material never appear on the public API or `/app/`.
- **Humans approve publication.** Ingestion, matching, and AI can create drafts. Only an explicit review action publishes.
- **Identity is not guessed.** Ambiguous cases go to editorial review.
- **Politicians do not self-edit** the public archive.
- **Verdicts are not autonomously published by an LLM.** See [scoring-methodology.md](docs/scoring-methodology.md).

## Technology stack

| Area | Current stack |
| --- | --- |
| Backend | Python 3.14 (CI), FastAPI, SQLAlchemy, Pydantic, Alembic |
| Database | SQLite for tests and local demos; PostgreSQL 16 for Docker/production |
| Frontend | Vanilla HTML, CSS, and JavaScript (`frontend/app/`, `frontend/redazione/`) |
| Infrastructure | Docker, Docker Compose, GitHub Actions, Caddy as the first-VPS HTTPS proxy |
| Testing | pytest; optional PostgreSQL integration tests (`pytest -m postgres`) |
| Optional AI | Configurable LLM provider (`openai`, `ollama`, `gemini`; off by default); tests use a fake provider |

Redis, vector indexes, frontend frameworks, and a live public cloud staging
environment are not part of the current stack.

## Project structure

```text
backend/          FastAPI app, domain services, collectors, scoring, AI newsroom
frontend/         Public citizen UI (`app/`), redazione console, local demo UI
scripts/          Ingestion, demo, review, backup, AI newsroom, and operator CLIs
tests/            pytest suite (API, pipeline, scoring, UI, e2e, AI newsroom)
docs/             Architecture, API, scoring, security, deploy, and product docs
evaluation/       Versioned gold sets for Ask and extraction
alembic/          Production PostgreSQL migrations
data/fixtures/    Committed fixtures (including AI newsroom Writer JSON)
compose.dev.yaml  Everyday local Docker (PostgreSQL published on 5432)
compose.yaml      Production-like stack (requires filled .env.production)
```

## Local development

Choose **one** path:

| Goal | Path |
| --- | --- |
| Collaborator onboarding, no local Python | [Docker quick-start](#docker-quick-start-macos-and-windows) |
| Fullest local presentation (profiles, pledges, Ask) | [Unified demo](#unified-demo-setup) |
| Native API work / scripts / pytest | [Native Python](#native-python-installation) |

### Docker quick-start (macOS and Windows)

No Bash and no local Python venv required. From the repository root:

```bash
docker compose -f compose.dev.yaml up --build
```

PowerShell (same command):

```powershell
docker compose -f compose.dev.yaml up --build
```

| What | URL |
| --- | --- |
| Citizen app | http://127.0.0.1:8000/app/ |
| Redazione | http://127.0.0.1:8000/redazione/ |
| Health (liveness) | http://127.0.0.1:8000/health/live |
| API docs (dev) | http://127.0.0.1:8000/docs |

Demo redazione members appear on the sign-in page when demo UI is enabled.
Details and IDE Postgres settings: [docs/local_docker.md](docs/local_docker.md).

Do **not** use bare `docker compose up --build` for onboarding: that starts
`compose.yaml` and needs a filled `.env.production`.

### Native Python installation

**macOS / Linux** (verified on this repository’s development machine):

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
pip install -r backend/requirements.txt
```

**Windows PowerShell** (documented from `scripts/run_demo.cmd`; not re-run in
this M7.2 pass on a Windows host):

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
pip install -r backend\requirements.txt
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Copy `.env.example` → `.env` for local overrides. Do not commit secrets.

Start the API against the default SQLite file (after dependencies are installed):

```bash
# macOS / Linux
source .venv/bin/activate
export PYTHONPATH=.
python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
$env:PYTHONPATH = "."
python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

### Unified demo setup

Recommended when you want the fullest local presentation without production data.

**macOS / Linux** (verified):

```bash
source .venv/bin/activate
python -m scripts.prepare_unified_demo --seed-from-ceo
./scripts/run_unified_demo.sh
```

The launcher reads gitignored `.env.unified-demo` and serves
`data/unified_demo/verapolitica.db`. It does **not** rebuild data on each start.

| What | URL |
| --- | --- |
| Citizen app | http://127.0.0.1:8000/app/ |
| Redazione | http://127.0.0.1:8000/redazione/ |
| Example profile | http://127.0.0.1:8000/app/?politician=206 |
| Health | http://127.0.0.1:8000/health/live |

A smaller synthetic demo is enough for the publication boundary:

```bash
./scripts/run_demo.sh
```

**Windows:** use `scripts\run_demo.cmd` (creates `.venv` if missing, builds
demo SQLite, starts uvicorn). There is no `run_unified_demo.cmd`; for the
unified dataset on Windows, run the `prepare_unified_demo` module and uvicorn
manually after activating `.venv` (see Native Python above). Presenter notes:
[demo.md](docs/demo.md).

### Database migrations

| Environment | Database | Schema strategy |
| --- | --- | --- |
| Tests / local demos | SQLite | `metadata.create_all` (Alembic not required day-to-day) |
| Docker / production | PostgreSQL | Alembic only — app never auto-migrates on startup |

Current head (verified): `l0c8e5f49a67`.

```bash
# Against a PostgreSQL URL (Docker compose migrate service also runs this)
export VERAPOLITICA_DATABASE_URL=postgresql+psycopg://verapolitica:verapolitica@127.0.0.1:5432/verapolitica
python -m alembic upgrade head
python -m alembic current
python -m alembic heads
```

Full guidance: [database-and-migrations.md](docs/database-and-migrations.md).

### AI provider configuration

Production can run with the LLM provider **disabled**. Ask still answers from
published rows via the deterministic path.

| Setting | Purpose |
| --- | --- |
| `VERAPOLITICA_LLM_PROVIDER` | `openai`, `ollama`, `gemini`, or blank (off) |
| `VERAPOLITICA_LLM_MODEL` | Model id (e.g. `gemini-2.5-flash`, local Ollama tag) |
| `VERAPOLITICA_LLM_API_KEY` | Required for openai / gemini |
| `VERAPOLITICA_OLLAMA_BASE_URL` | Default `http://127.0.0.1:11434` |
| `VERAPOLITICA_LLM_TIMEOUT_SECONDS` | Settings default 180; **Ask/newsroom completer caps at 45s** |

Examples in `.env.example`. See [ask_verapolitica.md](docs/ask_verapolitica.md)
and [ai_explain_pledge.md](docs/ai_explain_pledge.md).

### AI Newsroom invocation

Manual Scout → Writer → Auditor. Creates a **pending** editorial draft as
author «Assistente AI». Never publishes. Never schedules itself.

```bash
export PYTHONPATH=.

# Deterministic local run (no live LLM) — verified
python -m scripts.run_ai_newsroom_draft \
  --topic "liste di attesa" \
  --fake-response data/fixtures/ai_newsroom/writer_ok.json \
  --dry-run

# Persist a pending draft (non-production; still needs human publish)
python -m scripts.run_ai_newsroom_draft \
  --topic "liste di attesa" \
  --fake-response data/fixtures/ai_newsroom/writer_ok.json
```

Live LLM: omit `--fake-response` and configure `VERAPOLITICA_LLM_*`.
`--fake-response` cannot persist drafts when `VERAPOLITICA_ENV=production`.

Details: [ai_newsroom_drafting.md](docs/ai_newsroom_drafting.md).

### Editorial workflow (Redazione)

1. Sign in at `/redazione/` with a member token (`VERAPOLITICA_REDAZIONE_MEMBERS`).
2. Local demos without config offer **Redattore**, **Verificatore**, and
   **Caporedattore** demo members (Caporedattore is admin).
3. Authors save drafts → items wait in **Da fare** / **Da verificare**.
4. A second person (or a named admin via `VERAPOLITICA_REDAZIONE_ADMINS`) publishes
   or rejects with a note. Authors cannot approve their own work.
5. AI Newsroom drafts appear as **Assistente AI** and follow the same gates.

Guide: [redazione.md](docs/redazione.md), [bachin-guida-pratica.md](docs/bachin-guida-pratica.md).

## Testing and quality

```bash
# Full regression (verified in M7.2)
python -m pytest -q
```

GitHub Actions (Backend CI) runs that suite, `compileall`, Alembic upgrade
checks, a PostgreSQL job, and a Docker image build on `main` and pull requests.

Optional local PostgreSQL tests (requires a reachable Postgres):

```bash
pytest -q -m postgres
```

The suite uses temporary SQLite databases, mocked HTTP, and fixtures. It does
not call live Senato, Camera, or Governo endpoints. Publication-boundary,
admin-auth, AI newsroom, and e2e review tests are included. See [security.md](docs/security.md).

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| **PostgreSQL port 5432 already in use** | Another Postgres (Homebrew, Postgres.app, or an old compose stack) owns the port. Stop it, or `docker compose -f compose.dev.yaml down` then retry. Confirm with `lsof -i :5432` (macOS/Linux) or `Get-NetTCPConnection -LocalPort 5432` (PowerShell). |
| **Virtual environment not activated** | macOS/Linux: `source .venv/bin/activate`. Windows PowerShell: `.\.venv\Scripts\Activate.ps1`. Prompts should show `(.venv)`. Scripts under `scripts/*.sh` call `.venv/bin/python` directly and still need the venv created first. |
| **Wrong database selected** | Demo scripts set `VERAPOLITICA_DATABASE_URL` to SQLite under `data/demo/` or `data/unified_demo/`. Docker uses Compose Postgres. Mixing them looks like “empty” data. Check the env var and `/health/ready`. Do not point production compose at SQLite. |
| **Missing LLM configuration** | Blank `VERAPOLITICA_LLM_PROVIDER` is valid: Ask uses the deterministic path. Live wording / live newsroom Writer need provider + model (+ API key for openai/gemini). |
| **Ollama timeouts** | `completer_from_settings` caps HTTP timeout at **45 seconds** even if `VERAPOLITICA_LLM_TIMEOUT_SECONDS=180`. Cold models or large prompts may fail; warm the model (`ollama run …`), use a smaller tag, or prefer `--fake-response` for newsroom dry-runs. |
| Port 8000 in use | Stop the other process or change the host mapping in `compose.dev.yaml`. |
| `migrate` fails on production secrets | You started `compose.yaml` without filled secrets — use `compose.dev.yaml` for local work. |
| PowerShell runs WSL for `*.sh` | Prefer Docker or `scripts\run_demo.cmd`; do not rely on Bash launchers under PowerShell. |
| Stale Docker schema | `docker compose -f compose.dev.yaml down -v` then `up --build`. |

More Docker cases: [local_docker.md](docs/local_docker.md).

## Production status

The repository is a **PRE-VPS release candidate**. The backend is built for a
containerized VPS (PostgreSQL, compose `db` → `migrate` → `web`, Caddy/HTTPS,
backups). The first VPS is not treated as live in this documentation.

- PostgreSQL is the production database; the app does not auto-migrate on startup.
- Scheduler and LLM provider stay off unless explicitly configured.
- `python -m scripts.prepare_demo` refuses `VERAPOLITICA_ENV=production`.

Deploy docs (not README snippets):

- [production_deployment.md](docs/production_deployment.md)
- [first_deploy_checklist.md](docs/first_deploy_checklist.md)
- [production-runbook.md](docs/production-runbook.md)
- [production_containers.md](docs/production_containers.md)
- [backup_and_restore.md](docs/backup_and_restore.md)
- [release-checklist.md](docs/release-checklist.md)

## Future roadmap

Near-term product and ops direction (not commitments):

- First VPS go-live and day-2 operations hardening
- Richer civic personalization on top of M8 follows (notifications remain internal-only)
- Continued official-source coverage and historical archive depth
- Operator UX for AI Newsroom (still human-gated; no autonomous publish)
- Evaluation expansion for Ask and newsroom audit quality

Explicitly out of scope for the current platform: vector RAG, web crawling for
news, politician self-service editing, and autonomous LLM verdicts.

## Further documentation

| Topic | Document |
| --- | --- |
| Architecture | [docs/architecture.md](docs/architecture.md) |
| Data model | [docs/data-model.md](docs/data-model.md) |
| Public / admin API | [docs/api-contract.md](docs/api-contract.md) |
| API contracts (Milestone 0) | [docs/api_contracts.md](docs/api_contracts.md) |
| Search | [docs/search.md](docs/search.md) |
| Scoring and pledges | [docs/scoring-methodology.md](docs/scoring-methodology.md) |
| Redazione console | [docs/redazione.md](docs/redazione.md) |
| AI Newsroom | [docs/ai_newsroom_drafting.md](docs/ai_newsroom_drafting.md) |
| Civic features / follows | [docs/civic-features.md](docs/civic-features.md) |
| Local Docker (macOS / Windows) | [docs/local_docker.md](docs/local_docker.md) |
| Historical MVP note | [docs/mvp-scope.md](docs/mvp-scope.md) |
| Territorial sources | [docs/territorial-sources.md](docs/territorial-sources.md) |
| Scheduled jobs | [docs/scheduled-jobs.md](docs/scheduled-jobs.md) |
| Database and migrations | [docs/database-and-migrations.md](docs/database-and-migrations.md) |
| Configuration | [docs/production_configuration.md](docs/production_configuration.md) |
| Security | [docs/security.md](docs/security.md), [docs/production_security.md](docs/production_security.md) |

Operator CLIs for ingestion, bootstrap, drafts, and review remain in `scripts/`
and the documents above. They are not required to understand or run the public demo.

## Command verification (M7.2)

| Command / check | Status |
| --- | --- |
| `python -m alembic heads` → `l0c8e5f49a67` | Verified (macOS) |
| `python -m scripts.run_ai_newsroom_draft --help` | Verified (macOS) |
| `docker compose version` | Verified (macOS; Compose v5.x present) |
| `python -m pytest -q` | Verified in this M7.2 pass (see report) |
| `docker compose -f compose.dev.yaml up --build` | Documented; not re-executed end-to-end in M7.2 |
| Windows PowerShell venv / `run_demo.cmd` | Documented from scripts; **not executed** on a Windows host in M7.2 |
| Live Ollama / Gemini newsroom Writer | Not required for M7.2; use `--fake-response` for deterministic checks |
