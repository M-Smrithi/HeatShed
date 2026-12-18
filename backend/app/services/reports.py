"""PDF and CSV reports. Everything is scoped to what the requesting user may see.

PDFs use the built-in Helvetica font, which has no rupee sign, so money is written "Rs".
Every report states that the estate is fictional and the values are simulated estimates.
"""
import csv
import io
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, Line, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.data.interventions import BY_ID
from app.db import connect, row_to_building
from app.services import actions, heatalert, heatdiagnose, satellite, simrun
from app.services import weather as weather_svc

BRAND = colors.HexColor("#B71C1C")
INK = colors.HexColor("#1d1f24")
MUTED = colors.HexColor("#5f646d")
LEVEL = {0: ("Normal", "#2e9e63"), 1: ("Caution", "#c9a227"), 2: ("Elevated", "#e0701f"), 3: ("Severe", "#d32f2f")}
DISCLAIMER = ("Fictional demo estate. Indoor values are SIMULATED model estimates, not measurements, and not certified occupational "
              "measurements. Alerts are simulated events; thresholds are demo settings, not a safety standard. Costs are planning estimates, "
              "not quotes. Satellite surface temperature is not air or indoor temperature.")



def _d(s):
    """Plant-calendar ISO date/time → DD-MM-YYYY [HH:MM] for printed reports (CSV keeps ISO)."""
    if not s:
        return "-"
    s = str(s)
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        out = f"{s[8:10]}-{s[5:7]}-{s[0:4]}"
        return out + (f" {s[11:16]}" if len(s) >= 16 else "")
    return s

def rs(v):
    if v is None:
        return "-"
    n = int(round(abs(v)))
    t = str(n)
    if len(t) > 3:
        head, tail = t[:-3], t[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        t = f"{head},{tail}"
    return f"{'-' if v < 0 else ''}Rs {t}"


def _styles():
    ss = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=20, textColor=INK, alignment=0, spaceAfter=4),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=12.5, textColor=BRAND, spaceBefore=10, spaceAfter=5),
        "body": ParagraphStyle("b", parent=ss["BodyText"], fontName="Helvetica", fontSize=9.5, leading=13, textColor=INK),
        "small": ParagraphStyle("s", parent=ss["BodyText"], fontName="Helvetica", fontSize=8, leading=10.5, textColor=MUTED),
        "cell": ParagraphStyle("c", parent=ss["BodyText"], fontName="Helvetica", fontSize=8, leading=10, textColor=INK),
        "warn": ParagraphStyle("w", parent=ss["BodyText"], fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=colors.HexColor("#8a4b00"),
                               backColor=colors.HexColor("#fff3e0"), borderPadding=5),
    }


def _table(rows, widths, st, header=True, zebra=True):
    data = [[Paragraph(str(c), st["cell"]) if not isinstance(c, Paragraph) else c for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#d9dbe0")),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f3e5e5")), ("LINEBELOW", (0, 0), (-1, 0), 0.8, BRAND)]
    if zebra:
        style += [("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fafafa")])]
    t.setStyle(TableStyle(style))
    return t


def _footer(user, kind):
    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        w, _ = doc.pagesize
        canvas.drawString(15 * mm, 9 * mm, f"HeatShed {kind} · generated for {user['email']} · {datetime.now(ZoneInfo('Asia/Kolkata')).strftime('%d-%m-%Y %H:%M')} IST")
        canvas.drawRightString(w - 15 * mm, 9 * mm, f"Page {doc.page} · simulated estimates, fictional estate")
        canvas.setStrokeColor(BRAND)
        canvas.setLineWidth(2)
        canvas.line(15 * mm, doc.pagesize[1] - 10 * mm, w - 15 * mm, doc.pagesize[1] - 10 * mm)
        canvas.restoreState()
    return draw


def _scope_ids(con, user):
    ids = [r[0] for r in con.execute("SELECT id FROM buildings WHERE is_active=1 AND estate_id='demo' ORDER BY id")]
    return ids if user["role"] == "admin" else [b for b in ids if b in user["building_ids"]]


