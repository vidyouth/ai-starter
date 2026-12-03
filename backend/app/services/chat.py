"""Chat run orchestration for mode=direct, rag and agent (no FastAPI imports).

Direct yields run_start, token*, final, done. Rag yields run_start, tool_call, tool_result,
token*, final, done (a weak-evidence refusal makes no LLM call). Failures yield error then done.
Agent mode delegates to app.agent.runner.run_agent and maps its events 1:1.
The agent_runs row is created at start and finalised exactly once, including on cancellation.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass, field, replace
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
    ToolCallEvent,
    ToolResultEvent,
)
from app.agent.runner import AgentDeps, run_agent
from app.ai.base import Embedder, LLMClient, LLMError, Message, Usage
from app.ai.rag import (
    build_messages,
    citations_for,
    markers_used,
    render_refusal,
    retrieval_confidence,
    strip_invalid_markers,
)
from app.ai.tools.schemas import SearchDocsArgs
from app.ai.tools.search_docs import ChunkSearcher, search_docs_with_rows
from app.api import modes
from app.api.schemas import ChatRequest
from app.config import Settings

log = logging.getLogger("app.chat")

_background: set[asyncio.Future] = set()  # keeps shielded writes alive after a cancel

_ERROR_MAP: dict[str, tuple[StreamErrorCode, str]] = {
    "rate_limited": ("llm_rate_limited", "The model is rate limited. Try again shortly."),
    "timeout": ("llm_timeout", "The model did not respond in time."),
}

TOOL_TIMEOUT_S = 10.0
NEAREST_SOURCES = 3
RAG_STEP_ID = "s1"


class ToolFailure(Exception):
    """A tool step failed for a non-LLM reason (DB, timeout): surfaced as `tool_error`."""


@dataclass(frozen=True)
class RagConfig:
    """Everything mode=rag needs beyond the LLM; thresholds come from the domain pack."""

    searcher: ChunkSearcher
    embedder: Embedder
    min_similarity: float
    strong_similarity: float
    top_k: int
    refusal_template: str


class RunStore(Protocol):
    async def create(self, **kw: Any) -> None: ...
    async def finish(self, run_id: str, **kw: Any) -> None: ...


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


@dataclass
class _Run:
    """Mutable state of one run, shared by the mode generators and the persistence step."""

    id: str
    started: float = field(default_factory=time.monotonic)
    seq: int = 0
    trace: list[dict[str, Any]] = field(default_factory=list)
    parts: list[str] = field(default_factory=list)
    answer: str | None = None  # authoritative answer when it differs from the streamed text
    first_token_ms: int | None = None
    status: str = "error"
    error_text: str | None = None
    final_payload: dict[str, Any] | None = None
    usage: Usage | None = None
    replay: bool = False

    def elapsed(self) -> int:
        return int((time.monotonic() - self.started) * 1000)

    def emit(self, cls: type[SseEnvelope], **fields: Any) -> Any:
        self.seq += 1
        ev = cls(run_id=self.id, seq=self.seq, ts=_now(), **fields)
        if ev.event != "token":
            self.trace.append({"event": ev.event, "data": ev.model_dump(mode="json")})
        return ev

    def token(self, text: str) -> Any:
        if self.first_token_ms is None:
            self.first_token_ms = self.elapsed()
        self.parts.append(text)
        return self.emit(TokenEvent, text=text, draft_version=1)


class ChatService:
    def __init__(
        self,
        llm: LLMClient,
        store: RunStore | None,
        settings: Settings,
        persona: str,
        rag: RagConfig | None = None,
        agent: AgentDeps | None = None,
    ) -> None:
        self.llm = llm
        self.store = store
        self.settings = settings
        self.persona = persona
        self.rag = rag
        self.agent = agent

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

    def stream(self, req: ChatRequest, run_id: str) -> AsyncIterator[SseEnvelope]:
        if (req.mode or modes.MAX_MODE) == "agent":
            return self._stream_agent(req, run_id)
        return self._stream_simple(req, run_id)

    async def _stream_agent(self, req: ChatRequest, run_id: str) -> AsyncIterator[SseEnvelope]:
        """mode=agent: the runner emits run_start..done itself; this adds persistence only.

        The trace stored is every event except `token`. `done` is persisted before it is yielded
        so a client that reads `done` can fetch the finished run at once."""
        deps = self.agent
        if deps is None:
            raise RuntimeError("mode=agent without AgentDeps")
        s = self.settings
        deps = replace(deps, run_id=run_id)
        trace: list[dict[str, Any]] = []
        final: dict[str, Any] | None = None
        error_text: str | None = None
        t0 = time.monotonic()

        await self._store_call(
            "create",
            run_id=run_id,
            source="chat",
            question=req.message,
            mode="agent",
            options=req.options.model_dump(),
            provider=self.llm.provider,
            model=s.llm_model,
            model_cheap=s.llm_model_cheap,
        )

        async def persist(status: str) -> None:
            fin = final or {}
            conf = fin.get("confidence") or {}
            usage = fin.get("usage")
            await self._store_call(
                "finish",
                run_id,
                status=status,
                answer=fin.get("answer"),
                final=final,
                events=trace,
                latency_ms=int((time.monotonic() - t0) * 1000),
                first_token_ms=fin.get("first_token_ms"),
                usage=usage,
                demo_replay=bool(fin.get("demo_replay", False)),
                error=error_text,
                refused=bool(fin.get("refused", False)),
                confidence=conf.get("score"),
                confidence_band=conf.get("band"),
                iterations=int(fin.get("iterations", 0)),
                critic_verdict=(fin.get("critic") or {}).get("verdict"),
            )

        try:
            async with aclosing(run_agent(req.message, req.history, req.options, deps)) as events:
                async for ev in events:
                    if ev.event != "token":
                        trace.append({"event": ev.event, "data": ev.model_dump(mode="json")})
                    if isinstance(ev, FinalEvent):
                        final = ev.model_dump(mode="json")
                    elif isinstance(ev, ErrorEvent):
                        error_text = f"{ev.code}: {ev.message}"[:500]
                    elif isinstance(ev, DoneEvent):
                        await persist(ev.status)
                    yield ev
        except (asyncio.CancelledError, GeneratorExit):
            await persist("cancelled")
            raise

    async def _stream_simple(self, req: ChatRequest, run_id: str) -> AsyncIterator[SseEnvelope]:
        s = self.settings
        mode = req.mode or modes.MAX_MODE
        run = _Run(run_id)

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

        async def persist(final_status: str) -> None:
            fin = run.final_payload or {}
            conf = fin.get("confidence") or {}
            await self._store_call(
                "finish",
                run_id,
                status=final_status,
                answer=run.answer or "".join(run.parts) or None,
                final=run.final_payload,
                events=run.trace,
                latency_ms=run.elapsed(),
                first_token_ms=run.first_token_ms,
                usage=run.usage.model_dump() if run.usage else None,
                demo_replay=run.replay,
                error=run.error_text,
                refused=bool(fin.get("refused", False)),
                confidence=conf.get("score"),
                confidence_band=conf.get("band"),
                iterations=int(fin.get("iterations", 0)),
            )

        try:
            yield run.emit(
                RunStartEvent,
                mode=mode,
                provider=self.llm.provider,
                model=s.llm_model,
                model_cheap=s.llm_model_cheap,
                demo_replay=False,
                fault_injection=req.options.fault_injection,
            )
            if req.options.fault_injection and not s.allow_fault_injection:
                run.error_text = "fault_injection is not allowed"
                yield run.emit(
                    ErrorEvent,
                    code="forbidden_option",
                    message="fault_injection is disabled on this server.",
                    retryable=False,
                )
            else:
                inner = self._rag(req, run) if mode == "rag" else self._direct(req, run)
                async for ev in inner:
                    yield ev
        except (asyncio.CancelledError, GeneratorExit):
            await persist("cancelled")
            raise
        except LLMError as exc:
            code, message = _ERROR_MAP.get(exc.code, ("llm_error", "The model request failed."))
            run.error_text = f"{exc.code}: {exc}"[:500]
            log.warning("chat_llm_error run=%s code=%s", run_id, exc.code)
            yield run.emit(
                ErrorEvent,
                code=code,
                message=message,
                retryable=exc.retryable or exc.code in ("rate_limited", "timeout"),
            )
        except ToolFailure as exc:
            run.error_text = f"tool_error: {exc}"[:500]
            log.warning("chat_tool_error run=%s %s", run_id, exc)
            yield run.emit(
                ErrorEvent,
                code="tool_error",
                message="Searching the documents failed.",
                retryable=True,
            )
        except Exception as exc:
            run.error_text = type(exc).__name__
            log.exception("chat_internal_error run=%s", run_id)
            yield run.emit(
                ErrorEvent, code="internal_error", message="Internal error.", retryable=False
            )

        done = run.emit(DoneEvent, status=run.status)
        await persist(run.status)
        yield done

    async def _direct(self, req: ChatRequest, run: _Run) -> AsyncIterator[SseEnvelope]:
        async for delta in self.llm.stream_text(
            self._messages(req),
            tier="main",
            purpose="chat",
            temperature=0.0 if req.options.deterministic else 0.2,
        ):
            yield run.token(delta.text)
        run.usage = self.llm.last_usage()
        run.replay = run.usage.cached_calls > 0
        final = run.emit(
            FinalEvent,
            answer="".join(run.parts),
            latency_ms=run.elapsed(),
            first_token_ms=run.first_token_ms,
            demo_replay=run.replay,
            usage=run.usage,
        )
        run.final_payload = final.model_dump(mode="json")
        run.status = "ok"
        yield final

    async def _rag(self, req: ChatRequest, run: _Run) -> AsyncIterator[SseEnvelope]:
        """search_docs -> threshold gate -> (refuse | cited answer with retrieval confidence)."""
        cfg = self.rag
        if cfg is None:
            raise RuntimeError("mode=rag without a RagConfig")
        query = req.message.strip()[:500]
        result = None
        rows: list[dict[str, Any]] = []
        if len(query) >= 3:  # search_docs rejects shorter queries; too little to retrieve on
            args = SearchDocsArgs(query=query, k=min(cfg.top_k, 10))
            yield run.emit(
                ToolCallEvent,
                iteration=1,
                step_id=RAG_STEP_ID,
                tool="search_docs",
                args=args.model_dump(mode="json", exclude_none=True),
            )
            t0 = time.monotonic()
            try:
                result, rows = await asyncio.wait_for(
                    search_docs_with_rows(
                        args,
                        repo=cfg.searcher,
                        embedder=cfg.embedder,
                        min_similarity=cfg.min_similarity,
                    ),
                    TOOL_TIMEOUT_S,
                )
            except Exception as exc:
                err = exc.code if isinstance(exc, LLMError) else type(exc).__name__
                yield run.emit(
                    ToolResultEvent,
                    iteration=1,
                    step_id=RAG_STEP_ID,
                    tool="search_docs",
                    ok=False,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                    summary="search failed",
                    error=err,
                )
                if isinstance(exc, LLMError):
                    raise
                raise ToolFailure(err) from exc
            top = f", max sim {result.max_similarity:.2f}" if result.max_similarity else ""
            yield run.emit(
                ToolResultEvent,
                iteration=1,
                step_id=RAG_STEP_ID,
                tool="search_docs",
                ok=True,
                duration_ms=int((time.monotonic() - t0) * 1000),
                summary=f"{len(result.chunks)} chunks{top}",
                refs=[c.ref for c in result.chunks],
                preview=result.model_dump(mode="json"),
            )

        if result is None or not result.chunks:
            async for ev in self._refuse(run, cfg, rows):
                yield ev
            return

        chunks = result.chunks
        history = [(t.role, t.content) for t in req.history]
        async for delta in self.llm.stream_text(
            build_messages(self.persona, history, req.message, chunks),
            tier="main",
            purpose="rag_answer",
            temperature=0.0 if req.options.deterministic else 0.2,
        ):
            yield run.token(delta.text)
        raw = "".join(run.parts)
        if not raw.strip():
            raise LLMError("invalid_output", "empty answer")
        answer = strip_invalid_markers(raw, {c.ref for c in chunks})
        conf = retrieval_confidence(
            chunks,
            markers_used(answer),
            min_similarity=cfg.min_similarity,
            strong_similarity=cfg.strong_similarity,
        )
        run.usage = self.llm.last_usage()
        run.replay = run.usage.cached_calls > 0
        run.answer = answer
        final = run.emit(
            FinalEvent,
            answer=answer,
            citations=citations_for(answer, chunks),
            confidence=conf.as_dict(),
            iterations=1,
            latency_ms=run.elapsed(),
            first_token_ms=run.first_token_ms,
            demo_replay=run.replay,
            usage=run.usage,
        )
        run.final_payload = final.model_dump(mode="json")
        run.status = "ok"
        yield final

    async def _refuse(
        self, run: _Run, cfg: RagConfig, rows: list[dict[str, Any]]
    ) -> AsyncIterator[SseEnvelope]:
        """Weak evidence: no LLM call. The domain refusal text names the nearest sources."""
        titles: list[str] = []
        for r in rows:  # rows arrive best-first
            if r["doc_title"] not in titles:
                titles.append(r["doc_title"])
        text = render_refusal(cfg.refusal_template, titles[:NEAREST_SOURCES])
        yield run.token(text)
        run.usage = Usage()
        run.answer = text
        final = run.emit(
            FinalEvent,
            answer=text,
            refused=True,
            refusal_reason="weak_evidence",
            confidence={
                "score": 0.0,
                "band": "low",
                "components": {"retrieval": 0.0, "data": None, "critic": None},
                "revisions": 0,
                "unverified_cap": False,
                "explanation": "refused: weak evidence",
            },
            iterations=1,
            latency_ms=run.elapsed(),
            first_token_ms=run.first_token_ms,
            demo_replay=False,
            usage=run.usage,
        )
        run.final_payload = final.model_dump(mode="json")
        run.status = "ok"
        yield final
