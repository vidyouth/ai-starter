import yaml

from app.cli import propose_thresholds, write_retrieval_thresholds
from app.domain.loader import DEFAULT_DOMAIN_ROOT, load_domain


def test_propose_separated_uses_midpoint_and_median() -> None:
    lo, strong = propose_thresholds([0.7, 0.72, 0.75, 0.77, 0.8], [0.45, 0.5])
    assert lo == 0.61
    assert strong == 0.75


def test_propose_overlap_sits_just_above_off_topic() -> None:
    lo, strong = propose_thresholds([0.5, 0.6, 0.7], [0.55])
    assert lo == 0.56 and strong >= lo


def test_write_only_touches_retrieval_line(tmp_path) -> None:
    p = tmp_path / "domain.yaml"
    src = (
        "agent:\n  # TODO(stub): thresholds are placeholders, x\n"
        "  retrieval: { top_k: 6, min_similarity: 0.55, strong_similarity: 0.78 }\n  other: 1\n"
    )
    p.write_text(src, encoding="utf-8")
    write_retrieval_thresholds(p, 0.62, 0.75)
    got = yaml.safe_load(p.read_text(encoding="utf-8"))["agent"]
    assert got["retrieval"] == {"top_k": 6, "min_similarity": 0.62, "strong_similarity": 0.75}
    assert got["other"] == 1 and "TODO" not in p.read_text(encoding="utf-8")


def test_manufacturing_questions_file_is_valid() -> None:
    root = load_domain("manufacturing").root
    qs = yaml.safe_load((root / "calibration_questions.yaml").read_text(encoding="utf-8"))
    assert len(qs["answerable"]) >= 10 and len(qs["off_topic"]) >= 6
    assert DEFAULT_DOMAIN_ROOT.is_dir()
