"""AI Copilot engine.

Claude mode   used when ANTHROPIC_API_KEY is set on the SERVER. Claude chooses HeatShed tools
              (tool calling), the backend runs them with the user's permissions, and Claude writes
              the answer from the tool results. The key never reaches the browser.
Offline mode  used when there is no key or the API call fails. Fixed rules recognise common
              questions, run the same tools and fill in answer templates. It is labelled as
              offline and never presented as AI.
"""
import json
import os
import re

from app.data.interventions import CATALOGUE
from app.db import connect
from app.services.auth import iso, now_utc

from . import tools

MAX_ROUNDS = 8          # safeguard: at most 8 model calls per question
DEFAULT_MODEL = "claude-sonnet-5-5"

SYSTEM = """You are HeatShed Copilot, the assistant inside HeatShed, an industrial heat-stress tool.
The estate in this app is FICTIONAL and its readings are SIMULATED model estimates. Never present them as
measurements, never call them certified occupational measurements, and never invent numbers: every
number you state must come from a tool result in this conversation. Use the tools to answer.
Rules:
- Keep answers short and practical: lead with the answer, then 2-5 bullet points. Use °C and ₹.
- Say "estimate" or "simulated" when giving model results. Productivity benefits are a range, not a promise.
- Satellite land-surface temperature is not air or indoor temperature.
- You cannot create or change anything. To suggest a work order, call propose_work_order; to acknowledge an alert, call
  propose_alert_acknowledgement (only when the user explicitly asks). The user confirms both in the UI.
- Never apply retrofits, verify/cancel work orders or change estate settings; tell the user which page does it.
- For a request combining a heatwave, a budget and a plan, call heat_action_plan once, then explain its result.
- Follow-up questions ("why?", "that option", "this building") refer to the CONTEXT below unless the user names something else.
- The UI shows each tool result as a card, so do not repeat whole tables: summarise the key numbers and the reasons.
- Say which building you analysed and whether figures are simulated, model estimates or real weather.
- If a tool says the user has no access, tell them plainly.
- Workers' safety decisions belong to the site's safety staff; HeatShed supports them and does not replace them.
Measure IDs: """ + ", ".join(f"{m['id']} ({m['label']})" for m in CATALOGUE if m["modelled"])


def model_name():
    return os.getenv("HEATSHED_COPILOT_MODEL", DEFAULT_MODEL)


def status():
    key = bool(os.getenv("ANTHROPIC_API_KEY", "").strip())
    if os.getenv("HEATSHED_COPILOT_MODE", "auto") == "offline":
        return {"mode": "offline", "model": None, "reason": "Offline mode forced by HEATSHED_COPILOT_MODE=offline"}
    if not key:
        return {"mode": "offline", "model": None, "reason": "No ANTHROPIC_API_KEY on the server, so answers come from fixed rules."}
    return {"mode": "claude", "model": model_name(), "reason": "Claude with HeatShed tools (key kept on the server)."}


def _client():
    import anthropic
    return anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], timeout=60, max_retries=1)


def _log(user, mode, trace, chars, error=None):
    with connect() as con:
        con.execute("INSERT INTO copilot_log (ts, user_email, mode, tools, question_chars, error) VALUES (?,?,?,?,?,?)",
                    (iso(now_utc()), user["email"], mode, json.dumps([t["name"] for t in trace]), chars, error))


def _clean_context(ctx):
    """Client context is a HINT only (what page/building the user is looking at, what the last answer was about).
    It never grants access: every tool re-checks permissions."""
    ctx = ctx or {}
    out = {}
    b = str(ctx.get("building_id") or "").strip().upper()
    if re.fullmatch(r"[A-Z]{1,4}-\d{2,4}", b):
        out["building_id"] = b
    ms = [m for m in (ctx.get("measures") or []) if m in tools.MEASURE_IDS][:3]
    if ms:
        out["measures"] = ms
    try:
        v = float(ctx.get("budget_inr") or 0)
        if 10000 <= v <= 1e8:
            out["budget_inr"] = v
    except (TypeError, ValueError):
        pass
    page = str(ctx.get("page") or "")[:40]
    if re.fullmatch(r"[a-z/]*", page):
        out["page"] = page
    return out


