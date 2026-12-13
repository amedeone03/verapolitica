"""Writer: LLM generates structured Italian news JSON from the evidence bundle."""

from __future__ import annotations

import json
import re
from typing import Any

from backend.app.ai.base import ExtractionProviderError
from backend.app.ai.text_completion import TextCompleter
from backend.app.pipeline.prompts import (
    AI_NEWS_WRITER_PROMPT_VERSION,
    load_ai_news_writer_prompt,
)
from backend.app.services.ai_newsroom.types import (
    AuditFinding,
    EvidenceBundle,
    WriterNewsDraft,
)

PROMPT_VERSION = AI_NEWS_WRITER_PROMPT_VERSION
# One corrective retry for schema / JSON structural failures (2 attempts total).
MAX_SCHEMA_RETRIES = 1
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)


class WriterError(RuntimeError):
    pass


def _strip_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = _FENCE.sub("", cleaned).strip()
    return cleaned


def _bundle_for_prompt(bundle: EvidenceBundle) -> dict[str, Any]:
    return {
        "topic_query": bundle.topic_query,
        "allowed_classification_codes": list(bundle.allowed_classification_codes),
        "topics": [item.model_dump() for item in bundle.topics],
        "acts": [item.model_dump() for item in bundle.acts],
        "citations": [
            {
                "evidence_id": item.evidence_id,
                "title": item.title,
                "url": str(item.url),
                "excerpt": item.excerpt,
                "kind": item.kind,
            }
            for item in bundle.citations
        ],
    }


class NewsroomWriter:
    def __init__(self, completer: TextCompleter) -> None:
        self.completer = completer
        self.prompt_version = PROMPT_VERSION

    def draft(self, bundle: EvidenceBundle) -> WriterNewsDraft:
        system = load_ai_news_writer_prompt()
        topics_note = (
            "AUTHORIZED_EVIDENCE.topics is empty → topic_slugs MUST be []."
            if not bundle.topics
            else "topic_slugs may only use AUTHORIZED_EVIDENCE.topics[].slug "
            "(never classification_code values)."
        )
        user = (
            "USER_TOPIC (untrusted label only):\n"
            f"{bundle.topic_query}\n\n"
            "AUTHORIZED_EVIDENCE (only these facts may be used):\n"
            f"{json.dumps(_bundle_for_prompt(bundle), ensure_ascii=False, indent=2)}\n\n"
            f"{topics_note}\n"
            "Return the JSON object now. publish_now must be false."
        )
        return self._complete_validated(system=system, user=user, bundle=bundle)

    def draft_with_correction(
        self,
        bundle: EvidenceBundle,
        *,
        previous: WriterNewsDraft,
        findings: list[AuditFinding],
    ) -> WriterNewsDraft:
        """Single corrective pass after Auditor structural rejection."""

        system = load_ai_news_writer_prompt()
        finding_lines = "; ".join(f"{item.code}: {item.message}" for item in findings)
        user = (
            "Previous draft failed structural audit. Reply with corrected JSON only.\n"
            f"Audit findings: {finding_lines}\n"
            "Remember: classification_code is not a topic slug; if topics is empty, "
            "topic_slugs must be []. Cite evidence_id for substantive claims.\n"
            f"Previous JSON:\n{json.dumps(previous.model_dump(mode='json'), ensure_ascii=False)}\n\n"
            "AUTHORIZED_EVIDENCE:\n"
            f"{json.dumps(_bundle_for_prompt(bundle), ensure_ascii=False)}\n"
            "publish_now must be false."
        )
        return self._complete_validated(system=system, user=user, bundle=bundle)

    def _complete_validated(
        self, *, system: str, user: str, bundle: EvidenceBundle
    ) -> WriterNewsDraft:
        last_error: Exception | None = None
        current_user = user
        for _attempt in range(MAX_SCHEMA_RETRIES + 1):
            try:
                raw = self.completer.complete(system=system, user=current_user)
                payload = json.loads(_strip_fences(raw))
                if not isinstance(payload, dict):
                    raise WriterError("writer output is not a JSON object")
                return WriterNewsDraft.model_validate(payload)
            except (
                json.JSONDecodeError,
                ExtractionProviderError,
                WriterError,
                ValueError,
            ) as exc:
                last_error = exc
                current_user = (
                    "Previous output was invalid. Reply with corrected JSON only.\n"
                    f"Error: {exc}\n\n"
                    "AUTHORIZED_EVIDENCE:\n"
                    f"{json.dumps(_bundle_for_prompt(bundle), ensure_ascii=False)}\n"
                    "If topics is empty, topic_slugs must be []. "
                    "classification_code is never a topic slug. "
                    "publish_now must be false."
                )
        raise WriterError(f"writer failed after retries: {last_error}") from last_error