def _building_rows(con, ids, cur):
    out = []
    day = cur[:10] + "T00:00"
    for bid in ids:
        b = row_to_building(con.execute("SELECT * FROM buildings WHERE id=?", (bid,)).fetchone())
        r = con.execute("SELECT * FROM readings WHERE building_id=? AND ts<=? ORDER BY ts DESC LIMIT 1", (bid, cur)).fetchone()
        pk = con.execute("SELECT MAX(wbgt_est), MAX(t_in) FROM readings WHERE building_id=? AND ts>=? AND ts<=?", (bid, day, cur)).fetchone()
        a = con.execute("SELECT severity, workflow FROM alerts WHERE building_id=? AND status='open'", (bid,)).fetchone()
        out.append({"b": b, "level": heatalert.current_level(con, bid), "r": dict(r) if r else {}, "peak_wbgt": pk[0], "peak_t_in": pk[1],
                    "alert": dict(a) if a else None})
    return out


def estate_pdf(user) -> bytes:
    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
                            title="HeatShed estate heat report", author="HeatShed")
    with connect() as con:
        cur = simrun.cursor(con)
        sc = simrun.active_scenario(con)
        ids = _scope_ids(con, user)
        rows = _building_rows(con, ids, cur)
        plans = [dict(p) for p in con.execute("SELECT * FROM fix_plans ORDER BY id DESC")]
    plans = [p for p in plans if p["building_id"] in ids]
    scope = None if user["role"] == "admin" else user["building_ids"]
    s = heatalert.summary(scope)
    acts = actions.list_actions(scope, "open")
    asum = actions.summary(scope)
    alerts = heatalert.list_alerts("open", None, scope, limit=40)
    el = [Paragraph("HeatShed estate heat report", st["title"]),
          Paragraph(f"Fictional demo estate · plant clock {_d(cur)} · "
                    f"{'all buildings' if user['role'] == 'admin' else 'buildings assigned to ' + user['name']} ({len(ids)})", st["body"]),
          Spacer(1, 4), Paragraph(DISCLAIMER, st["small"])]
    if sc:
        el += [Spacer(1, 6), Paragraph(f"SIMULATED SCENARIO RUNNING: #{sc['id']} {sc['label']}. Values after {sc['start_sim_ts'].replace('T', ' ')} "
                                       "come from invented weather for a demonstration.", st["warn"])]
    counts = {i: sum(1 for r in rows if r["level"] == i) for i in range(4)}
    el += [Paragraph("Summary", st["h2"]),
           _table([["Heat level now", "Buildings", "Alerts", "Count", "Work orders", "Count"],
                   ["Severe", counts[3], "Active", s["active"], "Open", asum["open"]],
                   ["Elevated", counts[2], "Need acknowledgement", s["needs_acknowledgement"], "Overdue (plant clock)", asum["overdue"]],
                   ["Caution", counts[1], "Escalated", s["escalated"], "Awaiting verification", asum["awaiting_verification"]],
                   ["Normal", counts[0], "Critical now", s["active_critical"], "Verified", asum["verified"]]],
                  [38 * mm, 25 * mm, 45 * mm, 20 * mm, 45 * mm, 20 * mm], st)]
    el += [Paragraph("Buildings", st["h2"])]
    tbl = [["ID", "Name", "Roof", "Level now", "WBGT est now", "Today's peak WBGT est", "Peak indoor air", "Open alert", "Installed measures"]]
    for r in sorted(rows, key=lambda x: (-x["level"], -(x["peak_wbgt"] or 0))):
        lab, col = LEVEL[r["level"]]
        tbl.append([r["b"]["id"], r["b"]["name"], r["b"]["roof_label"], Paragraph(f'<font color="{col}"><b>{lab}</b></font>', st["cell"]),
                    f"{r['r'].get('wbgt_est', '-')} °C", f"{round(r['peak_wbgt'], 1) if r['peak_wbgt'] else '-'} °C",
                    f"{round(r['peak_t_in'], 1) if r['peak_t_in'] else '-'} °C",
                    f"{r['alert']['severity']} ({r['alert']['workflow']})" if r["alert"] else "-",
                    ", ".join(BY_ID[m]["label"] for m in r["b"]["retrofits"]) or "-"])
    el.append(_table(tbl, [16 * mm, 42 * mm, 46 * mm, 20 * mm, 22 * mm, 26 * mm, 22 * mm, 30 * mm, 43 * mm], st))
    el += [Paragraph(f"Active alerts ({len(alerts)})", st["h2"])]
    if alerts:
        el.append(_table([["#", "Building", "Severity (peak / now)", "Workflow", "Opened", "Why"]] +
                         [[a["id"], a["building_id"], f"{a['severity']} / {a.get('current_severity') or '-'}", a["workflow"], _d(a["opened_ts"]),
                           a["trigger"]["explanation"][:180]] for a in alerts[:30]],
                         [12 * mm, 18 * mm, 30 * mm, 24 * mm, 28 * mm, 155 * mm], st))
    else:
        el.append(Paragraph("No active alerts at this plant-clock time.", st["body"]))
    el += [Paragraph(f"Open work orders ({len(acts)})", st["h2"])]
    if acts:
        el.append(_table([["#", "Building", "Title", "Priority", "Status", "Due", "Assignee", "Est. cost"]] +
                         [[a["id"], a["building_id"], a["title"], a["priority"], a["status"].replace("_", " "),
                           _d(a["due_date"]) + (" OVERDUE" if a["overdue"] else ""), (a["assignee"] or {}).get("name", "-"), rs(a["estimated_cost"])]
                          for a in acts[:40]], [12 * mm, 18 * mm, 80 * mm, 20 * mm, 24 * mm, 30 * mm, 35 * mm, 28 * mm], st))
    else:
        el.append(Paragraph("No open work orders.", st["body"]))
    if plans:
        el += [Paragraph(f"Saved plans ({len(plans)})", st["h2"])]
        prow = [["#", "Building", "Plan", "Measures", "Capital", "NPV low / central / high", "Payback", "Status"]]
        for p in plans[:30]:
            sm = json.loads(p["summary"])
            prow.append([p["id"], p["building_id"], p["name"], ", ".join(BY_ID[m]["label"] for m in json.loads(p["measures"]) if m in BY_ID),
                         rs(sm["capex"]), f"{rs(sm['npv_low'])} / {rs(sm['npv_central'])} / {rs(sm['npv_high'])}",
                         f"{sm['payback_years']} y" if sm["payback_years"] is not None else "-", p["status"]])
        el.append(_table(prow, [10 * mm, 18 * mm, 58 * mm, 55 * mm, 24 * mm, 54 * mm, 16 * mm, 20 * mm], st))
    el += [PageBreak(), Paragraph("Data sources and limitations", st["h2"])]
    obs = satellite.list_observations()
    w = weather_svc.status()
    lines = [
        "Demo-estate readings: two-node thermal model (roof and indoor air) on synthetic hot-season weather (seed 42). "
        "WBGT is estimated from simulated indoor air, humidity and globe temperature.",
        "Alerts: HeatShed rules (WBGT estimate by workload class, and indoor air temperature); levels must persist for 2 readings.",
        f"Real weather for KINFRA Thumba (separate from the demo): Open-Meteo last success {w['open_meteo']['last_success'] or 'never'}; "
        f"NASA POWER {w['nasa_power']['last_success'] or 'not downloaded'}.",
        (f"Landsat surface temperature {_d(obs[0]['acquisition_date'])}: {obs[0]['valid_pixels']} of {obs[0]['total_pixels']} pixels valid, "
         f"{obs[0]['campus'].get('valid_pixels_touching')} valid over the provisional campus, so "
         f"{'usable' if obs[0]['usable_for_campus'] else 'not usable'} for the campus.") if obs else "No Landsat scene loaded.",
        "KINFRA campus outline: OpenStreetMap, provisional, not an official boundary.",
        "HeatFix and HeatROI: same thermal model on the reference month; costs are HeatShed planning estimates; productivity uses about 2%/°C "
        "(Somanathan et al. 2021, JPE) with a 1-3% sensitivity range.",
        "Units: temperatures in degrees C; WBGT is an ESTIMATE in degrees C; money in Indian rupees (Rs); areas in sq m; dates are DD-MM-YYYY; times are the simulated plant clock (IST).",
    ] + _model_lines()
    el += [Paragraph(f"• {x}", st["body"]) for x in lines]
    doc.build(el, onFirstPage=_footer(user, "estate report"), onLaterPages=_footer(user, "estate report"))
    return buf.getvalue()


