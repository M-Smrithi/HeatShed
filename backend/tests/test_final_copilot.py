"""Final pass: Copilot context, new tools, structured cards, multi-step plan and safeguards."""
import pytest

from app.db import connect
from app.services.copilot import engine, tools

from test_m6_copilot import Block, FakeClient, _admin_user


def _chat(c, q, msgs, ctx):
    msgs.append({"role": "user", "content": q})
    r = c.post("/api/copilot/chat", json={"messages": msgs, "context": ctx})
    assert r.status_code == 200, r.text
    r = r.json()
    msgs.append({"role": "assistant", "content": r["answer"]})
    return r


def test_follow_up_questions_keep_building_and_measure(client):
    msgs, ctx = [], None
    r = _chat(client, "Which building is hottest?", msgs, ctx)
    hottest = r["cards"][0]["data"]["hottest_now"][0]["id"]
    assert r["cards"][0]["type"] == "ranking" and r["context"]["building_id"] == hottest
    r = _chat(client, "Why?", msgs, r["context"])
    assert r["tool_calls"][0]["name"] == "diagnose_building" and r["tool_calls"][0]["input"]["building_id"] == hottest
    r = _chat(client, "What would be the best solution?", msgs, r["context"])
    assert r["tool_calls"][0]["name"] == "compare_fixes" and r["cards"][0]["type"] == "fix_compare"
    best = r["cards"][0]["data"]["most_effective"]
    assert r["context"]["measures"] == [best]
    r = _chat(client, "How much would that cost?", msgs, r["context"])
    assert r["tool_calls"][0]["name"] == "roi_estimate"
    assert r["tool_calls"][0]["input"] == {"building_id": hottest, "measures": [best]}
    r = _chat(client, "Can I do it within ₹5 lakh?", msgs, r["context"])
    names = [t["name"] for t in r["tool_calls"]]
    assert names == ["roi_estimate", "optimise_budget"]
    assert r["tool_calls"][1]["input"]["building_ids"] == [hottest] and r["tool_calls"][1]["input"]["budget_inr"] == 500000
    budget_card = next(c for c in r["cards"] if c["type"] == "budget")
    assert budget_card["data"]["spent"] <= 500000 and budget_card["data"]["remaining"] == 500000 - budget_card["data"]["spent"]
    # naming another building switches context
    r = _chat(client, "Why is B-05 hot?", msgs, r["context"])
    assert r["tool_calls"][0]["input"]["building_id"] == "B-05" and r["context"]["building_id"] == "B-05"


def test_client_context_is_a_hint_not_permission(manager):
    me = manager.get("/api/auth/me").json()
    other = next(b for b in ("B-01", "B-02", "B-03") if b not in me["building_ids"])
    r = manager.post("/api/copilot/chat", json={"messages": [{"role": "user", "content": "Why?"}], "context": {"building_id": other}}).json()
    assert r["tool_calls"][0]["ok"] is False and "access" in r["answer"]
    r = manager.post("/api/copilot/chat", json={"messages": [{"role": "user", "content": "x"}], "context": {"building_id": "'; DROP TABLE x"}})
    assert r.status_code in (200, 422)


def test_heatwave_plan_is_connected_and_changes_nothing(client):
    with connect() as con:
        before = (con.execute("SELECT COUNT(*) FROM actions").fetchone()[0], con.execute("SELECT SUM(t_in) FROM readings").fetchone()[0],
                  con.execute("SELECT SUM(t_out) FROM weather").fetchone()[0])
    q = ("A heatwave is approaching. I have ₹10 lakh. Find the buildings most likely to be exposed to heat, explain the causes, "
         "protect workers and give me the best investment plan.")
    r = client.post("/api/copilot/chat", json={"messages": [{"role": "user", "content": q}]}).json()
    names = [t["name"] for t in r["tool_calls"]]
    for step in ("heat_action_plan", "estate_overview", "simulate_heatwave", "diagnose_building", "compare_fixes", "optimise_budget",
                 "propose_work_order", "generate_report"):
        assert step in names, step
    plan = r["cards"][0]
    assert plan["type"] == "plan" and len(plan["data"]["priority_buildings"]) == 3
    assert plan["data"]["spent"] <= 1_000_000 and plan["data"]["remaining"] == plan["data"]["budget"] - plan["data"]["spent"]
    assert r["proposals"] and all(p["kind"] == "work_order" for p in r["proposals"])
    assert "safety staff" in plan["data"]["worker_protection"][0]
    with connect() as con:
        after = (con.execute("SELECT COUNT(*) FROM actions").fetchone()[0], con.execute("SELECT SUM(t_in) FROM readings").fetchone()[0],
                 con.execute("SELECT SUM(t_out) FROM weather").fetchone()[0])
    assert after == before                                             # nothing created, nothing re-simulated


