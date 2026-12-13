# AI newsroom drafting (Milestone 7)

Manual Scout → Writer → Auditor pipeline for **pending** editorial news drafts.
It never publishes and never schedules itself.

## Invocation

```bash
cd /path/to/verapolitica
export PYTHONPATH=.
export VERAPOLITICA_DATABASE_URL='sqlite:///./data/verapolitica.db'   # or Postgres

# Deterministic local run (no live LLM):
python -m scripts.run_ai_newsroom_draft \
  --topic "liste di attesa" \
  --fake-response data/fixtures/ai_newsroom/writer_ok.json \
  --dry-run

# Persist a pending draft as author «Assistente AI»:
python -m scripts.run_ai_newsroom_draft \
  --topic "liste di attesa" \
  --act-id 101 \
  --fake-response data/fixtures/ai_newsroom/writer_ok.json
```

Live LLM (optional): omit `--fake-response` and configure the same Ask-capable
provider settings (`VERAPOLITICA_LLM_*`). Production still requires a human to
publish; the AI author cannot approve its own draft.

**Production:** `--fake-response` cannot persist drafts when
`VERAPOLITICA_ENV=production` (CLI and pipeline refuse synthetic completers on
save). Dry-run validation of a fixture is still allowed for ops checks.

## Pipeline

1. **Scout** — bounded published pledges/assessments, acts and topics matching
   `--topic` / `--act-id` / `--politician-id`. Ranks exact phrases and
   `TopicProposalLink` relationships above weak single-token excerpt hits.
   Builds an evidence fingerprint.
2. **Writer** — versioned prompt `ai_news_writer_v2`; JSON-only Italian draft.
   Distinguishes CAP `classification_code` from authorized `topic_slugs` (empty
   when Scout topics are empty). Asks for explicit `evidence_id` refs on claims.
3. **Auditor** — schema, `publish_now=false`, classification, topics, act ids and
   every `sources[].url` must appear in the Scout bundle. At most one corrective
   Writer retry after structural audit failure.
4. **Save** — `EditorialService.create` as `Assistente AI`, status `pending`,
   `blocks.ai_pipeline.fingerprint` for dedupe. `publish_now` is forced false.

Duplicate pending fingerprints are refused unless `--force`.

## Claim-to-source traceability

Deterministic auditing checks **reference membership**, not semantic entailment:

| Check | Enforced? |
| --- | --- |
| Every `sources[].url` ∈ Scout citation URLs | Yes |
| `linked_act_ids` ⊆ Scout act ids | Yes |
| `topic_slugs` ⊆ Scout topic slugs (when Scout found topics) | Yes |
| `classification_code` ∈ CAP news registry / bundle allow-list | Yes |
| `publish_now` must be false (schema + save gate) | Yes |
| Body sentences entail excerpts / quoted evidence | **No** |
| Numbers, dates, verdicts match assessment fields | **No** |
| Absence of off-bundle politicians or invented quotes | **No** (prompt-only) |

So a draft can pass audit while still overstating or soft-hallucinating *within*
authorized URLs. Human review remains mandatory before publish.

## Limits

- No autonomous cron / multi-agent framework / vector DB.
- Scout is keyword-bounded over published rows only (no web crawl).
- Writer output is untrusted until Auditor passes; Auditor is URL/id deterministic only.
- Frontend and infrastructure are unchanged.
- CLI live completers reuse Ask settings (`completer_from_settings`). That helper
  caps HTTP timeout at **45 seconds** even when `VERAPOLITICA_LLM_TIMEOUT_SECONDS`
  is higher (default 180). Cold Ollama models often need a warm-up run, a smaller
  tag, or `--fake-response` for deterministic local checks.
