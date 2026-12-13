"""Manually triggered AI newsroom drafting (Scout → Writer → Auditor).

Draft-only: validated output is saved as pending editorial news attributed to
«Assistente AI». Never publishes.
"""

from backend.app.services.ai_newsroom.pipeline import (
    AI_NEWS_AUTHOR,
    AiNewsroomError,
    AiNewsroomPipeline,
    run_ai_newsroom_draft,
)
from backend.app.services.ai_newsroom.types import AiNewsroomResult

__all__ = [
    "AI_NEWS_AUTHOR",
    "AiNewsroomError",
    "AiNewsroomPipeline",
    "AiNewsroomResult",
    "run_ai_newsroom_draft",
]