def _model_lines():
    """Model versions in use, from the ML registry (none of them changes the figures above unless stated)."""
    try:
        from app.ml import registry
        ms = [m for m in registry.list_models() if m["status"] == "promoted"]
    except Exception:  # noqa: BLE001 - the registry is optional for reports
        ms = []
    if not ms:
        return ["Machine-learning models: none promoted. All figures in this report come from the physics model and rules above."]
    out = ["Machine-learning models promoted (shown as separate, labelled views in the app; the figures in this report come from the physics model):"]
    for m in ms:
        c = m["card"]
        tag = ("surrogate of the physics model, not trained on measurements" if m["name"] == "indoor_surrogate"
               else "ORNL office-building reference experiment (USA), not validated for KINFRA or Kerala factories" if m["name"].startswith("indoor_empirical_ornl")
               else c.get("kind", ""))
        out.append(f"   {m['name']} v{m['version']} ({m['algorithm']}), test MAE {c['metrics']['test']['mae_t_in']} C: {tag}.")
    return out


def _chart(rows, thresholds):
    d = Drawing(250 * mm, 62 * mm)
    lp = LinePlot()
    lp.x, lp.y, lp.width, lp.height = 14 * mm, 10 * mm, 230 * mm, 46 * mm
    pts = lambda k: [(i, r[k]) for i, r in enumerate(rows)]
    lp.data = [pts("wbgt_est"), pts("t_in"), pts("t_out")]
    for i, c in enumerate(("#d32f2f", "#e0701f", "#8a8f98")):
        lp.lines[i].strokeColor = colors.HexColor(c)
        lp.lines[i].strokeWidth = 1.6 if i == 0 else 1
    vals = [v for s in lp.data for _, v in s] + [thresholds["red"]]
    lp.yValueAxis.valueMin, lp.yValueAxis.valueMax = int(min(vals)) - 1, int(max(vals)) + 2
    lp.xValueAxis.valueMin, lp.xValueAxis.valueMax = 0, max(1, len(rows) - 1)
    step = max(1, len(rows) // 6)
    lp.xValueAxis.valueSteps = list(range(0, len(rows), step))
    lp.xValueAxis.labelTextFormat = lambda i: (_d(rows[int(i)]["ts"])[:5] + rows[int(i)]["ts"][10:16].replace("T", " ")) if int(i) < len(rows) else ""
    lp.xValueAxis.labels.fontSize = lp.yValueAxis.labels.fontSize = 7
    d.add(lp)
    for key, col in (("orange", "#e0701f"), ("red", "#d32f2f")):
        y = lp.y + (thresholds[key] - lp.yValueAxis.valueMin) / (lp.yValueAxis.valueMax - lp.yValueAxis.valueMin) * lp.height
        d.add(Line(lp.x, y, lp.x + lp.width, y, strokeColor=colors.HexColor(col), strokeDashArray=[3, 2], strokeWidth=0.6))
        d.add(String(lp.x + lp.width + 1, y - 2, key, fontSize=6.5, fillColor=colors.HexColor(col)))
    d.add(String(lp.x, lp.y + lp.height + 4, "WBGT est (red), indoor air (orange), outdoor (grey), °C - simulated", fontSize=7.5, fillColor=MUTED))
    return d


def building_pdf(user, bid) -> bytes:
    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
                            title=f"HeatShed building report {bid}", author="HeatShed")
    with connect() as con:
        cur = simrun.cursor(con)
        b = row_to_building(con.execute("SELECT * FROM buildings WHERE id=?", (bid,)).fetchone())
        cfg = heatalert.get_config(con)[b["workload_class"]]
        th = heatalert.thresholds(cfg)
        rows = [dict(r) for r in con.execute("SELECT * FROM (SELECT * FROM readings WHERE building_id=? AND ts<=? ORDER BY ts DESC LIMIT 72) ORDER BY ts", (bid, cur))]
        lvl = heatalert.current_level(con, bid)
        plans = [dict(p) for p in con.execute("SELECT * FROM fix_plans WHERE building_id=? ORDER BY id DESC", (bid,))]
    al = heatalert.list_alerts(None, bid, None, limit=10)
    acts = actions.list_actions(None, None, None, bid)
    dg = heatdiagnose.diagnose(bid)
    r = rows[-1] if rows else {}
    lab, col = LEVEL[lvl]
    el = [Paragraph(f"{b['name']} ({bid})", st["title"]),
          Paragraph(f"Plant clock {_d(cur)} · level now <font color='{col}'><b>{lab}</b></font> · {b['use_type']} · "
                    f"{b['workers']} workers ({b['workload_class']} work)", st["body"]), Spacer(1, 3), Paragraph(DISCLAIMER, st["small"]),
          Paragraph("Building", st["h2"]),
          _table([["Roof", b["roof_label"], "Floor area", f"{b['floor_area_m2']:,.0f} sq m", "Height", f"{b['height_m']} m"],
                  ["Ventilation", f"{b['ach']} air changes/h", "Machine heat", f"{b['machine_w_m2']} W per sq m", "Installed measures",
                   ", ".join(BY_ID[m]["label"] for m in b["retrofits"]) or "none"],
                  ["WBGT est now", f"{r.get('wbgt_est', '-')} °C", "Indoor air now", f"{r.get('t_in', '-')} °C", "Thresholds (WBGT est)",
                   f"caution {th['yellow']} · elevated {th['orange']} · severe {th['red']} °C"]],
                 [30 * mm, 55 * mm, 28 * mm, 40 * mm, 36 * mm, 78 * mm], st, header=False)]
    if rows:
        el += [Paragraph("Last 72 hours", st["h2"]), _chart(rows, th)]
    el += [Paragraph("Likely causes (HeatDiagnose)", st["h2"]),
           _table([["Cause", "Status", "Confidence", "Evidence"]] +
                  [[c["label"], c["status"], c["confidence"], "; ".join(f"{e['check']} ({'yes' if e['passed'] else 'no'})" for e in c["evidence"][:4])]
                   for c in dg["causes"]], [50 * mm, 22 * mm, 22 * mm, 173 * mm], st)]
    sec = [Paragraph(f"Recent alerts ({len(al)})", st["h2"])]
    sec.append(_table([["#", "Severity", "Workflow", "Opened", "Closed", "Resolution"]] +
                      [[a["id"], a["severity"], a["workflow"], _d(a["opened_ts"]), _d(a["closed_ts"]) if a["closed_ts"] else "active",
                        (a["resolution_reason"] or "-")[:120]] for a in al], [12 * mm, 22 * mm, 26 * mm, 32 * mm, 32 * mm, 143 * mm], st)
               if al else Paragraph("No alerts yet.", st["body"]))
    el.append(KeepTogether(sec))
    if plans:
        el += [Paragraph("Saved plans", st["h2"]),
               _table([["#", "Plan", "Capital", "NPV central", "Payback", "Shift WBGT before → after", "Status"]] +
                      [[p["id"], p["name"], rs(json.loads(p["summary"])["capex"]), rs(json.loads(p["summary"])["npv_central"]),
                        json.loads(p["summary"])["payback_years"] or "-",
                        f"{json.loads(p['summary'])['baseline']['shift_mean_wbgt']} → {json.loads(p['summary'])['with_fix']['shift_mean_wbgt']} °C", p["status"]]
                       for p in plans], [10 * mm, 80 * mm, 28 * mm, 30 * mm, 18 * mm, 55 * mm, 25 * mm], st)]
    if acts:
        el += [Paragraph("Work orders", st["h2"]),
               _table([["#", "Title", "Priority", "Status", "Due", "Verification"]] +
                      [[a["id"], a["title"], a["priority"], a["status"].replace("_", " "), _d(a["due_date"]) + (" OVERDUE" if a["overdue"] else ""),
                        ((a["verification"] or {}).get("check") or {}).get("state", "manual" if a["verification"] else "-")] for a in acts],
                      [10 * mm, 110 * mm, 22 * mm, 26 * mm, 40 * mm, 59 * mm], st)]
    doc.build(el, onFirstPage=_footer(user, f"building report {bid}"), onLaterPages=_footer(user, f"building report {bid}"))
    return buf.getvalue()