def test_heatwave_preview_ranks_by_exposure(client):
    user = _admin_user(client)
    t = tools.run(user, "simulate_heatwave", {"peak_extra_c": 4})
    rows = t["result"]["buildings"]
    assert t["ok"] and t["card"]["type"] == "heatwave" and len(rows) >= 10
    assert all(b["heatwave"]["shift_mean_wbgt"] > b["reference"]["shift_mean_wbgt"] for b in rows)
    exp = [b["heatwave"]["worker_hours_high_or_worse"] for b in rows]
    assert exp == sorted(exp, reverse=True)
    assert tools.run(user, "simulate_heatwave", {"peak_extra_c": 20})["ok"] is False


def test_alert_acknowledgement_is_only_proposed(client):
    client.post("/api/sim/advance", json={"hours": 30})
    al = client.get("/api/alerts", params={"status": "open"}).json()
    al = [a for a in (al if isinstance(al, list) else al.get("alerts", [])) if a["workflow"] in ("new", "escalated")]
    if not al:
        pytest.skip("no unacknowledged open alert at this point of the simulation")
    a = al[0]
    r = client.post("/api/copilot/chat", json={"messages": [{"role": "user", "content": f"acknowledge alert #{a['id']}"}]}).json()
    assert r["proposals"][0] == {**r["proposals"][0], "kind": "acknowledge_alert", "alert_id": a["id"]}
    assert client.get(f"/api/alerts/{a['id']}").json()["workflow"] == a["workflow"]      # unchanged until confirmed
    assert client.post(f"/api/alerts/{a['id']}/acknowledge", json={}).status_code == 200  # what Confirm calls


def test_history_report_and_tool_errors(client):
    user = _admin_user(client)
    h = tools.run(user, "temperature_history", {"building_id": "B-12", "hours": 24})
    assert h["ok"] and h["card"]["type"] == "history" and len(h["result"]["series"]) == 24
    rep = tools.run(user, "generate_report", {"kind": "building", "building_id": "B-12"})
    assert rep["result"]["download"] == "/reports/building/B-12.pdf"
    assert client.get("/api" + rep["result"]["download"]).status_code == 200
    assert tools.run(user, "optimise_budget", {"budget_inr": 5})["ok"] is False
    assert tools.run(user, "temperature_history", {"building_id": "nope"})["ok"] is False
    assert tools.run(user, "no_such_tool", {})["ok"] is False
    assert tools.run(user, "compare_fixes", {"building_id": "B-12", "bogus": 1})["error"].startswith("Bad arguments")


def test_claude_mode_gets_context_and_returns_cards(client):
    user = _admin_user(client)
    fake = FakeClient([("compare_fixes", {"building_id": "B-12"})])
    r = engine.chat(user, [{"role": "user", "content": "What is the best fix there?"}], client=fake, context={"building_id": "B-12", "page": "heatsense"})
    assert '"building_id": "B-12"' in fake.calls[0]["system"] and "not an authorisation" in fake.calls[0]["system"]
    assert r["cards"][0]["type"] == "fix_compare" and r["context"]["building_id"] == "B-12"
    assert r["evidence"]["buildings"] == ["B-12"] and "SIMULATED" in r["evidence"]["data_note"]


def test_claude_round_limit_is_enforced(client):
    user = _admin_user(client)

    class Loop(FakeClient):
        def create(self, **kw):
            self.calls.append(kw)
            return Block(content=[Block(type="tool_use", id=f"tu_{len(self.calls)}", name="estate_overview", input={})])
    fake = Loop([])
    r = engine.chat(user, [{"role": "user", "content": "loop"}], client=fake)
    assert len(fake.calls) == engine.MAX_ROUNDS and "safety limit" in r["answer"]


def test_every_card_type_has_a_renderer():
    import pathlib
    src = (pathlib.Path(__file__).parents[2] / "frontend" / "src" / "components" / "CopilotCards.tsx").read_text()
    for t in set(tools.CARD_TYPES.values()) - {"proposal"}:
        assert f"{t}:" in src.split("const RENDER")[1], t