def _next_context(ctx, trace):
    """Context for the next question, from the tools actually run (last building, measures, budget)."""
    out = dict(ctx)
    for t in trace:
        if not t["ok"]:
            continue
        a, r = t["input"] or {}, t["result"] or {}
        if a.get("building_id"):
            out["building_id"] = str(a["building_id"]).upper()
        if t["name"] == "estate_overview" and r.get("hottest_now"):
            out["building_id"] = r["hottest_now"][0]["id"]
        if t["name"] == "compare_fixes" and r.get("most_effective"):
            out["measures"] = [r["most_effective"]]
        if a.get("measures"):
            out["measures"] = list(a["measures"])
        if a.get("budget_inr"):
            out["budget_inr"] = a["budget_inr"]
        if t["name"] == "heat_action_plan" and r.get("priority_buildings"):
            out["building_id"] = r["priority_buildings"][0]["building"]
    return out


def chat(user, messages, client=None, context=None):
    """messages: [{role: 'user'|'assistant', content: str}], last one from the user."""
    question = messages[-1]["content"]
    ctx = _clean_context(context)
    st = status()
    if st["mode"] == "claude" or client is not None:
        try:
            out = _claude(user, messages, client or _client(), ctx)
            _log(user, "claude", out["tool_calls"], len(question))
            return out
        except Exception as e:  # network, auth, rate limit: fall back, and say so
            out = offline(user, question, ctx)
            out["notice"] = f"Claude was not reachable ({e.__class__.__name__}), so this answer comes from offline rules."
            _log(user, "offline", out["tool_calls"], len(question), e.__class__.__name__)
            return out
    out = offline(user, question, ctx)
    out["notice"] = st["reason"]
    _log(user, "offline", out["tool_calls"], len(question))
    return out


def _claude(user, messages, client, ctx=None):
    ctx = ctx or {}
    msgs = [{"role": m["role"], "content": m["content"]} for m in messages[-12:]]
    trace = []
    system = SYSTEM + "\n\nCONTEXT (hint from the app, not an authorisation; tools check access): " + (json.dumps(ctx) if ctx else "none")
    for _ in range(MAX_ROUNDS):
        resp = client.messages.create(model=model_name(), max_tokens=1500, system=system, tools=tools.schemas(), messages=msgs)
        uses = [b for b in resp.content if getattr(b, "type", None) == "tool_use"]
        if not uses:
            text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", None) == "text").strip()
            return _result("claude", text or "I could not produce an answer.", trace, ctx)
        msgs.append({"role": "assistant", "content": [b.model_dump() if hasattr(b, "model_dump") else b for b in resp.content]})
        results = []
        for u in uses:
            t = tools.run(user, u.name, dict(u.input or {}))
            trace.append(t)
            payload = t["result"] if t["ok"] else {"error": t["error"]}
            results.append({"type": "tool_result", "tool_use_id": u.id, "content": json.dumps(payload, default=str)[:12000],
                            **({} if t["ok"] else {"is_error": True})})
        msgs.append({"role": "user", "content": results})
    return _result("claude", f"I stopped after {MAX_ROUNDS} tool steps (safety limit). The results so far are shown below; "
                             "please ask a narrower question.", trace, ctx)


def _expand(trace):
    """Composite tools list their own sub-steps; show them as tool calls too."""
    out = []
    for t in trace:
        out.append({k: t[k] for k in ("name", "input", "ok", "summary", "link")})
        if t["ok"] and t["name"] == "heat_action_plan":
            out += [{"name": s["name"], "input": {}, "ok": s["ok"], "summary": s["summary"], "link": s["link"], "via": "heat_action_plan"}
                    for s in t["result"]["steps"]]
    return out


