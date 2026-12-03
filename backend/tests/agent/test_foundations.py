"""T39: agent models validate every example payload in docs/API.md (sections 4 and 9), prompt
templates fill cleanly, and the new core files contain no domain words."""

import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.agent.events import EVENT_MODELS, ToolResultEvent
from app.agent.state import AgentState, Evidence, FinalAnswer, initial_state
from app.ai.prompts import fill, load_prompt, placeholders, render_pair
from app.ai.tools.schemas import (
    ComputeStatsResult,
    Plan,
    PlanStep,
    QueryRecordsResult,
    SearchDocsResult,
)
from app.api.schemas import ChatRequest

FENCE = chr(10) + "`" * 3
ROOT = Path(__file__).resolve().parents[3]
API_MD = (ROOT / "docs" / "API.md").read_text(encoding="utf-8")


def _section4() -> str:
    return API_MD.split("## 4. `POST /api/chat`")[1].split("\n## 5.")[0]


def _frames() -> list[tuple[str, dict]]:
    """(event name, payload) for every `event:`/`data:` example frame in section 4. A frame's
    data may span several lines; abridged `[...]` / `{...}` placeholders become [] / null."""
    out = []
    for block in re.split(r"\n\s*\n", _section4()):
        m = re.search(r"^event: (\w+)\nid: \d+\ndata: (.*)$", block.strip(), re.S | re.M)
        if not m:
            continue
        raw = m.group(2).split(FENCE)[0].replace("[...]", "[]").replace("{...}", "null")
        out.append((m.group(1), json.loads(raw)))
    return out


def test_doc_frames_are_found() -> None:
    names = {n for n, _ in _frames()}
    assert {
        "run_start",
        "plan",
        "tool_result",
        "token",
        "critic",
        "draft_reset",
        "final",
        "done",
    } <= names


@pytest.mark.parametrize("name,payload", _frames(), ids=lambda v: v if isinstance(v, str) else "")
def test_every_api_md_event_frame_validates(name: str, payload: dict) -> None:
    model = EVENT_MODELS[name]
    event = model.model_validate(payload)
    assert event.event == name


def test_event_registry_covers_every_sse_event_name() -> None:
    declared = set(
        re.findall(
            r"(\w+): \w+Event;?", API_MD.split("export interface SseEventMap")[1].split("}")[0]
        )
    )
    assert declared == set(EVENT_MODELS)


def test_chat_request_example_validates() -> None:
    m = re.search(r"\*\*Request example\*\*\n```json\n(.*?)\n```", _section4(), re.S)
    assert m
    req = ChatRequest.model_validate(json.loads(m.group(1)))
    assert req.mode == "agent" and req.options.critic


def test_plan_example_and_args_are_discriminated_by_tool() -> None:
    plan = next(p for n, p in _frames() if n == "plan")["plan"]
    parsed = Plan.model_validate(plan)
    assert [type(s.args).__name__ for s in parsed.steps] == [
        "SearchDocsArgs",
        "QueryRecordsArgs",
        "ComputeStatsArgs",
    ]
    assert parsed.steps[0].args.k == 6  # type: ignore[union-attr]


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "Bad Id", "tool": "search_docs", "args": {"query": "abc def"}},
        {"id": "s1", "tool": "drop_table", "args": {}},
        {"id": "s1", "tool": "search_docs", "args": {"query": "ab"}},  # query min 3
        {"id": "s1", "tool": "compute_stats", "args": {"dataset": "q1", "op": "mode"}},
        {"id": "s1", "tool": "search_docs", "args": {"dataset": "q1", "op": "sum"}},  # wrong args
    ],
)
def test_plan_step_rejects_bad_input(bad: dict) -> None:
    with pytest.raises(ValidationError):
        PlanStep.model_validate(bad)


def test_plan_caps_steps_at_six() -> None:
    step = {"id": "s1", "tool": "search_docs", "args": {"query": "abc def"}, "depends_on": []}
    Plan.model_validate({"action": "execute", "steps": [step] * 6, "rationale": "r"})
    with pytest.raises(ValidationError):
        Plan.model_validate({"action": "execute", "steps": [step] * 7, "rationale": "r"})
    assert Plan.model_validate({"action": "redraft", "steps": [], "rationale": "r"}).steps == []


def test_tool_result_payloads_from_section_9_shapes() -> None:
    """The tool_result frame's preview is a StatRef-shaped payload; the other result models
    accept the shapes the doc describes."""
    frame = next(p for n, p in _frames() if n == "tool_result")
    ev = ToolResultEvent.model_validate(frame)
    assert ComputeStatsResult.model_validate(ev.preview).ref == "K1"
    SearchDocsResult.model_validate(
        {"chunks": [], "max_similarity": None, "dropped_below_threshold": 0}
    )
    QueryRecordsResult.model_validate(
        {
            "dataset": "q1",
            "query_name": "x",
            "columns": ["a"],
            "rows": [{"a": 1}],
            "row_count": 1,
            "truncated": False,
            "id_column": None,
        }
    )


def test_final_event_example_round_trips_into_final_answer_shape() -> None:
    final = next(p for n, p in _frames() if n == "final")
    FinalAnswer.model_validate(
        {
            "answer": final["answer"],
            "citations": final["citations"],
            "confidence": final["confidence"],
        }
    )


def test_evidence_refs_and_render() -> None:
    ev = Evidence()
    ev.add_dataset(
        QueryRecordsResult(
            dataset="q1",
            query_name="x",
            columns=["id", "v"],
            rows=[{"id": "A-1", "v": 5}, {"id": "A-2", "v": 7}],
            row_count=2,
            truncated=False,
            id_column="id",
        )
    )
    assert set(ev.rows) == {"A-1", "A-2"} and ev.rows["A-1"].ref == "R:A-1"
    assert ev.has_rows and ev.next_stat_ref() == 1
    text = ev.render()
    assert "[R:A-1] id=A-1; v=5" in text and "Dataset q1 (x): 2 rows" in text
    assert Evidence().render() == "(no evidence)"


def test_initial_state_has_required_keys() -> None:
    st = initial_state("r1", "why?")
    assert set(st) == set(AgentState.__annotations__)
    assert st["iteration"] == 1 and st["draft_version"] == 1


def test_prompt_templates_fill_without_leftover_slots() -> None:
    sys_p, usr_p = render_pair(
        "plan",
        persona="P",
        planner_hints="H",
        tools="T",
        max_steps="6",
        history="",
        question="Q?",
        feedback="",
    )
    assert not (placeholders(sys_p) | placeholders(usr_p))
    assert "H" in sys_p and "Q?" in usr_p
    d_sys, d_usr = render_pair(
        "draft", persona="P", revision_note="", evidence="[S1] text", question="Q?"
    )
    assert "[S1] text" in d_usr and "[S1] text" not in d_sys


def test_fill_does_not_rescan_values_and_rejects_missing() -> None:
    assert fill("a {x} b", x="{y}") == "a {y} b"
    with pytest.raises(KeyError):
        fill("a {x}")


def test_core_files_have_no_domain_words() -> None:
    forbidden = ["machine", "incident", "line 3", "capper", "filler", "conveyor", "mttr"]
    files = [
        ROOT / "backend/app/ai/tools/schemas.py",
        ROOT / "backend/app/agent/events.py",
        ROOT / "backend/app/agent/state.py",
        ROOT / "backend/app/ai/prompts/__init__.py",
    ]
    text = "\n".join(p.read_text(encoding="utf-8") for p in files)
    text += load_prompt("plan") + load_prompt("draft")
    hits = [w for w in forbidden if w in text.lower()]
    assert not hits
