"""Orchestrate Scout → Writer → Auditor and save a pending editorial draft."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.ai.text_completion import FakeTextCompleter, TextCompleter, completer_from_settings
from backend.app.core.config import Settings
from backend.app.models import EditorialPost, EditorialPostStatus
from backend.app.schemas.feed import Citation, EditorialPostRequest, FeedScope
from backend.app.services.ai_newsroom.auditor import NewsroomAuditor
from backend.app.services.ai_newsroom.scout import NewsroomScout, ScoutError
from backend.app.services.ai_newsroom.types import AiNewsroomResult, EvidenceBundle, WriterNewsDraft
from backend.app.services.ai_newsroom.writer import PROMPT_VERSION, NewsroomWriter, WriterError
from backend.app.services.editorial_service import (
    EditorialService,
    EditorialValidationError,
)
from backend.app.services.redazione import style as redazione_style

AI_NEWS_AUTHOR = "Assistente AI"


class AiNewsroomError(RuntimeError):
    pass


class AiNewsroomPipeline:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        completer: TextCompleter | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.settings = settings
        self._completer = completer
        self.editorial = EditorialService(session_factory)

    def run(
        self,
        *,
        topic_query: str,
        politician_id: int | None = None,
        act_ids: tuple[int, ...] = (),
        dry_run: bool = False,
        force: bool = False,
    ) -> AiNewsroomResult:
        with self.session_factory() as session:
            try:
                bundle = NewsroomScout(session).gather(
                    topic_query=topic_query,
                    politician_id=politician_id,
                    act_ids=act_ids,
                )
            except ScoutError as exc:
                raise AiNewsroomError(str(exc)) from exc

        if not force:
            duplicate_id = self._find_duplicate(bundle.fingerprint)
            if duplicate_id is not None:
                return AiNewsroomResult(
                    status="duplicate",
                    fingerprint=bundle.fingerprint,
                    duplicate_of=duplicate_id,
                    evidence_count=len(bundle.citations) + len(bundle.acts),
                    findings=[
                        f"pending Assistente AI draft already exists for fingerprint {bundle.fingerprint[:12]}"
                    ],
                )

        completer = self._require_completer()
        if (
            not dry_run
            and self.settings is not None
            and self.settings.is_production
            and isinstance(completer, FakeTextCompleter)
        ):
            raise AiNewsroomError(
                "synthetic fake-response drafts cannot be persisted in production"
            )
        writer = NewsroomWriter(completer)
        auditor = NewsroomAuditor()
        try:
            draft = writer.draft(bundle)
        except WriterError as exc:
            raise AiNewsroomError(str(exc)) from exc

        audit = auditor.audit(draft, bundle)
        corrected = False
        if not audit.ok and audit.findings:
            # At most one corrective retry for structural validation failures.
            try:
                draft = writer.draft_with_correction(
                    bundle, previous=draft, findings=audit.findings
                )
                corrected = True
            except WriterError as exc:
                raise AiNewsroomError(str(exc)) from exc
            audit = auditor.audit(draft, bundle)

        if not audit.ok or audit.draft is None:
            messages = [f"{item.code}: {item.message}" for item in audit.findings]
            raise AiNewsroomError("auditor rejected draft: " + "; ".join(messages))

        findings = (
            ["structural_correction_applied"] if corrected else []
        )
        if dry_run:
            return AiNewsroomResult(
                status="validated",
                fingerprint=bundle.fingerprint,
                title=audit.draft.title,
                evidence_count=len(bundle.citations) + len(bundle.acts),
                dry_run=True,
                findings=findings + ["dry_run: draft validated, not saved"],
            )

        post_id = self._save_pending(audit.draft, bundle)
        return AiNewsroomResult(
            status="saved",
            fingerprint=bundle.fingerprint,
            post_id=post_id,
            title=audit.draft.title,
            evidence_count=len(bundle.citations) + len(bundle.acts),
            findings=findings,
        )

    def _require_completer(self) -> TextCompleter:
        if self._completer is not None:
            return self._completer
        if self.settings is None:
            raise AiNewsroomError("no LLM completer configured")
        completer = completer_from_settings(self.settings)
        if completer is None:
            raise AiNewsroomError(
                "LLM is not configured; pass a fake completer or enable AI settings"
            )
        return completer

    def _find_duplicate(self, fingerprint: str) -> int | None:
        with self.session_factory() as session:
            rows = session.scalars(
                select(EditorialPost)
                .where(
                    EditorialPost.created_by == AI_NEWS_AUTHOR,
                    EditorialPost.status == EditorialPostStatus.PENDING,
                )
                .order_by(EditorialPost.id.desc())
                .limit(100)
            )
            for post in rows:
                meta = (post.blocks or {}).get("ai_pipeline") or {}
                if meta.get("fingerprint") == fingerprint:
                    return post.id
        return None

    def _save_pending(self, draft: WriterNewsDraft, bundle: EvidenceBundle) -> int:
        # Hard server-side gate: never honor publish flags from model output.
        if draft.publish_now:
            raise AiNewsroomError("refusing to save: publish_now is not allowed")

        blocks = redazione_style.normalize_news_side_blocks(
            {
                "sommario": draft.sommario,
                "perche": draft.perche,
                "fatto": draft.fatto,
                "maggioranza": draft.maggioranza,
                "opposizione": draft.opposizione,
                "cosa_cambia": draft.cosa_cambia,
            }
        )
        sources = [
            {
                "name": str(item.get("name") or "").strip(),
                "url": str(item.get("url") or "").strip(),
                "date": None,
                "area": "istituzionale",
            }
            for item in draft.sources
        ]
        body_parts = [blocks.get("sommario") or ""]
        for key, label, *_ in redazione_style.NEWS_BLOCKS:
            text = redazione_style.news_block_text(blocks, key)
            if text:
                body_parts.append(f"{label}\n{text}")
        body = "\n\n".join(part for part in body_parts if part).strip()
        if len(body) < 20:
            body = (body + " " + draft.fatto)[:12000]
            body = body.ljust(20)

        request = EditorialPostRequest(
            title=draft.title.strip(),
            body=body[:12000],
            scope=FeedScope.NATIONAL,
            citations=tuple(
                Citation(title=item["name"] or "Fonte", url=item["url"]) for item in sources[:10]
            ),
            classification_code=draft.classification_code,
            topic_slugs=draft.topic_slugs,
            linked_act_ids=draft.linked_act_ids,
        )
        try:
            created = self.editorial.create(request, author=AI_NEWS_AUTHOR)
        except EditorialValidationError as exc:
            raise AiNewsroomError(f"editorial save failed: {exc}") from exc

        with self.session_factory.begin() as session:
            post = session.get(EditorialPost, created.id)
            if post is None:
                raise AiNewsroomError("editorial post disappeared after create")
            if post.status is not EditorialPostStatus.PENDING:
                raise AiNewsroomError("AI draft left pending status; aborting")
            if post.published_at is not None:
                raise AiNewsroomError("AI draft must not be published")
            stored = dict(post.blocks or {})
            stored.update(blocks)
            stored["fonti"] = sources
            stored["politician_ids"] = []
            stored["ai_pipeline"] = {
                "fingerprint": bundle.fingerprint,
                "prompt_version": PROMPT_VERSION,
                "topic_query": bundle.topic_query,
                "evidence_ids": [item.evidence_id for item in bundle.citations],
                "act_ids": [item.act_id for item in bundle.acts],
                "publish_now": False,
                "author": AI_NEWS_AUTHOR,
            }
            post.blocks = stored
            session.flush()
            return post.id


def completer_from_fake_response(path: Path) -> FakeTextCompleter:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, dict) and "title" in payload:
        text = json.dumps(payload, ensure_ascii=False)
    elif isinstance(payload, dict) and "response" in payload:
        text = str(payload["response"])
    else:
        text = json.dumps(payload, ensure_ascii=False)
    return FakeTextCompleter(text)


def run_ai_newsroom_draft(
    *,
    session_factory: sessionmaker[Session],
    topic_query: str,
    settings: Settings | None = None,
    completer: TextCompleter | None = None,
    politician_id: int | None = None,
    act_ids: tuple[int, ...] = (),
    dry_run: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    result = AiNewsroomPipeline(
        session_factory, completer=completer, settings=settings
    ).run(
        topic_query=topic_query,
        politician_id=politician_id,
        act_ids=act_ids,
        dry_run=dry_run,
        force=force,
    )
    return {
        "status": result.status,
        "fingerprint": result.fingerprint,
        "post_id": result.post_id,
        "title": result.title,
        "evidence_count": result.evidence_count,
        "dry_run": result.dry_run,
        "duplicate_of": result.duplicate_of,
        "findings": result.findings,
        "author": AI_NEWS_AUTHOR,
        "publish_now": False,
    }
