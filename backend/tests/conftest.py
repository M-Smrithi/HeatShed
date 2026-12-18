import os
import tempfile
from pathlib import Path

import pytest

# Point the app at a throwaway database BEFORE importing it, so tests never touch heatshed.db.
_TMP = Path(tempfile.mkdtemp(prefix="heatshed_test_"))
os.environ["HEATSHED_DB"] = str(_TMP / "test.db")
os.environ["HEATSHED_DEMO_ADMIN_PASSWORD"] = "test-admin-password"
os.environ["HEATSHED_DEMO_MANAGER_PASSWORD"] = "test-manager-password"
os.environ["HEATSHED_DEMO_MODE"] = "1"
os.environ["HEATSHED_WEATHER_AUTOREFRESH"] = "0"  # tests never call real weather APIs
os.environ["HEATSHED_ML_DIR"] = str(_TMP / "ml")  # trained test models never land in data/ml

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import heatalert  # noqa: E402

ADMIN = ("admin@heatshed.demo", "test-admin-password")
MANAGER = ("manager@heatshed.demo", "test-manager-password")


def _login(c, creds):
    r = c.post("/api/auth/login", json={"email": creds[0], "password": creds[1]})
    assert r.status_code == 200, r.text
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


@pytest.fixture(scope="session")
def anon():
    with TestClient(app) as c:  # startup seeds the fictional demo estate once
        yield c


@pytest.fixture(scope="session")
def client(anon):
    """Signed in as the demo Admin (all Milestone 1 tests run as Admin)."""
    return _login(TestClient(app), ADMIN)


@pytest.fixture(scope="session")
def manager(anon):
    return _login(TestClient(app), MANAGER)


@pytest.fixture()
def fresh(client):
    """Demo reset before a test: stop scenarios, restore the baseline world, rewind the clock."""
    from app.services import scenarios
    scenarios.reset_world()
    heatalert.reset_and_replay_to_demo_start()
    return client
