# API contracts (Milestone 0)

Shared FE/BE contracts for VeraPolitica. This document distinguishes **existing**
routes (implemented today) from **planned** routes (schemas + fixtures only).

Evidence-first boundary: public JSON never includes drafts, rejection notes,
admin review comments, raw-document IDs, storage paths, or unpublished rows.

Pydantic contract schemas (for fixtures / future wiring):
`backend/app/schemas/api_contracts.py`.

Synthetic FE fixtures (not production data):
`data/fixtures/api_contracts/` and other `data/fixtures/**` samples used in tests.
These files are for contract checks, FE mocks, and deterministic CI only.
They must never be loaded into a production database or approved through
redazione publication as citizen-facing truth.

Related longer-form docs: [api-contract.md](api-contract.md) (legacy deep dive),
[ask_verapolitica.md](ask_verapolitica.md), [civic-features.md](civic-features.md).

## Conventions

| Topic | Rule |
| --- | --- |
| Pagination | `offset` ≥ 0, `limit` 1–50 (unless noted), `has_more` boolean; optional `total` |
| Nulls | Absent optional relations use `null` or `[]`; never omit required keys in fixtures |
| Citations | `title` + `https` `url`; optional `excerpt` ≤ 600 chars |
| Errors | FastAPI-style `{ "detail": "..." }` or validation `{ "detail": [ ... ] }`; 404 for missing public ids; 401/403 for civic auth |
| IDs | Positive integers for internal public ids; topic identity is `slug` |
| Status | Planned routes must not be called in production clients until implemented |

## Existing endpoints (reuse)

### Feed

| Method | Path | Status |
| --- | --- | --- |
| GET | `/feed` | **existing** |
| GET | `/feed/posts/{post_id}` | **existing** |

Query: `scope` (`all`\|`national`\|`region`\|`province`\|`municipality`), `region`, `province`, `municipality`, `offset`, `limit`, `redazione`, `politicians`, `parties`, plus Milestone 3 filters `classification` (controlled news code) and `topic` (topic slug).

Response: `FeedPage` / `FeedItem` (`backend/app/schemas/feed.py`). Published content only. Editorial items may include `classification` and `topic_slugs` (null/`[]` when unclassified / unlinked). Classification/topic filters return matching editorial posts only; unclassified posts remain visible when those filters are omitted.

### Ask

| Method | Path | Status |
| --- | --- | --- |
| POST | `/ask` | **existing** |

Body: `{ "question": "...", "pledge_ids": [] }` (`AskRequest`).
Response: `AskResponse` — `answer`, `intent`, `entities`, `results`, `sources`, `generated_by_ai`, `fallback`, `prompt_version`, `model`.

Answers only over published data; works with LLM disabled (`fallback: true`).

### Ask side panel (Milestone 6 — frontend)

Citizen UI: collapsible right-side panel (desktop) / drawer (mobile) in
`frontend/app/ask-panel.js` + `ask-panel.css`. Reuses `POST /ask` only.
Session-local conversation is **display-only** and must never be sent as a
factual retrieval source. Citations and internal result links are escaped and
protocol-checked in the panel module.

### Proposals / pledges (parliamentary-adjacent today)

| Method | Path | Status |
| --- | --- | --- |
| GET | `/proposals` | **existing** |
| GET | `/proposals/{proposal_id}` | **existing** |

Published proposals only. Legislative/government acts also appear on `/acts` (same ids). Contract fixtures remain synthetic and must not be published.

### Civic profile

| Method | Path | Status |
| --- | --- | --- |
| GET | `/auth/me` | **existing** |
| PUT | `/auth/profile` | **existing** |
| POST | `/auth/register` \| `/login` \| `/logout` | **existing** |

Cookie session `vp_civic`. Contract schema `CivicProfileContract` documents the public profile bag (no secrets). `followed_topic_slugs` is persisted server-side (Milestone 8) via `civic_follows` and mirrored on `/auth/me` / `/auth/profile`.

### Civic follows (Milestone 8 — implemented)

| Method | Path | Status |
| --- | --- | --- |
| GET | `/auth/follows` | **existing** |
| PUT | `/auth/follows` | **existing** |
| DELETE | `/auth/follows/{target_type}/{target_key}` | **existing** |
| GET | `/feed/following` | **existing** |

`target_type` ∈ `politician` \| `party` \| `topic`.  
`target_key` is the stable public id (`politicians.id` / `political_parties.id` as digits, or topic `slug`).  
Auth cookie required. Ownership is always the session account (cross-user mutate → 404).  
Duplicate follow → 409. Unknown target → 404. Cap 24 per type.  
`GET /feed/following` returns published items matching **explicit follows only** (no zone, no recommendations). Public `GET /feed` is unchanged.

