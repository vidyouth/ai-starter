import shutil
from pathlib import Path

import pytest
import yaml

from app.cli import main
from app.domain.loader import DEFAULT_DOMAIN_ROOT, DomainError, load_domain

PACK = DEFAULT_DOMAIN_ROOT / "manufacturing"


@pytest.fixture
def pack_root(tmp_path: Path) -> Path:
    shutil.copytree(PACK, tmp_path / "manufacturing")
    return tmp_path


def _edit(root: Path, fn) -> None:
    f = root / "manufacturing" / "domain.yaml"
    data = yaml.safe_load(f.read_text(encoding="utf-8"))
    fn(data)
    f.write_text(yaml.safe_dump(data), encoding="utf-8")


def test_shipped_pack_loads():
    loaded = load_domain("manufacturing")
    assert loaded.pack.branding.accent == "#B4E34E"
    assert set(loaded.prompts) == {"persona", "planner_hints", "refusal"}


def test_rejects_unknown_key(pack_root):
    _edit(pack_root, lambda d: d.update(surprise=1))
    with pytest.raises(DomainError, match="surprise"):
        load_domain("manufacturing", pack_root)


def test_rejects_missing_prompt_file(pack_root):
    (pack_root / "manufacturing" / "prompts" / "refusal.md").unlink()
    with pytest.raises(DomainError, match="refusal"):
        load_domain("manufacturing", pack_root)


@pytest.mark.parametrize("bad", ["B4E34E", "#B4E34", "#GGGGGG", "lime"])
def test_rejects_bad_accent(pack_root, bad):
    _edit(pack_root, lambda d: d["branding"].update(accent=bad))
    with pytest.raises(DomainError, match="accent"):
        load_domain("manufacturing", pack_root)


def test_rejects_unsafe_sql(pack_root):
    _edit(pack_root, lambda d: d["queries"]["kpi_open_events"].update(sql="delete from x"))
    with pytest.raises(DomainError, match="select or with"):
        load_domain("manufacturing", pack_root)


def test_rejects_unknown_query_reference(pack_root):
    _edit(pack_root, lambda d: d["kpis"][0].update(query="nope"))
    with pytest.raises(DomainError, match="unknown query reference"):
        load_domain("manufacturing", pack_root)


def test_missing_pack():
    with pytest.raises(DomainError, match="not found"):
        load_domain("does_not_exist")


def test_cli_check_domain_ok_and_fail(capsys):
    assert main(["check-domain"]) == 0
    assert "OK" in capsys.readouterr().out
    assert main(["check-domain", "--domain", "nope"]) == 1


def test_api_domain_matches_contract(client):
    r = client.get("/api/domain")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {
        "id",
        "version",
        "branding",
        "vocabulary",
        "suggested_questions",
        "kpis",
        "charts",
        "entities",
        "realtime",
        "agent",
    }
    assert body["branding"]["accent"] == "#B4E34E"
    assert set(body["agent"]) == {"min_similarity", "strong_similarity", "max_iterations"}
    assert set(body["kpis"][0]) == {"key", "label", "unit", "format", "better", "display"}
    assert set(body["charts"][0]) == {"key", "title", "type", "x", "y", "series_by"}
    text = r.text.lower()
    assert "select " not in text and "forbidden_in_core" not in text
