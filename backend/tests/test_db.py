import os

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.db.pool import create_pool
from app.db.repos.base import BaseRepo
from app.main import create_app


def test_create_pool_without_url_is_none():
    assert create_pool("") is None


def test_health_degraded_with_wrong_database_url():
    app = create_app()
    bad = Settings(
        _env_file=None,
        database_url="postgresql://nobody:secret-pw@127.0.0.1:1/nodb",
    )
    app.dependency_overrides[get_settings] = lambda: bad
    with TestClient(app) as c:
        r = c.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "degraded"
    assert body["db"]["ok"] is False
    assert body["db"]["latency_ms"] is None
    assert "secret-pw" not in (body["db"]["error"] or "")


@pytest.mark.db
def test_health_ok_and_repo_roundtrip_against_test_db():
    app = create_app()
    s = Settings(_env_file=None, database_url=os.environ["DATABASE_URL_TEST"])
    app.dependency_overrides[get_settings] = lambda: s
    with TestClient(app) as c:
        body = c.get("/health").json()
        assert body["status"] == "ok"
        assert body["db"]["ok"] is True
        assert body["db"]["latency_ms"] is not None


@pytest.mark.db
async def test_base_repo_fetch_one():
    pool = create_pool(os.environ["DATABASE_URL_TEST"])
    assert pool is not None
    await pool.open(wait=True)
    try:
        row = await BaseRepo(pool).fetch_one("select 1 as n")
        assert row == {"n": 1}
    finally:
        await pool.close()