### Other existing public surfaces (summary)

`/politicians`, `/search`, `/regions`, `/municipalities`, `/territories`, `/archive/*`, `/parliament/*`, `/political-parties/*`, `/parliamentary-groups/*`, civic referendums/glossary — see [api-contract.md](api-contract.md). Admin and `/redazione/api/*` are **not** public contracts for the citizen FE.

## Topics / keyword-threads (Milestone 1 — implemented)

| Method | Path | Status |
| --- | --- | --- |
| GET | `/topics` | **existing** |
| GET | `/topics/{slug}` | **existing** |
| GET | `/topics/{slug}/timeline` | **existing** |

Responses: `TopicList`, `TopicDetail`, `TopicTimelinePage`.  
Published content only. Explicit `topic_*_links` establish relatedness; aliases never auto-link.  
`related_act_ids` / timeline `act_id` are published legislative/government `Proposal` ids (same ids as `GET /acts/{id}`).  
Timeline: newest `occurred_on` first, stable `key` dedupe, `offset`/`limit` pagination.  
404 with the app error envelope (`error.message` = `topic not found`) for unknown slugs; empty `items` when a topic has no published links.

## Parliamentary acts (Milestone 2 — implemented)

| Method | Path | Status |
| --- | --- | --- |
| GET | `/acts` | **existing** |
| GET | `/acts/{act_id}` | **existing** |

Responses: `ParliamentaryActList`, `ParliamentaryActDetail`.  
Published legislative/government proposals only (never `explicit_promise`, never unpublished drafts).  
Public `id` equals the underlying `Proposal.id` so topic timelines stay compatible.  
Chamber/stage/official identifiers come from the `parliamentary_acts` spine when present, otherwise from proposal source rows.
`ParliamentaryActDetail.linked_votes` lists votes verified by matching
`parliamentary_votes.act_official_identifier` (or `act_id`) to the act spine
official identifier; empty when the spine/votes are unavailable.
404 `error.message` = `act not found`.

### Milestone 2 release validation (outstanding)

Bounded live imports against official SPARQL were attempted during M2 verification
and **failed at the source** (graceful `CollectorError`, no DB writes):

| Source | Endpoint | Observed failure |
| --- | --- | --- |
| Senato DDL | `https://dati.senato.it/sparql` | HTTP 403 |
| Camera atti | `https://dati.camera.it/sparql` | HTTP 503 (maintenance) |
| Camera voti | `https://dati.camera.it/sparql` | HTTP 503 (maintenance) |

**Required before treating Camera/Senato parliamentary ingestion as release-ready:**
re-run bounded live imports when both endpoints answer SPARQL JSON successfully,
confirm non-zero observation counts, and confirm idempotent re-run (`unchanged` /
no duplicate `(source_id, official_identifier)` rows).

Retry (dev / staging only; does not publish):

```bash
cd /path/to/verapolitica
export PYTHONPATH=.
export DATABASE_URL='postgresql+psycopg://USER:PASS@HOST:5432/DB'   # non-prod
python scripts/run_parliamentary_ingestion.py senato
python scripts/run_parliamentary_ingestion.py camera
python scripts/run_parliamentary_ingestion.py camera-votes
```

Synthetic fixture JSON under `data/fixtures/proposals/` and `data/fixtures/votes/`
validates parsers/upserts in CI; it is not a substitute for the live retry above
and must not be approved into production publication.

## Trending topics (Milestone 4 — implemented)

| Method | Path | Status |
| --- | --- | --- |
| GET | `/topics/trending` | **existing** |

Response: `TrendingTopicsPage` (`items`, `window_days`, `generated_at`).
Query: `limit` 1–50 (default 20). Window is fixed at **7 calendar days** ending on the request day (`window_days: 7`).

### Ranking methodology

Score each topic from **distinct published timeline events** linked via explicit
`topic_*_links` (same published-only rules as `/topics/{slug}/timeline`):

| Event kind | Weight |
| --- | ---: |
| Parliamentary act status (`act`) | 3 |
| Pledge assessment update (`pledge_verdict`) | 2 |
| Editorial news (`news`) | 1 |

- Events are deduplicated by timeline `key` before scoring.
- `proposal_status` rows (non-act proposals) do not contribute.
- Drafts / unpublished posts and unpublished proposals never contribute.
- Events outside the inclusive window `[today − 6 days, today]` are ignored.
- Topics with score `0` (no recent weighted activity) are omitted.
- Sort: score descending, then `slug` ascending, then topic `id` ascending.
- Path `/topics/trending` is a static route registered before `/{slug}`.

### News classification on feed (Milestone 3 — implemented)

