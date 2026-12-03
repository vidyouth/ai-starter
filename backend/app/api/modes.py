"""Highest implemented chat mode: the single source for POST /api/chat and GET /health."""

from app.api.schemas import ChatMode

MAX_MODE: ChatMode = "agent"  # bump as layers land (direct L0, rag L1, agent L2)
_ORDER: tuple[ChatMode, ...] = ("direct", "rag", "agent")


def is_available(mode: ChatMode) -> bool:
    return _ORDER.index(mode) <= _ORDER.index(MAX_MODE)
