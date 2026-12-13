"""Auditor: validate Writer JSON against the authorized evidence bundle."""

from __future__ import annotations

from backend.app.services.ai_newsroom.types import (
    AuditFinding,
    AuditResult,
    EvidenceBundle,
    WriterNewsDraft,
)


class NewsroomAuditor:
    """Reject fabricated citations, invalid taxonomy links and publish bypasses."""

    def audit(self, draft: WriterNewsDraft, bundle: EvidenceBundle) -> AuditResult:
        findings: list[AuditFinding] = []

        if draft.publish_now:
            findings.append(
                AuditFinding(
                    "publish_bypass",
                    "AI draft attempted publish_now=true; publication is forbidden",
                )
            )

        if draft.classification_code not in bundle.allowed_classification_codes:
            findings.append(
                AuditFinding(
                    "classification",
                    f"classification_code {draft.classification_code!r} is not authorized",
                )
            )

        unknown_topics = [
            slug for slug in draft.topic_slugs if slug not in bundle.topic_slugs
        ]
        if unknown_topics and bundle.topic_slugs:
            findings.append(
                AuditFinding(
                    "topics",
                    "topic_slugs not present in evidence: " + ", ".join(unknown_topics),
                )
            )
        elif unknown_topics and not bundle.topic_slugs:
            # Scout found no topic rows: allow empty topic_slugs only.
            findings.append(
                AuditFinding(
                    "topics",
                    "topic_slugs were claimed but evidence has no topics: "
                    + ", ".join(unknown_topics),
                )
            )

        unknown_acts = [
            act_id for act_id in draft.linked_act_ids if act_id not in bundle.act_ids
        ]
        if unknown_acts:
            findings.append(
                AuditFinding(
                    "linked_acts",
                    "linked_act_ids not in evidence: "
                    + ", ".join(str(item) for item in unknown_acts),
                )
            )

        allowed_urls = bundle.citation_urls
        for source in draft.sources:
            url = str(source.get("url") or "").strip()
            if url not in allowed_urls:
                findings.append(
                    AuditFinding(
                        "fabricated_source",
                        f"source URL not in authorized evidence: {url}",
                    )
                )

        if not bundle.citations and not bundle.acts:
            findings.append(
                AuditFinding("insufficient_evidence", "evidence bundle is empty")
            )

        # Body must stay grounded: require at least one evidence URL mentioned or used.
        if not draft.sources:
            findings.append(AuditFinding("sources", "draft has no sources"))

        if findings:
            return AuditResult(ok=False, draft=None, findings=findings)
        return AuditResult(ok=True, draft=draft, findings=[])
