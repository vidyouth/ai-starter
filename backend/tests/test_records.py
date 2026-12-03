import os
from datetime import UTC, date, datetime
from decimal import Decimal

import psycopg.errors
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.records import get_runner
from app.config import Settings, get_settings
from app.db.pool import create_pool
from app.db.repos.records import RecordsRepo
from app.domain.loader import load_domain
from app.domain.models import ParamSpec, QuerySpec
from app.domain.params import ParamError, validate_params
from app.main import create_app


class FakeRunner:
    def __init__(self, rows: list[dict] | None = None, exc: Exception | None = None) -> None:
        self.rows = rows if rows is not None else [{"id": "INC-1", "line": 3}]
        self.exc = exc
        self.calls: list[tuple[str, dict, int]] = []

    async def run_readonly(self, sql, params, limit):
        self.calls.append((sql, params, limit))
        if self.exc:
            raise self.exc
        return (list(self.rows[0]) if self.rows else []), self.rows[:limit]


def _client(runner: FakeRunner):
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    app.dependency_overrides[get_runner] = lambda: runner
    return TestClient(app)


def test_list_queries_has_no_sql_and_describes_params():
    with _client(FakeRunner()) as c:
        r = c.get("/api/records/queries")
    assert r.status_code == 200
    items = {i["name"]: i for i in r.json()}
    assert "incidents_by_line" in items
    assert all("sql" not in i for i in items.values())
    line = next(p for p in items["incidents_by_line"]["params"] if p["name"] == "line")
    assert line == {
        "name": "line", "type": "int", "required": True, "default": None, "min": 1.0,
        "max": 9.0, "enum": None, "description": "production line number",
    }  # fmt: skip


def test_post_happy_path_applies_defaults_and_injects_as_of():
    runner = FakeRunner()
    with _client(runner) as c:
        r = c.post("/api/records/incidents_by_line", json={"params": {"line": 3}})
    assert r.status_code == 200
    body = r.json()
    assert body["dataset"] == "api" and body["query_name"] == "incidents_by_line"
    assert body["rows"] == [{"id": "INC-1", "line": 3}] and body["truncated"] is False
    assert body["id_column"] == "id" and body["row_count"] == 1
    _, bound, _ = runner.calls[0]
    assert bound["line"] == 3 and bound["days"] == 30 and bound["limit"] == 100
    assert isinstance(bound["as_of"], datetime)


def test_unknown_query_is_404_query_not_allowed():
    with _client(FakeRunner()) as c:
        r = c.post("/api/records/drop_table", json={"params": {}})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "query_not_allowed"


@pytest.mark.parametrize(
    "params",
    [
        {"line": 99},  # above max
        {"line": 0},  # below min
        {"line": "3"},  # wrong type
        {"line": True},  # bool is not an int
        {},  # required missing
        {"line": 3, "bogus": 1},  # unknown
        {"line": 3, "as_of": "2020-01-01"},  # reserved
    ],
)
def test_bad_params_are_422(params):
    runner = FakeRunner()
    with _client(runner) as c:
        r = c.post("/api/records/incidents_by_line", json={"params": params})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    assert runner.calls == []


def test_as_of_beside_params_is_422():
    with _client(FakeRunner()) as c:
        r = c.post("/api/records/incidents_by_line", json={"params": {"line": 3}, "as_of": "x"})
    assert r.status_code == 422


def test_row_cap_and_truncated_flag():
    runner = FakeRunner(rows=[{"id": f"INC-{i}"} for i in range(250)])
    with _client(runner) as c:
        r = c.post("/api/records/incidents_by_line", json={"params": {"line": 3}})
    body = r.json()
    assert runner.calls[0][2] == 201  # asks for cap + 1 to detect truncation
    assert body["row_count"] == 200 and len(body["rows"]) == 200 and body["truncated"] is True


def test_exactly_cap_rows_is_not_truncated():
    runner = FakeRunner(rows=[{"id": f"INC-{i}"} for i in range(200)])
    with _client(runner) as c:
        body = c.post("/api/records/incidents_by_line", json={"params": {"line": 3}}).json()
    assert body["row_count"] == 200 and body["truncated"] is False


