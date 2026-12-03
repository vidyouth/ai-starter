"""T41: verdict/action/feedback and confidence (ARCHITECTURE 7.4-7.5). Pure, no LLM."""

import pytest

from app.agent.confidence import compute_confidence
from app.agent.critic.verdict import build_feedback, decide_action, run_critic
from app.agent.state import CriticReport, Evidence, NumberMismatch
from app.ai.tools.schemas import SearchDocsResult
from tests.agent.test_critic_numbers import chunk, stat

MIN, STRONG = 0.62, 0.75


def evidence(sim: float = 0.81, with_stat: bool = True) -> Evidence:
    ev = Evidence()
    c = chunk("S1", "Inspect every 30 min.")
    c.similarity = sim
    ev.add_search(SearchDocsResult(chunks=[c], max_similarity=sim, dropped_below_threshold=0))
    if with_stat:
        ev.add_stat(stat("K1", 124.0, unit="min"))
    return ev


def report(**kw: object) -> CriticReport:
    base: dict[str, object] = dict(
        iteration=1,
        verdict="pass",
        numbers_checked=5,
        numbers_verified=5,
        action="accept",
    )
    base.update(kw)
    return CriticReport(**base)  # type: ignore[arg-type]


# ---------- verdict / action ----------


def test_pass_path_accepts() -> None:
    out = run_critic("Mean is 124 min [K1].", evidence(), iteration=1)
    assert out.report.verdict == "pass"
    assert out.report.action == "accept"
    assert out.feedback is None
    assert (out.report.numbers_checked, out.report.numbers_verified) == (1, 1)


def test_fail_replans_with_example_feedback() -> None:
    out = run_critic("Mean is 186 min [K1].", evidence(), iteration=1)
    assert out.report.verdict == "fail"
    assert out.report.action == "replan"
    assert out.feedback == (
        "Unsupported: '186 min' (closest K1=124.0). "
        "Either call a tool that produces it or use the evidence value."
    )


def test_give_up_at_iteration_limit() -> None:
    out = run_critic("Mean is 186 min [K1].", evidence(), iteration=3, max_iterations=3)
    assert out.report.action == "give_up"
    assert out.feedback is None


def test_replan_below_limit_custom_max() -> None:
    out = run_critic("Mean is 186 min [K1].", evidence(), iteration=2, max_iterations=3)
    assert out.report.action == "replan"


def test_invalid_ref_fails() -> None:
    out = run_critic("Mean is 124 min [K9].", evidence(), iteration=1)
    assert out.report.verdict == "fail"
    assert out.report.invalid_refs == ["K9"]
    assert out.feedback is not None and "Unknown references: K9" in out.feedback


def test_missing_citations_fails() -> None:
    out = run_critic("Mean is 124 min.", evidence(), iteration=1)
    assert out.report.missing_citations is True
    assert out.report.verdict == "fail"
    assert out.feedback is not None and "without any citation" in out.feedback


def test_no_numbers_no_markers_passes() -> None:
    out = run_critic("Nothing to report.", evidence(), iteration=1)
    assert out.report.verdict == "pass"


def test_observe_only_never_replans_but_keeps_verdict() -> None:
    out = run_critic("Mean is 186 min [K1].", evidence(), iteration=1, enforced=False)
    assert out.report.verdict == "fail"
    assert out.report.action == "accept"
    assert out.report.enforced is False
    assert out.feedback is None


@pytest.mark.parametrize(
    ("verdict", "iteration", "expected"),
    [
        ("pass", 1, "accept"),
        ("pass", 3, "accept"),
        ("fail", 1, "replan"),
        ("fail", 2, "replan"),
        ("fail", 3, "give_up"),
        ("fail", 4, "give_up"),
    ],
)
def test_decide_action_table(verdict: str, iteration: int, expected: str) -> None:
    assert decide_action(verdict, iteration, 3) == expected


