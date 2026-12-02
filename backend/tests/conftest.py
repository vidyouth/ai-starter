import asyncio
import os
import sys

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app

if sys.platform == "win32":  # psycopg async cannot run on the default ProactorEventLoop
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@pytest.fixture
def client():
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    with TestClient(app) as c:
        yield c


def pytest_collection_modifyitems(config, items):
    # db-marked tests run only against DATABASE_URL_TEST (ARCHITECTURE section 11).
    if os.environ.get("DATABASE_URL_TEST"):
        return
    skip = pytest.mark.skip(reason="DATABASE_URL_TEST not set")
    for item in items:
        if "db" in item.keywords:
            item.add_marker(skip)