def test_values_are_json_scalars():
    runner = FakeRunner(
        rows=[{"t": datetime(2026, 1, 2, tzinfo=UTC), "d": date(2026, 1, 2), "n": Decimal("1.5")}]
    )
    with _client(runner) as c:
        r = c.post("/api/records/incidents_by_line", json={"params": {"line": 3}})
    row = r.json()["rows"][0]
    assert row == {"t": "2026-01-02T00:00:00+00:00", "d": "2026-01-02", "n": 1.5}


def test_statement_timeout_maps_to_504():
    with _client(FakeRunner(exc=psycopg.errors.QueryCanceled())) as c:
        r = c.post("/api/records/incidents_by_line", json={"params": {"line": 3}})
    assert r.status_code == 504


def test_no_database_is_503():
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    with TestClient(app) as c:
        r = c.post("/api/records/incidents_by_line", json={"params": {"line": 3}})
    assert r.status_code == 503 and r.json()["error"]["code"] == "db_unavailable"


# ---- enum / date param types (domain model + validation) ----


def _spec(**params: ParamSpec) -> QuerySpec:
    return QuerySpec(
        sql="select %(x)s as v", returns=["v"], params=params
    )  # fmt: skip


def test_enum_param():
    q = _spec(x=ParamSpec(type="str", enum=["a", "b"], default="a"))
    assert validate_params(q, {})["x"] == "a"
    assert validate_params(q, {"x": "b"})["x"] == "b"
    with pytest.raises(ParamError):
        validate_params(q, {"x": "c"})


def test_date_param_parses_iso():
    q = _spec(x=ParamSpec(type="date", required=True))
    assert validate_params(q, {"x": "2026-03-04"})["x"] == date(2026, 3, 4)
    with pytest.raises(ParamError):
        validate_params(q, {"x": "03/04/2026"})


@pytest.mark.parametrize(
    "kwargs",
    [
        {"type": "str", "enum": ["a"], "default": "z"},
        {"type": "int", "enum": ["a"]},
        {"type": "date", "default": "not-a-date"},
        {"type": "str", "min": 1},
        {"type": "int", "min": 5, "max": 1},
    ],
)
def test_param_spec_rejects_inconsistent(kwargs):
    with pytest.raises(ValidationError):
        ParamSpec(**kwargs)


def test_manufacturing_pack_still_loads():
    assert load_domain("manufacturing").pack.queries


# ---- real database (DATABASE_URL_TEST) ----


@pytest.fixture
async def repo():
    pool = create_pool(os.environ["DATABASE_URL_TEST"])
    assert pool is not None
    await pool.open(wait=True)
    try:
        yield RecordsRepo(pool), pool
    finally:
        await pool.close()


@pytest.mark.db
async def test_executor_cannot_write(repo):
    r, pool = repo
    insert = "insert into incidents (id) values ('ZZ-WRITE') returning id"
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        await r.run_readonly(f"with x as ({insert}) select * from x", {}, 10)
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        await r.run_readonly("create temp table zz (a int)", {}, 1)
    # the connection goes back to the pool writable again and no row leaked
    async with pool.connection() as conn:
        cur = await conn.execute("show transaction_read_only")
        assert (await cur.fetchone())[0] == "off"
        cur = await conn.execute("select count(*) from incidents where id = 'ZZ-WRITE'")
        assert (await cur.fetchone())[0] == 0
        await conn.rollback()


@pytest.mark.db
async def test_executor_timeout(repo):
    r, _ = repo
    with pytest.raises(psycopg.errors.QueryCanceled):
        await r.run_readonly("select pg_sleep(5)", {}, 1)


@pytest.mark.db
async def test_real_query_end_to_end():
    app = create_app()
    s = Settings(_env_file=None, database_url=os.environ["DATABASE_URL_TEST"])
    app.dependency_overrides[get_settings] = lambda: s
    with TestClient(app) as c:
        r = c.post("/api/records/incidents_by_line", json={"params": {"line": 3, "days": 90}})
    assert r.status_code == 200
    assert r.json()["columns"][0] == "id"