# ------------------------------------------------------------------ CSV
CSV_KINDS = ("buildings", "alerts", "actions", "plans", "readings", "audit")


def csv_export(user, kind, building_id=None, days=7):
    out = io.StringIO()
    w = csv.writer(out)
    with connect() as con:
        ids = _scope_ids(con, user)
        if kind == "buildings":
            cols = ["id", "name", "use_type", "roof_label", "floor_area_m2", "height_m", "ach", "machine_w_m2", "workers", "workload_class", "retrofits", "provenance"]
            w.writerow(cols + ["data_class"])
            for bid in ids:
                b = row_to_building(con.execute("SELECT * FROM buildings WHERE id=?", (bid,)).fetchone())
                w.writerow([";".join(b[c]) if c == "retrofits" else b[c] for c in cols] + ["fictional building"])
        elif kind == "alerts":
            w.writerow(["id", "building_id", "severity_peak", "status", "workflow", "rule", "opened_ts", "closed_ts", "peak_wbgt_est",
                        "acknowledged_by", "assignee", "resolved_by", "resolution_reason", "scenario_id", "source_class"])
            for a in heatalert.list_alerts(None, None, None if user["role"] == "admin" else ids, limit=100000):
                w.writerow([a["id"], a["building_id"], a["severity"], a["status"], a["workflow"], a["rule"], a["opened_ts"], a["closed_ts"],
                            a["peak_wbgt_est"], a["acknowledged_by"], (a["assignee"] or {}).get("email"), a["resolved_by"], a["resolution_reason"],
                            a["scenario_id"], a["source_class"]])
        elif kind == "actions":
            w.writerow(["id", "building_id", "title", "kind", "measures", "priority", "status", "assignee", "due_date", "overdue", "estimated_cost_inr",
                        "created_by", "completed_by", "applied_to_model", "verified_by", "verification_state"])
            for a in actions.list_actions(None if user["role"] == "admin" else ids):
                w.writerow([a["id"], a["building_id"], a["title"], a["kind"], ";".join(a["measures"]), a["priority"], a["status"],
                            (a["assignee"] or {}).get("email"), a["due_date"], a["overdue"], a["estimated_cost"], a["created_by"], a["completed_by"],
                            a["applied_to_model"], a["verified_by"], ((a["verification"] or {}).get("check") or {}).get("state")])
        elif kind == "plans":
            w.writerow(["id", "name", "building_id", "measures", "source", "capex_inr", "npv_low_inr", "npv_central_inr", "npv_high_inr",
                        "payback_years", "status", "created_by", "created_at", "data_class"])
            for p in con.execute("SELECT * FROM fix_plans ORDER BY id"):
                if p["building_id"] not in ids:
                    continue
                s = json.loads(p["summary"])
                w.writerow([p["id"], p["name"], p["building_id"], ";".join(json.loads(p["measures"])), p["source"], s["capex"], s["npv_low"],
                            s["npv_central"], s["npv_high"], s["payback_years"], p["status"], p["created_by"], p["created_at"], s["data_class"]])
        elif kind == "readings":
            if not building_id or building_id not in ids:
                raise PermissionError("Choose a building you can access")
            cur = simrun.cursor(con)
            w.writerow(["building_id", "ts", "t_out", "t_in", "rh_in", "t_roof", "t_globe_est", "t_nwb_est", "wbgt_est", "provenance"])
            for r in con.execute("SELECT * FROM (SELECT * FROM readings WHERE building_id=? AND ts<=? ORDER BY ts DESC LIMIT ?) ORDER BY ts",
                                 (building_id, cur, days * 24)):
                w.writerow([r["building_id"], r["ts"], r["t_out"], r["t_in"], r["rh_in"], r["t_roof"], r["t_globe_est"], r["t_nwb_est"], r["wbgt_est"], r["provenance"]])
        elif kind == "audit":
            if user["role"] != "admin":
                raise PermissionError("Admin only")
            w.writerow(["id", "ts", "user_email", "action", "object_type", "object_id", "detail"])
            for r in con.execute("SELECT * FROM audit_log ORDER BY id"):
                w.writerow([r["id"], r["ts"], r["user_email"], r["action"], r["object_type"], r["object_id"], r["detail"]])
        else:
            raise ValueError("Unknown export")
    return out.getvalue()