Primary classification uses CAP-aligned slug codes (`economia`, `sanita`, …) from
`NEWS_CLASSIFICATIONS`. Multiple keyword topics use existing `topics` +
`topic_editorial_post_links`. Editors set both on **pending** drafts via admin
`/editorial/posts` and redazione `save_news`; published posts stay immutable.

## Parliamentary context on news (Milestone 5 — implemented)

Explicit `editorial_post_act_links` tie news drafts to published acts. Public act
id remains `Proposal.id` (same as `GET /acts/{id}`).

| Surface | Behaviour |
| --- | --- |
| Admin `POST/PUT /editorial/posts` | `linked_act_ids` on **pending** drafts only; unknown/unpublished/non-act ids rejected |
| Redazione `save_news` | Same field; published posts remain immutable |
| `GET /feed` / `GET /feed/posts/{id}` | `linked_acts` summaries for published posts (`[]` when none) |
| `GET /acts/{id}` | `linked_votes` via official identifiers; `related_news_ids` includes explicit post links + topic co-occurrence |

Dedup: unique `(editorial_post_id, proposal_id)` and unique vote `official_identifier` on read.
Backward compatible: omitted links yield empty lists; list endpoints keep prior shapes.

### News summaries / details (topic-friendly)

| Method | Path | Status |
| --- | --- | --- |
| GET | `/news` | planned (optional thin list) |
| GET | `/news/{news_id}` | planned |

Today FE uses `/feed` + `/feed/posts/{id}` (now with `classification`,
`topic_slugs`, `linked_acts`). Planned `NewsSummary` / `NewsDetail` remain optional wrappers.

## Error examples

```json
{ "detail": "published post not found" }
```

```json
{
  "detail": [
    {
      "type": "string_too_short",
      "loc": ["body", "question"],
      "msg": "String should have at least 1 character",
      "input": ""
    }
  ]
}
```

## Fixture map

| File | Schema | Notes |
| --- | --- | --- |
| `manifest.json` | `ContractFixtureManifest` | Index |
| `topics/list.json` | `TopicList` | Includes `superbollo` |
| `topics/list_empty.json` | `TopicList` | Empty page |
| `topics/superbollo_detail.json` | `TopicDetail` | Cross-refs news + acts |
| `topics/superbollo_timeline.json` | `TopicTimelinePage` | Populated timeline |
| `topics/superbollo_timeline_empty.json` | `TopicTimelinePage` | Topic exists, no events |
| `trending/window_7d.json` | `TrendingTopicsPage` | Sample scores |
| `trending/empty.json` | `TrendingTopicsPage` | No trends |
| `acts/list.json` | `ParliamentaryActList` | Synthetic Camera/Senato acts |
| `acts/detail_101.json` | `ParliamentaryActDetail` | Superbollo-related act |
| `news/list.json` | `NewsList` | Published-only summaries |
| `news/detail_501.json` | `NewsDetail` | With linked acts |
| `news/detail_502_no_acts.json` | `NewsDetail` | Honest empty parliamentary links |
| `ask/response_published.json` | `AskResponse` | Deterministic-style answer |
| `ask/response_fallback.json` | `AskResponse` | `fallback: true` |
| `profile/me.json` | `CivicProfileContract` | Logged-in sample |
| `profile/me_minimal.json` | `CivicProfileContract` | Sparse profile |
| `feed/page_sample.json` | `FeedPage` | Existing shape sample |
| `errors/not_found.json` | — | Example 404 body |

## Unresolved architectural decisions

1. **Acts vs proposals** — Resolved in Milestone 2: `/acts` projects published legislative/government `Proposal` rows; dedicated `parliamentary_acts` / `parliamentary_votes` store official spine fields. Promises stay on `/proposals` only.
2. **Trending formula** — Resolved in Milestone 4: 7-day window; weights act=3, pledge=2, news=1; no engagement/AI ranking.
3. **News list route** — Whether `/news` is needed or `/feed?kind=editorial` (or equivalent) is enough.
4. **Profile follows** — Milestone 8: `civic_follows` + `/auth/follows` + `/feed/following` (done).
5. **Classification taxonomy** — Resolved in Milestone 3: CAP-aligned slug codes in `NEWS_CLASSIFICATIONS` (labels from CAP major topics).
6. **Admin write API for topics** — Topic *entities* remain create-elsewhere; M3 lets editors associate existing topic slugs on pending news drafts.
7. **Alias suggestion API** — Aliases are stored and returned but no public “suggest by alias” endpoint yet.

## Out of scope for Milestone 0

No new HTTP routes, collectors, Alembic migrations, AI agents, frontend views, `app.js` rewrites, or Docker changes.
