"""Tools node (ARCHITECTURE section 7.3): runs the plan's steps and fills `Evidence`.

Execution is level by level (Kahn): every step whose dependencies are done runs in the same
level under `asyncio.gather`, each with its own timeout. A failing, timed-out or skipped step
becomes an error result; it never raises out of the node.

Why I/O and ref assignment are separate phases: two parallel searches must not both claim "S1".
Each level fetches concurrently, then commits sequentially in plan order, so S/K numbering is
deterministic and independent of which call returns first. The price is that `tool_result`
events of one level arrive together (in plan order) once the slowest step finishes.

`compute_stats` reads the dataset a `query_records` step stored under its step id; a
`dataset` argument naming a step of this plan counts as an implicit dependency.
"""

import asyncio
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from app.agent.events import SseEnvelope, ToolCallEvent, ToolResultEvent
from app.agent.state import AgentState, DataRef, Evidence, ToolStep
from app.ai.base import Embedder, LLMError
from app.ai.tools.compute_stats import StatsError, compute_stats
from app.ai.tools.schemas import (
    ComputeStatsArgs,
    QueryRecordsArgs,
    QueryRecordsResult,
    RetrievedChunk,
    SearchDocsArgs,
    SearchDocsResult,
    ToolName,
)
from app.ai.tools.search_docs import ChunkSearcher, build_result
from app.domain.loader import LoadedDomain
from app.domain.params import ParamError
from app.services.records import (
    InvalidParams,
    QueryNotAllowed,
    ReadOnlyRunner,
    run_query,
)

log = logging.getLogger("app.agent.tools")

TOOL_TIMEOUT_S = 10.0
PREVIEW_ROWS = 10  # API.md: query_records preview rows are truncated to 10


class Emit(Protocol):
    """Event sink; the graph adapter adds run_id, seq and ts (see ChatService `_Run.emit`)."""

    def __call__(self, cls: type[SseEnvelope], /, **fields: Any) -> Any: ...


@dataclass(frozen=True)
class ToolsDeps:
    runner: ReadOnlyRunner
    searcher: ChunkSearcher
    embedder: Embedder
    domain: LoadedDomain
    emit: Emit
    tool_timeout_s: float = TOOL_TIMEOUT_S
    now: Callable[[], datetime] | None = None  # as_of for queries (tests pin it)


@dataclass
class _Outcome:
    """Result of the I/O phase for one step, before refs are assigned."""

    ok: bool
    duration_ms: int
    error: str | None = None
    rows: list[dict[str, Any]] | None = None  # search: raw rows, before the threshold
    dataset: QueryRecordsResult | None = None  # query


@dataclass
class _Run:
    deps: ToolsDeps
    iteration: int
    budget: int
    new_steps: list[ToolStep] = field(default_factory=list)
    done: dict[str, bool] = field(default_factory=dict)  # step id -> succeeded
    executed: int = 0


# ---------- helpers ----------


def _error_code(exc: BaseException) -> str:
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, LLMError):
        return exc.code
    if isinstance(exc, QueryNotAllowed):
        return f"query_not_allowed: {exc}"
    if isinstance(exc, InvalidParams):
        return f"invalid_params: {exc}"
    if isinstance(exc, StatsError | ParamError):
        return f"invalid_args: {exc}"
    return type(exc).__name__


def _args_json(args: Any) -> dict[str, Any]:
    return args.model_dump(mode="json", exclude_none=True)


def _implicit_deps(step: Any, plan_ids: set[str]) -> set[str]:
    deps = set(step.depends_on)
    if step.tool == "compute_stats" and step.args.dataset in plan_ids:
        deps.add(step.args.dataset)
    deps.discard(step.id)
    return deps


def _levels(steps: list[Any]) -> list[list[Any]]:
    """Kahn levels in plan order. Steps in a cycle or behind an unknown id are left out; the
    caller fails them."""
    ids = {s.id for s in steps}
    deps = {s.id: _implicit_deps(s, ids) for s in steps}
    placed: set[str] = set()
    levels: list[list[Any]] = []
    remaining = list(steps)
    while remaining:
        ready = [s for s in remaining if deps[s.id] <= placed]
        if not ready:
            break
        levels.append(ready)
        placed |= {s.id for s in ready}
        remaining = [s for s in remaining if s.id not in placed]
    return levels


def _entity_for(domain: LoadedDomain, record_id: str) -> Any:
    for e in domain.pack.entities:
        if re.fullmatch(e.id_pattern, record_id):
            return e
    return None


