from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.api.errors import ApiError
from app.config import Settings
from app.main import create_app


def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "degraded"  # no DATABASE_URL in tests
    assert body["db"] == {"ok": False, "latency_ms": None, "error": "DATABASE_URL not set"}
    assert body["llm"]["provider"] == "gemini"
    assert body["embedding"]["dim"] == 1536


def test_settings_defaults():
    s = Settings(_env_file=None)
    assert s.llm_model == "gemini-3.8-flash"
    assert s.demo_mode is False
    assert s.cors_origin_list == ["http://localhost:5173"]


def test_unknown_route_uses_envelope(client):
    r = client.get("/nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_api_error_and_validation_envelope():
    app = create_app()
    router = APIRouter()

    @router.get("/boom")
    async def boom() -> None:
        raise ApiError("db_unavailable", "down", 503)

    @router.get("/num")
    async def num(n: int) -> dict[str, int]:
        return {"n": n}

    app.include_router(router)
    c = TestClient(app)
    r = c.get("/boom")
    assert r.status_code == 503
    assert r.json() == {"error": {"code": "db_unavailable", "message": "down"}}
    r = c.get("/num", params={"n": "x"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    assert r.json()["error"]["details"]["fields"]
