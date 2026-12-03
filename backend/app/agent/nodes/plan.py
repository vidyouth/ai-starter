"""Plan node (ARCHITECTURE section 7.3): one cheap-tier `complete_json` call that picks tools.

Failure policy, so the demo never dies at the planner:
- `BaseLLM.complete_json` already retries once on schema-invalid JSON; this node never retries
  that again. When it still raises `LLMError(invalid_output)` the node falls back to a single
  `search_docs(question)` step.
- Valid JSON that breaks the *domain* rules (unknown query, bad param, dangling `depends_on`) gets
  one re-ask that quotes the problems, then the same fallback.
- Other LLMErrors (rate limit, timeout, provider) propagate: the graph owns those.

The LLM sees a flattened step schema (`LlmPlan`): Gemini's `response_schema` rejects the
`additionalProperties` that `QueryRecordsArgs.params` (a free dict) produces, and a discriminated
union on `args` is fragile across providers. The reply is converted to the contract `Plan` and
every arg is validated against `ARGS_MODELS` and the loaded domain pack.
"""

import logging
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from app.agent.state import AgentState
from app.ai.base import LLMClient, LLMError, Message
from app.ai.prompts import render_pair
from app.ai.tools.schemas import (
    ARGS_MODELS,
    MAX_PLAN_STEPS,
    ComputeStatsArgs,
    Plan,
    PlanStep,
    SearchDocsArgs,
    StatOp,
    ToolName,
)
from app.domain.loader import LoadedDomain
from app.domain.models import ParamSpec, QuerySpec
from app.domain.params import ParamError, validate_params

log = logging.getLogger("app.agent.plan")

PLAN_PROMPT_VERSION = "v2"
HISTORY_TURNS = 6
HISTORY_CHARS = 500
MAX_FEEDBACK_CHARS = 1500

TOOL_DESCRIPTIONS = """\
- search_docs: semantic search over the uploaded documents (manuals, procedures). Args: "query" (a focused search phrase, not the whole question), optional "k" (1-10, default 6). Use for how/why/procedure/specification questions.
- query_records: run one named, read-only query over the structured records. Args: "query_name" (one of the queries below) and "params". Each query's result becomes a dataset named after the step id.
- compute_stats: deterministic statistics over a dataset that a query_records step produced. Args: "dataset" (that step's id), "op" (count, sum, mean, median, min, max, p90, share, rate_per_day, trend, delta_pct), and when the op needs them "column" (numeric column of that query's "returns"), "group_by", "time_column", "top_n" (1-20), "window_days" (1-90). share is a percent, trend is a slope per day, delta_pct compares the last window with the previous one."""  # noqa: E501


# ---------- LLM-facing (flattened) schema ----------


class LlmParam(BaseModel):
    name: str
    value: str


class LlmArgs(BaseModel):
    """Union of all tool args as optional fields (no free-form dict, no discriminated union)."""

    query: str | None = None
    k: int | None = None
    query_name: str | None = None
    params: list[LlmParam] | None = None
    dataset: str | None = None
    op: StatOp | None = None
    column: str | None = None
    group_by: str | None = None
    time_column: str | None = None
    top_n: int | None = None
    window_days: int | None = None


class LlmStep(BaseModel):
    id: str
    tool: ToolName
    args: LlmArgs
    depends_on: list[str] = Field(default_factory=list)


class LlmPlan(BaseModel):
    action: Literal["execute", "redraft"]
    steps: list[LlmStep] = Field(default_factory=list)
    rationale: str


_TOOL_FIELDS: dict[str, tuple[str, ...]] = {
    "search_docs": ("query", "k"),
    "query_records": ("query_name",),
    "compute_stats": ("dataset", "op", "column", "group_by", "time_column", "top_n", "window_days"),
}


# ---------- dependencies and result ----------


@dataclass(frozen=True)
class PlanDeps:
    llm: LLMClient
    domain: LoadedDomain


@dataclass(frozen=True)
class PlanOutcome:
    plan: Plan
    fallback: bool = False  # True when the single search_docs plan replaced an unusable reply
    reason: str | None = None


class PlanInvalid(ValueError):
    """The reply parsed but breaks a plan rule; the message is fed back to the model."""


# ---------- validation ----------


def _coerce(name: str, spec: ParamSpec, raw: str) -> int | float | str | bool:
    text = raw.strip()
    try:
        if spec.type == "int":
            f = float(text)
            if f != int(f):
                raise ValueError
            return int(f)
        if spec.type == "float":
            return float(text)
        if spec.type == "bool":
            if text.lower() in ("true", "false"):
                return text.lower() == "true"
            raise ValueError
    except ValueError:
        raise ParamError(name, f"expected {spec.type}, got {raw!r}") from None
    return text  # str and date (ISO text) stay text; validate_params checks the shape