def _label_rows(domain: LoadedDomain, ev: Evidence, added: list[DataRef]) -> None:
    """Name each new row's entity and label from the pack (id pattern, label template)."""
    for ref in added:
        stored = ev.rows.get(ref.record_id)
        if stored is None or stored.dataset != ref.dataset or stored.entity is not None:
            continue
        ent = _entity_for(domain, ref.record_id)
        if ent is None:
            continue
        stored.entity = ent.name
        try:
            stored.label = ent.label_template.format_map(stored.fields)
        except (KeyError, IndexError, ValueError):
            pass


def _merge_search(
    rows: list[dict[str, Any]], ev: Evidence, *, min_similarity: float
) -> SearchDocsResult:
    """Threshold + S refs for one search. A chunk already in evidence keeps its ref, so the same
    passage found by two searches is one source; new chunks continue the global S counter."""
    known = {str(c.chunk_id): c for c in ev.chunks.values()}
    fresh = build_result(
        [r for r in rows if str(r["id"]) not in known],
        min_similarity=min_similarity,
        ref_start=ev.next_chunk_ref(),
    )
    fresh_by_id = {str(c.chunk_id): c for c in fresh.chunks}
    chunks: list[RetrievedChunk] = []
    for r in rows:
        if float(r["similarity"]) < min_similarity:
            continue
        cid = str(r["id"])
        chunk = known.get(cid) or fresh_by_id.get(cid)
        if chunk is not None and chunk not in chunks:
            chunks.append(chunk)
    return SearchDocsResult(
        chunks=chunks,
        max_similarity=max((c.similarity for c in chunks), default=None),
        dropped_below_threshold=len(rows) - len(chunks),
    )


# ---------- phase 1: I/O (concurrent, no refs) ----------


async def _fetch_rows(args: SearchDocsArgs, deps: ToolsDeps) -> list[dict[str, Any]]:
    [vec] = await deps.embedder.embed([args.query], task="query")
    return await deps.searcher.search(
        vec,
        embedding_model=deps.embedder.model,
        k=args.k,
        doc_ids=[str(d) for d in args.doc_ids] if args.doc_ids else None,
    )


async def _execute(step: Any, deps: ToolsDeps) -> _Outcome:
    t0 = time.monotonic()

    def ms() -> int:
        return int((time.monotonic() - t0) * 1000)

    try:
        if step.tool == "search_docs":
            rows = await asyncio.wait_for(_fetch_rows(step.args, deps), deps.tool_timeout_s)
            return _Outcome(True, ms(), rows=rows)
        if step.tool == "query_records":
            args: QueryRecordsArgs = step.args
            ds = await asyncio.wait_for(
                run_query(
                    deps.runner,
                    deps.domain.pack,
                    args.query_name,
                    dict(args.params),
                    dataset=step.id,
                    now=deps.now() if deps.now else None,
                ),
                deps.tool_timeout_s,
            )
            return _Outcome(True, ms(), dataset=ds)
        return _Outcome(True, ms())  # compute_stats is pure: computed in the commit phase
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        log.warning("tool step %s (%s) failed: %s", step.id, step.tool, type(exc).__name__)
        return _Outcome(False, ms(), error=_error_code(exc))


# ---------- phase 2: commit (sequential, plan order) ----------


def _commit(step: Any, out: _Outcome, deps: ToolsDeps, ev: Evidence) -> dict[str, Any]:
    """Assign refs, store evidence, return the tool_result fields."""
    tool: ToolName = step.tool
    base: dict[str, Any] = {"step_id": step.id, "tool": tool, "duration_ms": out.duration_ms}
    if not out.ok:
        return {**base, "ok": False, "summary": f"{tool} failed", "error": out.error, "refs": []}

    if tool == "search_docs":
        assert out.rows is not None
        titles = [r["doc_title"] for r in out.rows]
        ev.nearest_sources = list(dict.fromkeys([*ev.nearest_sources, *titles]))
        sr = _merge_search(
            out.rows, ev, min_similarity=deps.domain.pack.agent.retrieval.min_similarity
        )
        ev.add_search(sr)
        top = f", max sim {sr.max_similarity:.2f}" if sr.max_similarity is not None else ""
        return {
            **base,
            "ok": True,
            "summary": f"{len(sr.chunks)} chunks{top}",
            "refs": [c.ref for c in sr.chunks],
            "preview": sr.model_dump(mode="json"),
        }

    if tool == "query_records":
        assert out.dataset is not None
        ds = out.dataset
        added = ev.add_dataset(ds)
        _label_rows(deps.domain, ev, added)
        refs = list(dict.fromkeys(r.ref for r in added))
        summary = f"{ds.row_count} rows" + (" (capped)" if ds.truncated else "")
        preview = ds.model_copy(update={"rows": ds.rows[:PREVIEW_ROWS]})
        return {
            **base,
            "ok": True,
            "summary": summary,
            "refs": refs,
            "preview": preview.model_dump(mode="json"),
        }

    args: ComputeStatsArgs = step.args
    source = ev.datasets.get(args.dataset)
    t0 = time.monotonic()
    try:
        if source is None:
            raise StatsError(f"unknown dataset '{args.dataset}'")
        stat = compute_stats(args, source.rows, ref=f"K{ev.next_stat_ref()}")
    except StatsError as exc:
        return {
            **base,
            "duration_ms": int((time.monotonic() - t0) * 1000),
            "ok": False,
            "summary": "compute_stats failed",
            "error": _error_code(exc),
            "refs": [],
        }
    ev.add_stat(stat)
    summary = stat.description if stat.groups else f"{stat.description} = {stat.value}"
    return {
        **base,
        "duration_ms": int((time.monotonic() - t0) * 1000),
        "ok": True,
        "summary": summary,
        "refs": [stat.ref],
        "preview": stat.model_dump(mode="json"),
    }