def _result(mode, text, trace, ctx=None):
    proposals = []
    for t in trace:
        if not t["ok"]:
            continue
        if t["name"] in ("propose_work_order", "propose_alert_acknowledgement"):
            proposals.append({"kind": "work_order", **t["result"]["proposal"]} if t["name"] == "propose_work_order" else t["result"]["proposal"])
        if t["name"] == "heat_action_plan":
            proposals += [{"kind": "work_order", **p} for p in t["result"]["proposals"]]
    cards, seen = [], set()
    for t in trace:
        c = t.get("card")
        key = (t["name"], json.dumps(t["input"], sort_keys=True, default=str))
        if c and key not in seen and t["name"] not in ("propose_work_order", "propose_alert_acknowledgement"):
            seen.add(key)
            cards.append(c)
    errors = [{"tool": t["name"], "error": t["error"]} for t in trace if not t["ok"]]
    return {"mode": mode, "model": model_name() if mode == "claude" else None, "answer": text,
            "tool_calls": _expand(trace), "proposals": proposals, "cards": cards[-8:], "errors": errors,
            "context": _next_context(ctx or {}, trace),
            "evidence": {"tools": [t["name"] for t in _expand(trace) if t["ok"]],
                         "buildings": sorted({str((t["input"] or {}).get("building_id")).upper() for t in trace if (t["input"] or {}).get("building_id")}),
                         "data_note": "Estate values are SIMULATED model estimates on a fictional estate; KINFRA weather is real when live; "
                                      "costs are planning estimates."}}


# ------------------------------------------------------------------ offline rules
KEYWORDS = {
    "cool_roof": r"cool[\s-]?roof|white (roof|paint|coat)|reflective (roof|coat|paint)|coating",
    "underdeck_insulation": r"insulat",
    "radiant_barrier": r"radiant|foil",
    "turbo_vents": r"turbo|ventilator|roof vent",
    "exhaust_fans": r"exhaust|fans?\b",
    "evaporative": r"evaporat|swamp|air cooler|cooler",
    "solar_canopy": r"solar|pv\b|panel",
    "machine_hoods": r"hood",
}
HELP = ("I'm in offline mode, so I understand a fixed set of questions. Try:\n"
        "- \"Which buildings are hottest?\"\n- \"Show open alerts\"\n- \"Why is B-12 hot?\"\n"
        "- \"What if I add a cool roof and exhaust fans to B-12?\"\n- \"Is a cool roof on B-12 worth it?\"\n"
        "- \"Best plan for ₹20 lakh\"\n- \"Overdue work orders\"\n- \"Create a work order for a cool roof on B-12\"\n"
        "- \"Weather at KINFRA\" or \"Satellite status\"")


def _amount(q):
    m = re.search(r"(\d+(?:\.\d+)?)\s*(crore|cr\b|lakh|lac|l\b|k\b|thousand)?", q.replace(",", ""))
    if not m:
        return None
    v, unit = float(m.group(1)), (m.group(2) or "").strip()
    mult = {"crore": 1e7, "cr": 1e7, "lakh": 1e5, "lac": 1e5, "l": 1e5, "k": 1e3, "thousand": 1e3}.get(unit, 1)
    v *= mult
    return v if v >= 10000 else (v * 1e5 if mult == 1 and v <= 1000 else v)


def _fmt(v):
    return tools.inr(v)


def _num(v):
    return _fmt(v).replace("₹", "")


REF = r"\b(it|this|that|these|those|them|there|this building|that building|that option|the previous)\b"


