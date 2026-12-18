"""Milestone 6: AI Copilot. Claude mode is tested with a fake client (no network, no key)."""
import os

import pytest

from app.services.copilot import engine, tools


class Block:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def model_dump(self):
        return dict(self.__dict__)


class FakeClient:
    """Asks for one tool, then answers using the tool result it was given."""
    def __init__(self, tool_calls, fail=False):
        self.calls, self.tool_calls, self.fail = [], list(tool_calls), fail
        self.messages = self

    def create(self, **kw):
        if self.fail:
            raise ConnectionError("no network")
        self.calls.append(kw)
        if self.tool_calls:
            name, args = self.tool_calls.pop(0)
            return Block(content=[Block(type="tool_use", id=f"tu_{len(self.calls)}", name=name, input=args)])
        last = kw["messages"][-1]["content"][0]["content"]
        return Block(content=[Block(type="text", text=f"Based on the tool: {last[:60]}")])


def _admin_user(client):
    me = client.get("/api/auth/me").json()
    return {**me, "building_ids": me.get("building_ids", [])}


def test_status_is_offline_without_key(client):
    os.environ.pop("ANTHROPIC_API_KEY", None)
    s = client.get("/api/copilot/status").json()
    assert s["mode"] == "offline" and "ANTHROPIC_API_KEY" in s["reason"]


@pytest.mark.parametrize("q,tool", [
    ("Which buildings are hottest?", "estate_overview"), ("show open alerts", "list_alerts"), ("why is B-12 hot?", "diagnose_building"),
    ("what if cool roof and exhaust fans on B-12", "simulate_fix"), ("is a cool roof on B-12 worth it", "roi_estimate"),
    ("best plan for 5 lakh", "optimise_budget"), ("overdue work orders", "list_work_orders"), ("satellite status", "satellite_summary"),
    ("weather at kinfra", "weather_kinfra"), ("B-05", "building_status"),
])
def test_offline_mode_routes_to_tools(client, q, tool):
    r = client.post("/api/copilot/chat", json={"messages": [{"role": "user", "content": q}]}).json()
    assert r["mode"] == "offline" and r["model"] is None
    assert [t["name"] for t in r["tool_calls"]] == [tool] and r["tool_calls"][0]["ok"], r
    assert r["answer"] and "fixed rules" in r["notice"]


def test_offline_numbers_come_from_tools(client):
    r = client.post("/api/copilot/chat", json={"messages": [{"role": "user", "content": "what if cool roof on B-12"}]}).json()
    sim = client.post("/api/fix/simulate", json={"building_id": "B-12", "measures": ["cool_roof"]}).json()
    assert f"{sim['baseline']['shift_mean_wbgt']} → {sim['with_fix']['shift_mean_wbgt']}" in r["answer"]


def test_proposals_never_create_work_orders(client):
    before = len(client.get("/api/actions").json())
    r = client.post("/api/copilot/chat", json={"messages": [{"role": "user", "content": "create a work order for a cool roof on B-13"}]}).json()
    assert r["proposals"][0]["building_id"] == "B-13" and r["proposals"][0]["measures"] == ["cool_roof"]
    assert "not created yet" in r["answer"].lower()
    assert len(client.get("/api/actions").json()) == before


def test_manager_scope_enforced_in_tools(manager):
    r = manager.post("/api/copilot/chat", json={"messages": [{"role": "user", "content": "why is B-01 hot?"}]}).json()
    assert r["tool_calls"][0]["ok"] is False and "access" in r["answer"]
    r = manager.post("/api/copilot/chat", json={"messages": [{"role": "user", "content": "best plan for 5 lakh"}]}).json()
    me = manager.get("/api/auth/me").json()
    run = manager.get("/api/budget/runs").json()[0]
    assert set(run["building_ids"]) <= set(me["building_ids"])


def test_claude_mode_tool_loop_with_fake_client(client):
    user = _admin_user(client)
    fake = FakeClient([("simulate_fix", {"building_id": "B-12", "measures": ["cool_roof"]})])
    r = engine.chat(user, [{"role": "user", "content": "What would a cool roof do for B-12?"}], client=fake)
    assert r["mode"] == "claude" and [t["name"] for t in r["tool_calls"]] == ["simulate_fix"]
    assert r["answer"].startswith("Based on the tool:")
    first = fake.calls[0]
    assert {t["name"] for t in first["tools"]} == set(tools.TOOLS) and "FICTIONAL" in first["system"]
    second = fake.calls[1]["messages"]
    assert second[-1]["content"][0]["type"] == "tool_result" and "shift_mean_wbgt" in second[-1]["content"][0]["content"]


def test_claude_tool_errors_are_returned_to_the_model(manager):
    me = manager.get("/api/auth/me").json()
    fake = FakeClient([("diagnose_building", {"building_id": "B-01"})])
    r = engine.chat(me, [{"role": "user", "content": "Why is B-01 hot?"}], client=fake)
    tr = fake.calls[1]["messages"][-1]["content"][0]
    assert tr.get("is_error") is True and "access" in tr["content"]
    assert r["tool_calls"][0]["ok"] is False


def test_claude_failure_falls_back_to_offline_with_notice(client):
    user = _admin_user(client)
    r = engine.chat(user, [{"role": "user", "content": "show open alerts"}], client=FakeClient([], fail=True))
    assert r["mode"] == "offline" and "ConnectionError" in r["notice"] and r["tool_calls"][0]["name"] == "list_alerts"


def test_key_never_returned(client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-secret-value")
    monkeypatch.setattr(engine, "_client", lambda: FakeClient([], fail=True))
    s = client.get("/api/copilot/status").json()
    r = client.post("/api/copilot/chat", json={"messages": [{"role": "user", "content": "help"}]})
    assert s["mode"] == "claude" and "sk-test" not in str(s) and "sk-test" not in r.text


def test_copilot_log_has_no_message_text(client):
    from app.db import connect
    client.post("/api/copilot/chat", json={"messages": [{"role": "user", "content": "secret words B-12 alerts"}]})
    with connect() as con:
        cols = [r[1] for r in con.execute("PRAGMA table_info(copilot_log)")]
        row = dict(con.execute("SELECT * FROM copilot_log ORDER BY id DESC LIMIT 1").fetchone())
    assert "secret" not in str(row) and "question_chars" in cols