def _record(run: _Run, step: Any, fields: dict[str, Any], *, counted: bool) -> None:
    run.deps.emit(ToolResultEvent, iteration=run.iteration, **fields)
    run.done[step.id] = bool(fields["ok"])
    if counted:
        run.executed += 1
    run.new_steps.append(
        ToolStep(
            iteration=run.iteration,
            step_id=step.id,
            tool=step.tool,
            ok=bool(fields["ok"]),
            summary=fields["summary"],
            refs=list(fields.get("refs", [])),
            duration_ms=fields["duration_ms"],
            error=fields.get("error"),
        )
    )


def _skip(run: _Run, step: Any, reason: str) -> None:
    """A step that never ran (guard, failed dependency, bad graph): shown as a failed call so
    the timeline stays paired, not counted against max_tool_calls."""
    run.deps.emit(
        ToolCallEvent,
        iteration=run.iteration,
        step_id=step.id,
        tool=step.tool,
        args=_args_json(step.args),
    )
    _record(
        run,
        step,
        {
            "step_id": step.id,
            "tool": step.tool,
            "ok": False,
            "duration_ms": 0,
            "summary": f"{step.tool} skipped",
            "error": reason,
            "refs": [],
        },
        counted=False,
    )


# ---------- node ----------


async def tools_node(state: AgentState, deps: ToolsDeps) -> dict[str, Any]:
    """Execute `state["plan"]`. Returns the state update: the (mutated) evidence, the new
    ToolSteps (the `steps` reducer appends) and the running `tool_calls_total`."""
    plan = state["plan"]
    ev = state["evidence"]
    base_total = state["tool_calls_total"]
    if plan is None or plan.action != "execute" or not plan.steps:
        return {"evidence": ev, "steps": [], "tool_calls_total": base_total}

    run = _Run(
        deps=deps,
        iteration=state["iteration"],
        budget=max(0, deps.domain.pack.agent.max_tool_calls - base_total),
    )
    plan_ids = {s.id for s in plan.steps}
    levels = _levels(plan.steps)
    scheduled = {s.id for lvl in levels for s in lvl}

    for level in levels:
        runnable = []
        for step in level:
            failed_dep = next(
                (d for d in sorted(_implicit_deps(step, plan_ids)) if not run.done.get(d, False)),
                None,
            )
            if failed_dep is not None:
                _skip(run, step, f"dependency_failed: {failed_dep}")
            elif len(runnable) >= run.budget - run.executed:
                _skip(run, step, "max_tool_calls")
            else:
                runnable.append(step)
        for step in runnable:
            deps.emit(
                ToolCallEvent,
                iteration=run.iteration,
                step_id=step.id,
                tool=step.tool,
                args=_args_json(step.args),
            )
        outcomes = await asyncio.gather(*(_execute(s, deps) for s in runnable))
        for step, out in zip(runnable, outcomes, strict=True):
            fields = _commit(step, out, deps, ev)
            _record(run, step, fields, counted=True)

    for step in plan.steps:  # cycle, or a depends_on id that is not in the plan
        if step.id not in scheduled:
            unknown = sorted(d for d in _implicit_deps(step, plan_ids) if d not in plan_ids)
            _skip(run, step, f"unknown_dependency: {unknown[0]}" if unknown else "dependency_cycle")

    return {
        "evidence": ev,
        "steps": run.new_steps,
        "tool_calls_total": base_total + run.executed,
    }
