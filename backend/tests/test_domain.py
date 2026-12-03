import shutil
from pathlib import Path

import pytest
import yaml

from app.cli import main
from app.config import Settings
from app.domain.check import FLOAT8_OID, QueryProbe, compare_probe, probe_params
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
    assert main(["check-domain", "--no-db"]) == 0
    assert "OK" in capsys.readouterr().out
    assert main(["check-domain", "--no-db", "--domain", "nope"]) == 1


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


# ---- T34: full validator -------------------------------------------------------------


def _q(d, name="kpi_open_events"):
    return d["queries"][name]


@pytest.mark.parametrize(
    ("sql", "match"),
    [
        ("select 1 as value; select 2", r"must not contain ';'"),
        ("update incidents set status = 'open'", "select or with"),
        (
            "with x as (delete from incidents returning 1) select count(*)::float8 as value from x",
            "forbidden token",
        ),
        ("select 1::float8 as value -- hi", "forbidden token"),
        ("select %(nope)s::float8 as value", "undeclared placeholders"),
    ],
)
def test_rejects_bad_sql(pack_root, sql, match):
    _edit(pack_root, lambda d: _q(d).update(sql=sql))
    with pytest.raises(DomainError, match=match):
        load_domain("manufacturing", pack_root)


def test_rejects_declared_as_of_param(pack_root):
    def edit(d):
        _q(d)["params"] = {"as_of": {"type": "str"}}

    _edit(pack_root, edit)
    with pytest.raises(DomainError, match="reserved"):
        load_domain("manufacturing", pack_root)


def test_rejects_unused_param(pack_root):
    def edit(d):
        _q(d)["params"] = {"extra": {"type": "int", "default": 1}}

    _edit(pack_root, edit)
    with pytest.raises(DomainError, match="declared but not used"):
        load_domain("manufacturing", pack_root)


def test_rejects_chart_column_not_returned(pack_root):
    _edit(pack_root, lambda d: d["charts"][0].update(x="nope"))
    with pytest.raises(DomainError, match="not returned"):
        load_domain("manufacturing", pack_root)


def test_rejects_bad_kpi_shape(pack_root):
    _edit(pack_root, lambda d: _q(d).update(returns=["value", "other"]))
    with pytest.raises(DomainError, match="must return"):
        load_domain("manufacturing", pack_root)


def test_rejects_entity_label_field_not_returned(pack_root):
    _edit(pack_root, lambda d: d["entities"][0].update(label_template="{id} {ghost}"))
    with pytest.raises(DomainError, match="ghost"):
        load_domain("manufacturing", pack_root)


def test_shipped_pack_has_required_queries():
    q = load_domain("manufacturing").pack.queries
    for name in (
        "incidents_by_line",
        "downtime_by_machine",
        "downtime_share_by_machine",
        "incidents_by_machine",
        "open_incidents",
        "last_incident_for_machine",
        "mttr_by_line",
        "signal_series",
        "incident_detail",
        "machine_detail",
    ):
        assert name in q


def test_retrieval_thresholds_unchanged():
    r = load_domain("manufacturing").pack.agent.retrieval
    assert (r.min_similarity, r.strong_similarity) == (0.62, 0.75)


def test_compare_probe_flags_returns_mismatch():
    spec = load_domain("manufacturing").pack.queries["downtime_by_machine"]
    ok = QueryProbe(columns=[("machine_id", 25), ("downtime_min", FLOAT8_OID)], kpi_rows=None)
    assert compare_probe("q", spec, ok, is_kpi=False) == []
    bad = QueryProbe(columns=[("machine_id", 25), ("minutes", FLOAT8_OID)], kpi_rows=None)
    [err] = compare_probe("q", spec, bad, is_kpi=False)
    assert "returns" in err and "minutes" in err


def test_compare_probe_kpi_rules():
    spec = load_domain("manufacturing").pack.queries["kpi_open_events"]
    wrong_type = QueryProbe(columns=[("value", 23)], kpi_rows=1)
    assert any("float8" in e for e in compare_probe("k", spec, wrong_type, is_kpi=True))
    many = QueryProbe(columns=[("value", FLOAT8_OID)], kpi_rows=2)
    assert any("exactly one row" in e for e in compare_probe("k", spec, many, is_kpi=True))


def test_probe_params_bind_typed_values_and_as_of():
    spec = load_domain("manufacturing").pack.queries["incidents_by_line"]
    p = probe_params(spec)
    assert p["line"] == 1 and p["days"] == 30 and "as_of" in p


def test_cli_check_domain_without_database_url_fails(monkeypatch, capsys):
    monkeypatch.setattr("app.cli.get_settings", lambda: Settings(_env_file=None, database_url=""))
    assert main(["check-domain"]) == 1
    assert "DATABASE_URL" in capsys.readouterr().err


@pytest.mark.db
def test_check_domain_against_live_db():
    assert main(["check-domain"]) == 0
