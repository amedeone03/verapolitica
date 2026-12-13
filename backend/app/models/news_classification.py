"""Controlled primary classification codes for newsroom editorial posts.

Codes are slug identifiers (contract pattern ``^[a-z][a-z0-9_]*$``). Labels
reuse Comparative Agendas Project major-topic wording already used for pledges
and proposal tags, so citizen filters stay comparable across surfaces.
"""

from __future__ import annotations

from backend.app.models.proposal_tag import CAP_MAJOR_TOPICS

# CAP numeric code → news classification slug (contract-safe).
_CAP_TO_NEWS_CODE: dict[str, str] = {
    "1": "economia",
    "2": "diritti_civili",
    "3": "sanita",
    "4": "agricoltura",
    "5": "lavoro",
    "6": "istruzione",
    "7": "ambiente",
    "8": "energia",
    "9": "immigrazione",
    "10": "trasporti",
    "12": "giustizia",
    "13": "welfare",
    "14": "abitazione",
    "15": "imprese",
    "16": "difesa",
    "17": "tecnologia",
    "18": "commercio_estero",
    "19": "affari_internazionali",
    "20": "governo",
    "21": "territorio",
    "23": "cultura",
}


def _build_registry() -> dict[str, str]:
    registry: dict[str, str] = {}
    for cap_code, label in CAP_MAJOR_TOPICS.items():
        slug = _CAP_TO_NEWS_CODE.get(cap_code)
        if slug is None:
            continue
        registry[slug] = label
    return registry


NEWS_CLASSIFICATIONS: dict[str, str] = _build_registry()


def news_classification_label(code: str | None) -> str | None:
    if not code:
        return None
    return NEWS_CLASSIFICATIONS.get(code)


def is_valid_news_classification(code: str | None) -> bool:
    return bool(code) and code in NEWS_CLASSIFICATIONS
