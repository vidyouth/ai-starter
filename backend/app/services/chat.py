"""Chat run orchestration for mode=direct (no FastAPI imports).

Yields SSE event models in the order run_start, token*, final, done (or error then done).
The agent_runs row is created at start and finalised exactly once, including on cancellation.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, Protocol

from app.agent.events import (
    DoneEvent,
    ErrorEvent,
    FinalEvent,
    RunStartEvent,
    SseEnvelope,
    StreamErrorCode,
    TokenEvent,
)
from app.ai.base import LLMClient, LLMError, Message, Usage
from app.api.schemas import ChatRequest
from app.config import Settings

log = logging.getLogger("app.chat")

_background: set[asyncio.Future] = set()  # keeps shielded writes alive after a cancel

_ERROR_MAP: dict[str, tuple[StreamErrorCode, str]] = {
    "rate_limited": ("llm_rate_limited", "The model is rate limited. Try again shortly."),
    "timeout": ("llm_timeout", "The model did not respond in time."),
}


class RunStore(Protocol):
    async def create(self, **kw: Any) -> None: ...
    async def finish(self, run_id: str, **kw: Any) -> None: ...


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


class ChatService:
    def __init__(
        self, llm: LLMClient, store: RunStore | None, settings: Settings, persona: str
    ) -> None:
        self.llm = llm
        self.store = store
        self.settings = settings
        self.persona = persona

    def _messages(self, req: ChatRequest) -> list[Message]:
        msgs = [Message(role="system", content=self.persona)] if self.persona else []
        msgs += [Message(role=t.role, content=t.content) for t in req.history]
        msgs.append(Message(role="user", content=req.message))
        return msgs

    async def _store_call(self, name: str, *args: Any, **kw: Any) -> None:
        """Run a store write shielded from cancellation. A DB failure never breaks the stream."""
        if self.store is None:
            return
        fut = asyncio.ensure_future(getattr(self.store, name)(*args, **kw))
        _background.add(fut)
        fut.add_done_callback(_background.discard)
        try:
            await asyncio.shield(fut)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("agent_runs %s failed: %s", name, type(exc).__name__)

    async def stream(self, req: ChatRequest, run_id: str) -> AsyncIterator[SseEnvelope]:
        s = self.settings
        mode = req.mode or "direct"
        seq = 0
        trace: list[dict[str, Any]] = []

        def emit(cls: type[SseEnvelope], **fields: Any) -> Any:
            nonlocal seq
            seq += 1
            ev = cls(run_id=run_id, seq=seq, ts=_now(), **fields)
            if ev.event != "token":
                trace.append({"event": ev.event, "data": ev.model_dump(mode="json")})
            return ev

        await self._store_call(
            "create",
            run_id=run_id,
            source="chat",
            question=req.message,
            mode=mode,
            options=req.options.model_dump(),
            provider=self.llm.provider,
            model=s.llm_model,
            model_cheap=s.llm_model_cheap,
        )
        started = time.monotonic()
        parts: list[str] = []
        first_token_ms: int | None = None
        status = "error"
        error_text: str | None = None
        final_payload: dict[str, Any] | None = None
        usage: Usage | None = None
        replay = False

        def elapsed() -> int:
            return int((time.monotonic() - started) * 1000)

        async def persist(final_status: str) -> None:
            await self._store_call(
                "finish",
                run_id,
                status=final_status,
                answer="".join(parts) or None,
                final=final_payload,
                events=trace,
                latency_ms=elapsed(),
                first_token_ms=first_token_ms,
                usage=usage.model_dump() if usage else None,
                demo_replay=replay,
                error=error_text,
            )

        try:
            yield emit(
                RunStartEvent,
                mode=mode,
                provider=self.llm.provider,
                model=s.llm_model,
                model_cheap=s.llm_model_cheap,
                demo_replay=False,
                fault_injection=req.options.fault_injection,
            )
            if req.options.fault_injection and not s.allow_fault_injection:
                error_text = "fault_injection is not allowed"
                yield emit(
                    ErrorEvent,
                    code="forbidden_option",
                    message="fault_injection is disabled on this server.",
                    retryable=False,
                )
            else:
                async for delta in self.llm.stream_text(
                    self._messages(req),
                    tier="main",
                    purpose="chat",
                    temperature=0.0 if req.options.deterministic else 0.2,
                ):
                    if first_token_ms is None:
                        first_token_ms = elapsed()
                    parts.append(delta.text)
                    yield emit(TokenEvent, text=delta.text, draft_version=1)
                usage = self.llm.last_usage()
                replay = usage.cached_calls > 0
                final = emit(
                    FinalEvent,
                    answer="".join(parts),
                    latency_ms=elapsed(),
                    first_token_ms=first_token_ms,
                    demo_replay=replay,
                    usage=usage,
                )
                final_payload = final.model_dump(mode="json")
                status = "ok"
                yield final
        except (asyncio.CancelledError, GeneratorExit):
            await persist("cancelled")
            raise
        except LLMError as exc:
            code, message = _ERROR_MAP.get(exc.code, ("llm_error", "The model request failed."))
            error_text = f"{exc.code}: {exc}"[:500]
            log.warning("chat_llm_error run=%s code=%s", run_id, exc.code)
            yield emit(
                ErrorEvent,
                code=code,
                message=message,
                retryable=exc.retryable or exc.code in ("rate_limited", "timeout"),
            )
        except Exception as exc:
            error_text = type(exc).__name__
            log.exception("chat_internal_error run=%s", run_id)
            yield emit(
                ErrorEvent, code="internal_error", message="Internal error.", retryable=False
            )

        done = emit(DoneEvent, status=status)
        await persist(status)
        yield done