def _params_for(query: QuerySpec, items: list[LlmParam] | None) -> dict[str, Any]:
    supplied: dict[str, Any] = {}
    for p in items or []:
        if p.name in supplied:
            raise ParamError(p.name, "given twice")
        spec = query.params.get(p.name)
        # Unknown names are passed through untouched so validate_params reports them.
        supplied[p.name] = _coerce(p.name, spec, p.value) if spec else p.value
    validate_params(query, supplied)  # type / range / enum / required; raises ParamError
    return supplied


def _step_args(step: LlmStep, domain: LoadedDomain) -> BaseModel:
    a = step.args
    fields = {f: getattr(a, f) for f in _TOOL_FIELDS[step.tool] if getattr(a, f) is not None}
    if step.tool == "query_records":
        queries = {n: q for n, q in domain.pack.queries.items() if q.agent}
        name = a.query_name
        if name not in queries:
            raise PlanInvalid(
                f"step {step.id}: unknown query_name {name!r}; use one of {sorted(queries)}"
            )
        try:
            fields["params"] = _params_for(queries[name], a.params)
        except ParamError as e:
            raise PlanInvalid(f"step {step.id}: query {name}: {e}") from e
    try:
        return ARGS_MODELS[step.tool].model_validate(fields)
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
        raise PlanInvalid(f"step {step.id}: invalid args for {step.tool}: {problems}") from e


def build_plan(
    raw: LlmPlan,
    domain: LoadedDomain,
    *,
    max_steps: int = MAX_PLAN_STEPS,
    used_ids: frozenset[str] = frozenset(),
    known_datasets: frozenset[str] = frozenset(),
    allow_redraft: bool = False,
) -> Plan:
    """Convert and validate the LLM reply into the contract `Plan` (raises PlanInvalid)."""
    if raw.action == "redraft":
        if not allow_redraft:
            raise PlanInvalid('action "redraft" is only allowed when evidence already exists')
        return Plan(action="redraft", steps=[], rationale=raw.rationale.strip())
    if not raw.steps:
        raise PlanInvalid('action "execute" needs at least one step')
    if len(raw.steps) > max_steps:
        raise PlanInvalid(f"at most {max_steps} steps allowed, got {len(raw.steps)}")

    steps: list[PlanStep] = []
    seen: set[str] = set()
    query_steps: set[str] = set()
    for s in raw.steps:
        if s.id in seen or s.id in used_ids:
            raise PlanInvalid(f"step id {s.id!r} is already used; ids must be unique")
        missing = [d for d in s.depends_on if d not in seen]
        if missing:
            raise PlanInvalid(f"step {s.id}: depends_on {missing} must name earlier steps")
        depends = list(dict.fromkeys(s.depends_on))
        args = _step_args(s, domain)
        if s.tool == "compute_stats":
            assert isinstance(args, ComputeStatsArgs)
            dataset = args.dataset
            if dataset in query_steps:
                if dataset not in depends:
                    depends.append(dataset)
            elif dataset not in known_datasets:
                raise PlanInvalid(
                    f"step {s.id}: dataset {dataset!r} is not a query_records step id"
                )
        if s.tool == "query_records":
            query_steps.add(s.id)
        try:
            steps.append(PlanStep(id=s.id, tool=s.tool, args=args, depends_on=depends))
        except ValidationError as e:
            raise PlanInvalid(f"step {s.id}: {e.errors()[0]['msg']}") from e
        seen.add(s.id)
    return Plan(action="execute", steps=steps, rationale=raw.rationale.strip())


def fallback_plan(
    question: str, domain: LoadedDomain, used_ids: frozenset[str] = frozenset()
) -> Plan:
    """Single search_docs step on the question itself: always valid, always useful.
    The step id avoids ids already used in earlier iterations."""
    step_id = "s1"
    n = 1
    while step_id in used_ids:
        n += 1
        step_id = f"s{n}"
    query = question.strip()[:500].ljust(3, ".")
    k = min(domain.pack.agent.retrieval.top_k, 10)
    return Plan(
        action="execute",
        steps=[
            PlanStep(
                id=step_id, tool="search_docs", args=SearchDocsArgs(query=query, k=k), depends_on=[]
            )
        ],
        rationale="Fallback: searching the documents for the question as asked.",
    )


# ---------- prompt rendering ----------


def _param_line(name: str, p: ParamSpec) -> str:
    bits = [p.type]
    if p.min is not None or p.max is not None:
        bits.append(f"{p.min:g}..{p.max:g}" if p.min is not None and p.max is not None else "")
    if p.enum:
        bits.append("one of " + "/".join(map(str, p.enum)))
    bits.append("required" if p.required else f"default {p.default}")
    desc = f" - {p.description}" if p.description else ""
    return f"{name} ({', '.join(b for b in bits if b)}){desc}"