def test_feedback_truncates_long_lists() -> None:
    ms = [
        NumberMismatch(value=str(i), context="", closest_value=None, closest_ref=None)
        for i in range(7)
    ]
    text = build_feedback(ms)
    assert text is not None and "and 2 more" in text and "no similar value" in text


def test_feedback_none_when_clean() -> None:
    assert build_feedback([]) is None


# ---------- confidence ----------


def conf(answer: str, ev: Evidence, rep: CriticReport | None, version: int = 1, **kw: object):
    return compute_confidence(
        answer=answer,
        evidence=ev,
        report=rep,
        draft_version=version,
        min_similarity=MIN,
        strong_similarity=STRONG,
        **kw,  # type: ignore[arg-type]
    )


def test_confidence_high_when_everything_verified() -> None:
    c = conf("Mean 124 min [K1] [S1].", evidence(sim=0.9), report())
    assert c.band == "high" and c.score == 1.0
    assert c.components.retrieval == 1.0 and c.components.critic == 1.0
    assert c.components.data is None  # no query_records step ran
    assert c.revisions == 0 and c.unverified_cap is False


def test_explanation_format_one_revision() -> None:
    c = conf("x [S1]", evidence(sim=0.81), report(), version=2)
    assert c.explanation == "5/5 numbers verified · sources 0.81 avg similarity · 1 revision"


def test_explanation_plural_revisions() -> None:
    c = conf("x [S1]", evidence(), report(), version=3)
    assert c.explanation.endswith("2 revisions")


@pytest.mark.parametrize("n", [0, 1, 2, 3])
def test_revisions_factor(n: int) -> None:
    c = conf("x [S1]", evidence(sim=0.9), report(), version=1 + n)
    assert c.score == pytest.approx(round(0.9**n, 3))


def test_fail_caps_at_035() -> None:
    rep = report(verdict="fail", numbers_verified=4, action="give_up")
    c = conf("x [S1]", evidence(sim=0.9), rep)
    assert c.score == 0.35 and c.band == "low" and c.unverified_cap is True
    assert c.explanation.endswith("unverified")


def test_refused_is_zero_low() -> None:
    c = conf("", evidence(sim=0.3), None, refused=True)
    assert c.score == 0.0 and c.band == "low"


def test_na_components_renormalised() -> None:
    # only retrieval (r=0.5) and critic (c=1.0) apply: (0.35*0.5 + 0.4*1) / 0.75
    ev = evidence(sim=0.685, with_stat=False)
    c = conf("x [S1]", ev, report())
    assert c.components.retrieval == 0.5
    assert c.score == pytest.approx(round((0.35 * 0.5 + 0.4) / 0.75, 3))


def test_only_critic_applies_without_search() -> None:
    c = conf("x", Evidence(), report())
    assert c.components.retrieval is None and c.score == 1.0
    assert "sources" not in c.explanation


def test_invalid_refs_zero_critic_component() -> None:
    c = conf("x [S1]", evidence(), report(invalid_refs=["S9"], verdict="fail"))
    assert c.components.critic == 0.0


def test_missing_citations_factor() -> None:
    c = conf("x", Evidence(), report(missing_citations=True, verdict="fail"))
    assert c.components.critic == 0.8


def test_partial_verification_ratio() -> None:
    c = conf("x", Evidence(), report(numbers_checked=4, numbers_verified=3))
    assert c.components.critic == 0.75


def test_no_critic_report_gives_na() -> None:
    c = conf("x [S1]", evidence(sim=0.9), None)
    assert c.components.critic is None and c.score == 1.0


def test_band_boundaries() -> None:
    assert conf("x", Evidence(), report(numbers_checked=4, numbers_verified=3)).band == "high"
    assert conf("x", Evidence(), report(numbers_checked=2, numbers_verified=1)).band == "medium"
    assert conf("x", Evidence(), report(numbers_checked=4, numbers_verified=1)).band == "low"
