"""In-process agent runner, shared by the chat endpoint and the eval runner (ARCHITECTURE 7.1).

`run_agent(question, history, options, deps)` is one async iterator of typed SSE events in the
exact order of API.md section 4: run_start, the graph's events, then `done` (or `error` + `done`).
The graph writes every event through the LangGraph stream writer (see graph.py), so this module
only consumes one ordered channel and stamps run_id / seq / ts. It also fills what only the
wrapper knows: `draft_version` on LLM tokens, and latency, first-token time, usage and demo_replay
on `final`.

Cancellation: closing or cancelling the consumer unwinds the `async for` over `graph.astream`,
which cancels the node tasks (`aclosing` makes that explicit). Nothing is spawned here.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.agent.events import (
    EVENT_MODELS,
    DoneEvent,
    ErrorEvent,
    RunStartEvent,
    SseEnvelope,
    StreamErrorCode,
)
from app.agent.graph import RECURSION_LIMIT, GraphDeps, GraphState, ToolFailure, build_graph
from app.agent.nodes.draft import ForbiddenOptionError, check_options
from app.agent.state import FinalAnswer, initial_state
from app.ai.base import LLMClient, LLMError, Message, T, TextDelta, Tier, Usage
from app.api.schemas import ChatOptions, ChatTurn

log = logging.getLogger("app.agent.runner")

RUN_TIMEOUT_S = 90.0


@dataclass(frozen=True)
class AgentDeps:
    """Everything one agent run needs. `model` names are only echoed in run_start."""

    graph: GraphDeps
    model: str = ""
    model_cheap: str = ""
    run_id: str | None = None
    run_timeout_s: float = RUN_TIMEOUT_S


@dataclass
class RunResult:
    """Filled while the iterator is consumed; `collect_run` returns it."""

    run_id: str = ""
    events: list[SseEnvelope] = field(default_factory=list)
    final: FinalAnswer | None = None
    state: dict[str, Any] | None = None
    status: str = "error"


class _UsageTracker:
    """LLMClient proxy that sums `last_usage()` after each call (the client keeps only the last)."""

    def __init__(self, inner: LLMClient) -> None:
        self._inner = inner
        self.total = Usage()
        self.provider = inner.provider

    def last_usage(self) -> Usage:
        return self._inner.last_usage()

    async def stream_text(self, messages: list[Message], **kw: Any) -> AsyncIterator[TextDelta]:
        try:
            async for delta in self._inner.stream_text(messages, **kw):
                yield delta
        finally:
            self.total = self.total + self._inner.last_usage()

    async def complete_json(
        self, messages: list[Message], schema: type[T], *, tier: Tier = "cheap", **kw: Any
    ) -> T:
        out = await self._inner.complete_json(messages, schema, tier=tier, **kw)
        self.total = self.total + self._inner.last_usage()
        return out


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def map_error(exc: BaseException) -> tuple[StreamErrorCode, str, bool]:
    """Exception -> (code, user-safe message, retryable). Never echoes internals."""
    if isinstance(exc, ForbiddenOptionError):
        return "forbidden_option", str(exc), False
    if isinstance(exc, ToolFailure):
        return "tool_error", "Every tool call failed, so there was nothing to answer from.", True
    if isinstance(exc, LLMError):
        if exc.code == "rate_limited":
            return "llm_rate_limited", "The model is rate limited. Try again shortly.", True
        if exc.code == "timeout":
            return "llm_timeout", "The model did not respond in time.", True
        return "llm_error", "The model call failed.", exc.retryable
    return "internal_error", "Something went wrong while answering.", False


async def _drive(
    question: str,
    history: list[ChatTurn] | None,
    options: ChatOptions | None,
    deps: AgentDeps,
    sink: RunResult,
) -> AsyncIterator[SseEnvelope]:
    options = options or ChatOptions()
    run_id = deps.run_id or str(uuid4())
    sink.run_id = run_id
    t0 = time.monotonic()
    seq = 0
    draft_version = 1
    first_token_ms: int | None = None
    current_node: str | None = None
    tracker = _UsageTracker(deps.graph.llm)

    def make(cls: type[SseEnvelope], **fields: Any) -> SseEnvelope:
        nonlocal seq
        seq += 1
        ev = cls(run_id=run_id, seq=seq, ts=_now(), **fields)
        sink.events.append(ev)
        return ev

    yield make(
        RunStartEvent,
        mode="agent",
        provider=deps.graph.llm.provider,
        model=deps.model,
        model_cheap=deps.model_cheap,
        demo_replay=False,
        fault_injection=options.fault_injection,
    )

    status = "error"
    try:
        check_options(options, allow_fault_injection=deps.graph.allow_fault_injection)
        graph = build_graph(
            GraphDeps(
                llm=tracker,  # type: ignore[arg-type]
                domain=deps.graph.domain,
                searcher=deps.graph.searcher,
                embedder=deps.graph.embedder,
                records=deps.graph.records,
                allow_fault_injection=deps.graph.allow_fault_injection,
                tool_timeout_s=deps.graph.tool_timeout_s,
                now=deps.graph.now,
            )
        )
        state = GraphState(**initial_state(run_id, question, history, options), rejected_drafts=[])
        cm = asyncio.timeout(deps.run_timeout_s)
        try:
            async with cm:
                async with aclosing(
                    graph.astream(
                        state,
                        {"recursion_limit": RECURSION_LIMIT},
                        stream_mode=["custom", "values"],
                    )
                ) as stream:
                    async for mode, chunk in stream:
                        if mode == "values":
                            sink.state = chunk
                            continue
                        name = chunk["type"]
                        fields = {k: v for k, v in chunk.items() if k != "type"}
                        if name == "token":
                            if first_token_ms is None:
                                first_token_ms = int((time.monotonic() - t0) * 1000)
                            fields.setdefault("draft_version", draft_version)
                        elif name == "draft_reset":
                            draft_version = fields["draft_version"]
                        elif name == "node_start":
                            current_node = fields["node"]
                        elif name == "node_end":
                            current_node = None
                        elif name == "final":
                            usage = tracker.total
                            fields.update(
                                latency_ms=int((time.monotonic() - t0) * 1000),
                                first_token_ms=first_token_ms,
                                demo_replay=usage.cached_calls > 0,
                                usage=usage,
                            )
                        yield make(EVENT_MODELS[name], **fields)
        except TimeoutError:
            if not cm.expired():
                raise
            yield make(
                ErrorEvent,
                code="run_timeout",
                message=f"The run exceeded {deps.run_timeout_s:g} s.",
                retryable=True,
                node=current_node,
            )
            yield make(DoneEvent, status="error")
            return
        if sink.state is not None:
            sink.final = sink.state.get("final")
        status = "ok"
    except asyncio.CancelledError:
        sink.status = "cancelled"
        raise
    except Exception as exc:
        code, message, retryable = map_error(exc)
        if code == "internal_error":
            log.exception("agent run %s failed", run_id)
        else:
            log.warning("agent run %s failed: %s %s", run_id, code, type(exc).__name__)
        yield make(ErrorEvent, code=code, message=message, retryable=retryable, node=current_node)
    sink.status = status
    yield make(DoneEvent, status="ok" if status == "ok" else "error")


async def run_agent(
    question: str,
    history: list[ChatTurn] | None,
    options: ChatOptions | None,
    deps: AgentDeps,
) -> AsyncIterator[SseEnvelope]:
    """Yield the typed events of one agent run (API.md section 4, agent mode)."""
    async for ev in _drive(question, history, options, deps, RunResult()):
        yield ev


async def collect_run(
    question: str,
    history: list[ChatTurn] | None,
    options: ChatOptions | None,
    deps: AgentDeps,
) -> RunResult:
    """Run to completion and return events + FinalAnswer (what the eval runner needs)."""
    sink = RunResult()
    async for _ in _drive(question, history, options, deps, sink):
        pass
    return sink
