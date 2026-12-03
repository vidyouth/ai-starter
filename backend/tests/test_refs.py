import pytest
from fastapi.testclient import TestClient

from app.api.records import get_runner
from app.config import Settings, get_settings
from app.main import create_app

INCIDENT = {"id": "INC-1001", "failure_code": "TRQ-02", "machine_id": "CAP-301", "downtime_min": 12}
MACHINE = {"id": "CAP-301", "name": "Capper 1", "line": 3}


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict, int]] = []

    async def run_readonly(self, sql, params, limit):
        self.calls.append((sql, params, limit))
        row = {
            "INC-1001": INCIDENT,
            "CAP-301": MACHINE,
        }.get(params["id"])
        return (list(row) if row else []), ([row] if row else [])


def _client(runner: FakeRunner) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    app.dependency_overrides[get_runner] = lambda: runner
    return TestClient(app)


def test_incident_ref_resolves_with_label_and_bound_id():
    runner = FakeRunner()
    with _client(runner) as c:
        r = c.get("/api/refs/INC-1001")
    assert r.status_code == 200
    body = r.json()
    assert body["ref"] == "R:INC-1001" and body["entity"] == "incident"
    assert body["label"] == "INC-1001 · TRQ-02" and body["fields"]["machine_id"] == "CAP-301"
    sql, bound, _ = runner.calls[0]
    assert "%(id)s" in sql and bound["id"] == "INC-1001"


def test_machine_ref_and_r_prefix_stripped():
    with _client(FakeRunner()) as c:
        r = c.get("/api/refs/R:CAP-301")
    assert r.status_code == 200
    assert r.json()["entity"] == "machine" and r.json()["label"] == "CAP-301 · Capper 1"


@pytest.mark.parametrize(
    "ref_id",
    [
        "INC-9999",  # matches pattern, no row
        "ZZZ",  # matches no pattern
        "INC-1001%0A",  # trailing newline
        "INC-1001'--",
        "INC-1001;drop",
        "..%2F..%2Fetc",
        "INC-%EF%BC%91%EF%BC%90%EF%BC%90%EF%BC%91",  # fullwidth digits
        "INC-1001/extra",
        "A" * 200,
    ],
)
def test_unknown_or_malicious_ref_is_404_and_never_reaches_db_when_malformed(ref_id):
    runner = FakeRunner()
    with _client(runner) as c:
        r = c.get(f"/api/refs/{ref_id}")
    assert r.status_code == 404
    if ref_id != "INC-9999":
        assert runner.calls == []