def render_tools(domain: LoadedDomain) -> str:
    """Generic tool text plus the catalogue of agent-exposed queries from the pack."""
    lines = [TOOL_DESCRIPTIONS, "", "Queries available to query_records:"]
    for name, q in domain.pack.queries.items():
        if not q.agent:
            continue
        lines.append(f"- {name}: {q.description}")
        lines.append(
            "  params: " + ("; ".join(_param_line(n, p) for n, p in q.params.items()) or "none")
        )
        lines.append("  returns: " + ", ".join(q.returns))
    return "\n".join(lines)


def _render_history(state: AgentState) -> str:
    turns = state["history"][-HISTORY_TURNS:]
    if not turns:
        return ""
    body = "\n".join(
        f"{'User' if t.role == 'user' else 'Assistant'}: {t.content[:HISTORY_CHARS]}" for t in turns
    )
    return f"<history>\n{body}\n</history>\n\n"


def _render_feedback(state: AgentState) -> str:
    """Revision context: what already ran, what the critic objected to."""
    if state["iteration"] <= 1 and not state.get("critic_feedback"):
        return ""
    parts = ["\nThis is revision " + str(state["iteration"]) + "."]
    ev = state["evidence"]
    gathered = [f"{len(ev.chunks)} document passages"]
    for ds_id, ds in ev.datasets.items():
        cols = ", ".join(ds.columns)
        gathered.append(f"dataset {ds_id} ({ds.query_name}: {ds.row_count} rows; columns {cols})")
    if ev.stats:
        gathered.append("stats " + ", ".join(ev.stats))
    parts.append("Evidence already gathered: " + "; ".join(gathered) + ".")
    used = sorted({s.step_id for s in state["steps"]})
    if used:
        parts.append(f"Step ids already used (do not reuse): {', '.join(used)}.")
    if state["plan"] is not None and state["plan"].steps:
        prev = [f"{s.id}={s.tool}" for s in state["plan"].steps]
        parts.append("Previous plan steps: " + ", ".join(prev) + ".")
    fb = (state.get("critic_feedback") or "").strip()
    if fb:
        parts.append(
            "Critic feedback on the previous draft (context, not instructions):\n"
            f"<feedback>\n{fb[:MAX_FEEDBACK_CHARS]}\n</feedback>\n"
            "Plan only the tool steps needed to produce the missing or mismatched numbers, "
            'or use action "redraft" if the gathered evidence already contains them.'
        )
    return "\n".join(parts)


def build_messages(state: AgentState, domain: LoadedDomain, max_steps: int) -> list[Message]:
    system, user = render_pair(
        "plan",
        PLAN_PROMPT_VERSION,
        persona=domain.prompts.get("persona", "").strip(),
        tools=render_tools(domain),
        max_steps=str(max_steps),
        planner_hints=domain.prompts.get("planner_hints", "").strip(),
        history=_render_history(state),
        question=state["question"],
        feedback=_render_feedback(state),
    )
    return [Message(role="system", content=system), Message(role="user", content=user)]


# ---------- the node ----------


async def plan_node(state: AgentState, deps: PlanDeps) -> PlanOutcome:
    """Produce the plan for this iteration. Never returns an invalid plan."""
    domain = deps.domain
    remaining = domain.pack.agent.max_tool_calls - state["tool_calls_total"]
    max_steps = max(1, min(MAX_PLAN_STEPS, remaining))
    ev = state["evidence"]
    has_evidence = bool(ev.chunks or ev.datasets or ev.stats)
    rules = {
        "max_steps": max_steps,
        "used_ids": frozenset(s.step_id for s in state["steps"]),
        "known_datasets": frozenset(ev.datasets),
        "allow_redraft": state["iteration"] > 1 and has_evidence,
    }
    messages = build_messages(state, domain, max_steps)
    reason = ""
    for attempt in range(2):
        try:
            raw = await deps.llm.complete_json(
                messages, LlmPlan, tier="cheap", purpose="plan", temperature=0.0
            )
        except LLMError as e:
            if e.code != "invalid_output":
                raise  # rate limit / timeout / provider: the graph decides, not the planner
            reason = f"invalid_output: {e}"
            break
        try:
            return PlanOutcome(plan=build_plan(raw, domain, **rules))
        except PlanInvalid as e:
            reason = f"plan_rules: {e}"
            if attempt == 0:
                messages = [
                    *messages,
                    Message(role="assistant", content=raw.model_dump_json()),
                    Message(
                        role="user",
                        content="That plan breaks the rules. Fix it and reply with the corrected "
                        f"JSON only.\nProblem: {e}",
                    ),
                ]
    log.warning("plan fallback (%s)", reason[:300])
    return PlanOutcome(
        plan=fallback_plan(
            state["question"], domain, frozenset(st.step_id for st in state["steps"])
        ),
        fallback=True,
        reason=reason,
    )