def offline(user, question, ctx=None):
    """Fixed rules (no AI). Follow-ups use the context of the previous answer: the building, the
    measures and the budget it was about. Naming a different building switches context."""
    ctx = ctx or {}
    q = question.lower()
    ids = re.findall(r"\b([a-z]{1,4}-\d{2,4})\b", q)
    explicit = ids[0].upper() if ids else None
    ms_explicit = [m for m, rx in KEYWORDS.items() if re.search(rx, q)]
    cbid, cms = ctx.get("building_id"), ctx.get("measures") or []
    trace = []

    def run(name, **a):
        t = tools.run(user, name, a)
        trace.append(t)
        return t

    def done(text):
        return _result("offline", text, trace, ctx)

    amount = _amount(q) if re.search(r"₹|rs\.?|inr|rupee|lakh|lac|crore|budget|\d+\s*k\b", q) else None
    # 1. whole workflow: heatwave + budget (+ plan / protect)
    if re.search(r"heat ?wave|heat event", q) and (amount or re.search(r"invest|plan|budget|protect", q)):
        if not amount:
            return done("What budget should the plan use? For example: \"A heatwave is coming, I have ₹10 lakh, give me a plan\".")
        top_n = int(m.group(1)) if (m := re.search(r"\b(?:top|the)?\s*(\d)\s+(?:most|worst|buildings|sheds|priority)", q)) else 3
        t = run("heat_action_plan", budget_inr=amount, top_n=top_n)
        if not t["ok"]:
            return done(t["error"])
        r = t["result"]
        lines = [f"Heatwave plan for {_fmt(r['budget'])} (simulated what-if: {r['heatwave_assumption'].split(',')[0][0].lower()}{r['heatwave_assumption'].split(',')[0][1:]}):",
                 "Most exposed buildings in the heatwave:"]
        for b in r["priority_buildings"]:
            hw = b["heatwave"]
            best = b["best_measures"][0]["label"] if b["best_measures"] else "no applicable measure left"
            lines.append(f"- {b['building']}: {_num(hw['worker_hours_high_or_worse'])} worker-hours at High or worse in the month "
                         f"(shift WBGT est {hw['shift_mean_wbgt']} °C). Likely causes: {', '.join(b['likely_causes']) or 'no single cause'}. "
                         f"Most effective single measure: {best}.")
        inv = r["investment"]
        lines.append(f"Budget optimiser ({inv['solver']}): funds {len(inv['picks'])} buildings for {_fmt(r['spent'])}, leaving {_fmt(r['remaining'])}:")
        lines += [f"- {p['building']}: {' + '.join(p['measures'])} ({_fmt(p['capex'])})" for p in inv["picks"][:6]]
        lines.append(f"I've prepared {len(r['proposals'])} work orders. None is created until you press Confirm. "
                     "A PDF report link is below.")
        lines.append(r["worker_protection"][0])
        return done("\n".join(lines))
    if re.search(r"heat ?wave", q) and not re.search(r"alert", q):
        t = run("simulate_heatwave", building_ids=[explicit] if explicit else None,
                peak_extra_c=float(m.group(1)) if (m := re.search(r"\+?\s*(\d(?:\.\d)?)\s*°?\s*c\b", q)) else 4.0)
        if not t["ok"]:
            return done(t["error"])
        r = t["result"]
        lines = [f"Heatwave what-if ({r['assumption']}). Nothing in the app was changed. Most exposed:"]
        lines += [f"- {b['building_id']}: worker-hours at High or worse {_num(b['reference']['worker_hours_high_or_worse'])} → "
                  f"{_num(b['heatwave']['worker_hours_high_or_worse'])}; shift WBGT est {b['reference']['shift_mean_wbgt']} → {b['heatwave']['shift_mean_wbgt']} °C"
                  for b in r["buildings"][:5]]
        return done("\n".join(lines))
    # 2. explicit state changes become proposals
    if re.search(r"acknowledg|\back\b", q) and re.search(r"alert", q):
        m = re.search(r"(?:#|alert\s*(?:no\.?|number)?\s*)(\d+)", q)
        if not m:
            return done("Which alert? For example: \"acknowledge alert #12\". Ask \"show open alerts\" to see the numbers.")
        t = run("propose_alert_acknowledgement", alert_id=int(m.group(1)))
        if not t["ok"]:
            return done(t["error"])
        p = t["result"]["proposal"]
        return done(f"I've prepared the acknowledgement of alert #{p['alert_id']} on {p['building_id']} (now {p['severity']}). "
                    "It is not done yet. Press Confirm to acknowledge it.")
    # 3. report
    if re.search(r"\breport\b|\bpdf\b", q):
        t = run("generate_report", kind="building" if explicit else "estate", building_id=explicit)
        return done(t["error"] if not t["ok"] else f"{t['result']['title']} is ready: use the download button below. {t['result']['note']}")
    # 4. hottest / ranking always answers from the whole estate
    if re.search(r"hottest|which (building|shed)|most (at )?risk|worst (building|shed)", q) and not explicit:
        return _overview(run, done)
    bid_ref = explicit or (cbid if (cbid and (re.search(REF, q) or not re.search(r"alert|work ?order|weather|satellite|budget", q))) else None)
    ms_ref = ms_explicit or (cms if re.search(REF + r"|cost|price|worth|afford|budget|lakh|within", q) else [])
    # 5. history
    if bid_ref and re.search(r"history|trend|over time|last \d+ ?h|past \d+|yesterday|since", q):
        h = int(m.group(1)) if (m := re.search(r"(\d+)\s*(?:h|hours)", q)) else 48
        t = run("temperature_history", building_id=bid_ref, hours=h)
        if not t["ok"]:
            return done(t["error"])
        r = t["result"]
        return done(f"{bid_ref}, last {r['hours']} hours up to the plant clock (simulated): indoor air {r['indoor_air']['min']}–{r['indoor_air']['max']} °C "
                    f"(mean {r['indoor_air']['mean']}), WBGT estimate up to {r['wbgt_est']['max']} °C. The chart is below.")
    # 6. budget follow-up about the building in context
    if amount and bid_ref and not explicit and re.search(r"can i|within|afford|enough|fit|do it", q):
        lines = []
        if ms_ref:
            t = run("roi_estimate", building_id=bid_ref, measures=ms_ref)
            if t["ok"]:
                r = t["result"]
                fits = r["capex"] <= amount
                lines.append(f"{' + '.join(r['measures'])} on {bid_ref} costs about {_fmt(r['capex'])} (range {_fmt(r['capex_range'][0])}–{_fmt(r['capex_range'][1])}): "
                             + (f"it fits within {_fmt(amount)}, leaving {_fmt(amount - r['capex'])}." if fits else f"that is more than {_fmt(amount)}."))
        t = run("optimise_budget", budget_inr=amount, building_ids=[bid_ref])
        if t["ok"]:
            r = t["result"]
            if r["picks"]:
                p = r["picks"][0]
                lines.append(f"The optimiser's best package for {bid_ref} within {_fmt(amount)}: {' + '.join(p['measures'])} for {_fmt(p['capex'])} "
                             f"(remaining {_fmt(r['remaining'])}).")
            else:
                lines.append(f"No modelled package for {bid_ref} fits within {_fmt(amount)}.")
        else:
            lines.append(t["error"])
        return done("\n".join(lines))
    # 7. best solution for the building in context
    if bid_ref and re.search(r"best (solution|fix|option|measure|thing)|what should (i|we) do|recommend|compare (fixes|measures|options)|how (can|do) (i|we) (fix|cool|reduce)", q):
        t = run("compare_fixes", building_id=bid_ref)
        if not t["ok"]:
            return done(t["error"])
        r = t["result"]
        top = r["options"][:4]
        lines = [f"Measures for {bid_ref}, each simulated on its own on the reference hot month (baseline shift WBGT est {r['baseline']['shift_mean_wbgt']} °C):"]
        lines += [f"- {o['label']}: −{o['wbgt_drop']} °C WBGT, {_num(o['worker_hours_high_avoided_month'])} worker-hours out of High heat a month, ~{_fmt(o['capex_central'])}"
                  for o in top]
        bv = next((o for o in r["options"] if o["id"] == r["best_value"]), None)
        lines.append(f"Most effective: {r['options'][0]['label']}." + (f" Best value: {bv['label']} (~{_fmt(bv['inr_per_worker_hour_avoided'])} per worker-hour avoided)." if bv else ""))
        return done("\n".join(lines))
    return _offline_core(user, question, q, bid_ref if not re.search(r"alert|work ?order", q) else explicit, ms_ref, trace, ctx)


