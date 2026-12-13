"""Manually draft a pending newsroom post via Scout → Writer → Auditor.

Never publishes. Saves as author «Assistente AI» with status pending only.

Examples:

    python -m scripts.run_ai_newsroom_draft --topic "liste di attesa" --dry-run \\
        --fake-response data/fixtures/ai_newsroom/writer_ok.json

    python -m scripts.run_ai_newsroom_draft --topic "superbollo" --act-id 101 \\
        --fake-response data/fixtures/ai_newsroom/writer_ok.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from backend.app.core.config import get_settings
from backend.app.db.schema import prepare_runtime_schema
from backend.app.db.session import create_db_engine, create_session_factory
from backend.app.services.ai_newsroom import AiNewsroomError, run_ai_newsroom_draft
from backend.app.services.ai_newsroom.pipeline import completer_from_fake_response


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "AI-assisted newsroom drafting (manual). Creates a pending editorial "
            "draft only; never publishes."
        )
    )
    parser.add_argument("--topic", required=True, help="Topic / keyword query for Scout")
    parser.add_argument("--politician-id", type=int)
    parser.add_argument(
        "--act-id",
        type=int,
        action="append",
        default=[],
        help="Published public act id (Proposal.id); repeatable",
    )
    parser.add_argument(
        "--fake-response",
        type=Path,
        help="Deterministic Writer JSON fixture (no live LLM call)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate only; do not save")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Ignore duplicate fingerprint of an existing pending Assistente AI draft",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    prepare_runtime_schema(engine, settings)
    session_factory = create_session_factory(engine)
    completer = None
    if args.fake_response is not None:
        # Synthetic fixtures are for local/tests only. Never persist them in production.
        if settings.is_production and not args.dry_run:
            print(
                "refusing: --fake-response cannot persist drafts when "
                "VERAPOLITICA_ENV=production (use a live provider, or --dry-run)",
                file=sys.stderr,
            )
            return 1
        path = args.fake_response.expanduser().resolve()
        if not path.is_file():
            print(f"fake response not found: {path}", file=sys.stderr)
            return 1
        completer = completer_from_fake_response(path)
    try:
        summary = run_ai_newsroom_draft(
            session_factory=session_factory,
            topic_query=args.topic,
            settings=settings,
            completer=completer,
            politician_id=args.politician_id,
            act_ids=tuple(args.act_id or ()),
            dry_run=bool(args.dry_run),
            force=bool(args.force),
        )
    except AiNewsroomError as exc:
        print(f"AI newsroom drafting failed: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