def _overview(run, done):
    r = run("estate_overview")["result"]
    lines = [f"Plant clock {r['plant_clock'].replace('T', ' ')}: {r['buildings']} buildings, "
             f"{r['alerts']['active']} active alerts ({r['alerts']['needs_acknowledgement']} need acknowledgement)."]
    lines.append("Ranked by the highest WBGT estimate in the last 24 simulated hours:")
    lines += [f"- {h['id']} {h['name'].split(' ', 2)[-1]}: peak {h['peak_24h_wbgt_est']} °C, now {h['wbgt_est']} °C ({h['level']})" for h in r["hottest_now"]]
    if r["scenario_running"]:
        lines.append(f"A SIMULATED scenario is running: {r['scenario_running']}.")
    if r["hottest_now"]:
        lines.append(f"Ask \"why?\" to diagnose {r['hottest_now'][0]['id']}.")
    return done("\n".join(lines))


def _offline_core(user, question, q, bid, ms, trace, ctx=None):

    def run(name, **a):
        t = tools.run(user, name, a)
        trace.append(t)
        return t

    def done(text):
        return _result("offline", text, trace, ctx)

    if re.search(r"\b(help|what can you|how do i use)\b", q):
        return done(HELP)
    if re.search(r"budget|lakh|crore|optimi[sz]|spend", q):
        amt = _amount(q)
        if not amt:
            return done("Tell me the budget, for example \"best plan for ₹20 lakh\".")
        obj = "npv" if re.search(r"npv|money|profit|return", q) else "high_risk_first" if re.search(r"worst|risk", q) else "exposure"
        t = run("optimise_budget", budget_inr=amt, objective=obj)
        if not t["ok"]:
            return done(t["error"])
        r = t["result"]
        lines = [f"For {_fmt(r['budget'])} (goal: {r['goal'].lower()}), the optimiser funds {len(r['picks'])} buildings and spends {_fmt(r['spent'])}:"]
        lines += [f"- {p['building']}: {' + '.join(p['measures'])} ({_fmt(p['capex'])})" for p in r["picks"][:8]]
        lines.append(f"About {_num(r['worker_hours_out_of_high_heat_per_year'])} worker-hours a year move out of High-or-worse heat (simulated estimate). "
                     f"On the same goal the optimiser scores {_num(r['optimiser_value'])} versus {_num(r['vs_ranked_list'])} for a simple ranked list.")
        return done("\n".join(lines))
    if re.search(r"work ?order|task|heataction|overdue|to-?do", q) and not re.search(r"create|make|raise|open a|add a|new", q):
        t = run("list_work_orders", status="open", building_id=bid, overdue=bool(re.search("overdue|late", q)))
        if not t["ok"]:
            return done(t["error"])
        w = t["result"]["work_orders"]
        if not w:
            return done("No matching open work orders.")
        return done("\n".join([f"{len(w)} open work orders:"] + [f"- #{x['id']} {x['building']} {x['title']} ({x['status'].replace('_', ' ')}, "
                                                                  f"{x['priority']}{', OVERDUE' if x['overdue'] else ''})" for x in w[:10]]))
    if re.search(r"create|make|raise|open a|add a|new", q) and re.search(r"work ?order|task|action|job", q):
        if not bid:
            return done("Which building? For example: \"create a work order for a cool roof on B-12\".")
        t = run("propose_work_order", building_id=bid, measures=ms or None, priority="high" if "urgent" in q else "medium")
        if not t["ok"]:
            return done(t["error"])
        p = t["result"]["proposal"]
        return done(f"I've prepared a work order for {p['building_id']}: \"{p['title']}\" ({p['priority']} priority). "
                    "It is not created yet. Press Confirm to create it.")
    if re.search(r"weather|forecast|outside|outdoor|rain", q):
        t = run("weather_kinfra")
        r = t["result"]
        if not r["available"]:
            return done(f"Live KINFRA weather is not available right now: {str(r['error']).rstrip('.')}. I won't substitute sample data.")
        n = r["now"]
        return done(f"KINFRA Thumba: {n['temperature_2m']} °C, humidity {n['relative_humidity_2m']}%, feels like {n['apparent_temperature']} °C "
                    f"({r['data_class']}, {r['freshness']}). Next days: " + ", ".join(f"{d['date'][5:]} {d['t_max']}°" for d in r["next_days"][:4]) + ".")
    if re.search(r"satellite|landsat|lst\b|thermal image", q):
        r = run("satellite_summary")["result"]
        if not r.get("date"):
            return done("No Landsat scene has been loaded yet.")
        return done(f"Landsat scene of {r['date']}: {r['valid_pixels']} of {r['total_pixels']} pixels valid, {r['campus_pixels_valid']} valid over the campus, "
                    f"so it is {'usable' if r['usable_for_campus'] else 'not usable'} for the campus. {r['what_it_is']}")
    if bid and re.search(r"worth|roi|payback|npv|cost|price|money|afford", q):
        if not ms:
            t = run("compare_fixes", building_id=bid)
            if not t["ok"]:
                return done(t["error"])
            ms = [t["result"]["most_effective"]]
        t = run("roi_estimate", building_id=bid, measures=ms)
        if not t["ok"]:
            return done(t["error"])
        r = t["result"]
        be = r["break_even_value_per_worker_shift"]
        return done(f"{' + '.join(r['measures'])} on {bid}: about {_fmt(r['capex'])} up front (range {_fmt(r['capex_range'][0])}–{_fmt(r['capex_range'][1])}).\n"
                    f"- NPV: {_fmt(r['npv']['low'])} (low) / {_fmt(r['npv']['central'])} (central) / {_fmt(r['npv']['high'])} (high)\n"
                    f"- Payback (central): {r['payback_years']['central'] if r['payback_years']['central'] is not None else 'not within the horizon'} years\n"
                    f"- Break-even: pays back if a worker-shift is worth more than {_fmt(be) if be is not None else 'n/a'} (assumed {_fmt(r['value_per_worker_shift_used'])})\n"
                    "Planning estimate: costs are not quotes and productivity is a literature-based range.")
    if bid and (ms or re.search(r"what if|simulat|fix|retrofit|improve|reduce|cool (it|down)", q)):
        if not ms:
            t = run("fix_options", building_id=bid)
            if not t["ok"]:
                return done(t["error"])
            ok = [o for o in t["result"]["options"] if o["applicable"]]
            return done(f"Options for {bid}: " + ", ".join(f"{o['label']} (~{_fmt(o['capex_central'])})" for o in ok)
                        + ". Name one or two, for example \"what if cool roof and exhaust fans on " + bid + "\".")
        t = run("simulate_fix", building_id=bid, measures=ms)
        if not t["ok"]:
            return done(t["error"])
        r = t["result"]
        b, a = r["before"], r["after"]
        return done(f"{' + '.join(r['measures'])} on {bid} (simulated, reference hot month):\n"
                    f"- Shift-average WBGT estimate {b['shift_mean_wbgt']} → {a['shift_mean_wbgt']} °C\n"
                    f"- Peak indoor air {b['peak_t_in']} → {a['peak_t_in']} °C\n"
                    f"- Shift hours at High or worse {b['shift_hours_high_or_worse']} → {a['shift_hours_high_or_worse']}\n"
                    + ("\n".join(f"- {n}" for n in r["notes"][:2])))
    if bid and re.search(r"why|cause|reason|diagnos", q):
        t = run("diagnose_building", building_id=bid)
        if not t["ok"]:
            return done(t["error"])
        r = t["result"]
        lines = [f"Likely causes of heat in {bid} (rule-based checks on simulated readings):"]
        lines += [f"- {c['cause']}: {c['status']} ({c['confidence']} confidence)" for c in r["causes"] if c["status"] != "unlikely"]
        return done("\n".join(lines) + "\nTry: \"what if cool roof on " + bid + "\".")
    if re.search(r"alert|alarm|warning", q):
        t = run("list_alerts", status="open", building_id=bid)
        if not t["ok"]:
            return done(t["error"])
        al = t["result"]["alerts"]
        if not al:
            return done("No active alerts right now.")
        return done("\n".join([f"{len(al)} active alerts (simulated events):"] +
                              [f"- #{a['id']} {a['building']}: {a['severity']}{' (now ' + a['now'] + ')' if a['now'] and a['now'] != a['severity'] else ''}, {a['workflow']}" for a in al[:10]]))
    if bid:
        t = run("building_status", building_id=bid)
        if not t["ok"]:
            return done(t["error"])
        r = t["result"]
        n = r["now"]
        return done(f"{r['name']} is at {r['level']} now: WBGT estimate {n['wbgt_est']} °C, indoor air {n['t_in']} °C, roof {n['t_roof']} °C, outdoor {n['t_out']} °C "
                    f"(simulated, {str(n['ts']).replace('T', ' ')}). Roof: {r['roof']}; {r['air_changes_per_hour']} air changes/h"
                    + (f"; installed: {', '.join(r['installed_measures'])}." if r["installed_measures"] else "."))
    if re.search(r"hot|worst|status|overview|summary|how (is|are)|risk|estate", q):
        r = run("estate_overview")["result"]
        lines = [f"Plant clock {r['plant_clock'].replace('T', ' ')}: {r['buildings']} buildings, "
                 f"{r['alerts']['active']} active alerts ({r['alerts']['needs_acknowledgement']} need acknowledgement)."]
        lines += [f"- {h['id']} {h['name'].split(' ', 2)[-1]}: WBGT est {h['wbgt_est']} °C ({h['level']})" for h in r["hottest_now"]]
        if r["scenario_running"]:
            lines.append(f"A SIMULATED scenario is running: {r['scenario_running']}.")
        return done("\n".join(lines))
    return done("I didn't catch that. " + HELP)
