"""Re-run the thermal model for some buildings from a point in simulated time and splice the
results into the stored series. History before `from_ts` is never changed.

Two parallel copies of the simulated world are kept:
  weather / readings                    what the app shows (may include an active scenario)
  weather_baseline / readings_baseline  the same world with no scenario, used to undo scenarios
"""
from datetime import timedelta

import numpy as np

from app.db import parse_ts, row_to_building, ts_str
from app.seed import READING_PROVENANCE
from app.thermal import model, weather

SPINUP_H = 72   # hours simulated before from_ts so building temperatures settle
TABLES = {"live": ("weather", "readings"), "baseline": ("weather_baseline", "readings_baseline")}


def weather_series(con, table="weather"):
    """Full hourly series: generator spin-up days + the stored (possibly modified) weather."""
    g = weather.generate()
    skip = weather.SPINUP_DAYS * 24
    rows = con.execute(f"SELECT ts, t_out, rh_out, ghi FROM {table} WHERE estate_id='demo' ORDER BY ts").fetchall()
    if len(rows) != len(g["ts"]) - skip:
        raise RuntimeError(f"{table} has {len(rows)} hours, expected {len(g['ts']) - skip}")
    w = {"ts": g["ts"], "t_out": g["t_out"].copy(), "rh_out": g["rh_out"].copy(), "ghi": g["ghi"].copy()}
    for k in ("t_out", "rh_out", "ghi"):
        w[k][skip:] = np.array([r[k] for r in rows], dtype=float)
    return w


def _slice(w, i0):
    return {k: (v[i0:] if k != "ts" else v[i0:]) for k, v in w.items()}


def resimulate(con, building_ids, from_ts=None, which=("live", "baseline"), overrides=None, provenance=None):
    """Recompute readings for building_ids with ts > from_ts (all hours if from_ts is None).
    overrides: {building_id: {param: value}} applied only to the 'live' copy (scenarios)."""
    if not building_ids:
        return 0
    if overrides is None and provenance is None:
        sc = active_scenario(con)
        if sc:   # an edit during a scenario is computed inside that scenario
            overrides, provenance = sc["params"].get("overrides") or {}, sc["provenance"]
    bs = [row_to_building(r) for r in con.execute(
        f"SELECT * FROM buildings WHERE id IN ({','.join('?' * len(building_ids))}) ORDER BY id", list(building_ids))]
    skip = weather.SPINUP_DAYS * 24
    written = 0
    for copy in which:
        wtable, rtable = TABLES[copy]
        w = weather_series(con, wtable)
        if from_ts is None:
            i0, keep_from = 0, skip
        else:
            idx = skip + int((parse_ts(from_ts) - w["ts"][skip]) / timedelta(hours=1))
            i0, keep_from = max(0, idx + 1 - SPINUP_H), idx + 1
        ov = [(overrides or {}).get(b["id"]) for b in bs] if copy == "live" else None
        out = model.simulate(bs, _slice(w, i0), ov)
        prov = provenance if (copy == "live" and provenance) else READING_PROVENANCE
        rows = []
        for j, b in enumerate(bs):
            for h in range(keep_from, len(w["ts"])):
                k = h - i0
                rows.append((b["id"], ts_str(w["ts"][h]), *(round(float(out[f][k, j]), 2) for f in
                             ("t_in", "rh_in", "t_roof", "t_globe_est", "t_nwb_est", "wbgt_est", "t_out")), prov))
        if from_ts is None:
            con.execute(f"DELETE FROM {rtable} WHERE building_id IN ({','.join('?' * len(bs))})", [b["id"] for b in bs])
        else:
            con.execute(f"DELETE FROM {rtable} WHERE ts>? AND building_id IN ({','.join('?' * len(bs))})",
                        [from_ts, *[b["id"] for b in bs]])
        con.executemany(f"INSERT INTO {rtable} VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
        written += len(rows)
    return written


def cursor(con):
    return con.execute("SELECT cursor_ts FROM sim_state WHERE id=1").fetchone()[0]


def active_scenario(con):
    import json
    r = con.execute("SELECT * FROM scenario_runs WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        return None
    d = dict(r)
    d["params"] = json.loads(d["params"])
    d["provenance"] = scenario_provenance(d["id"], d["label"])
    return d


def scenario_provenance(run_id, label):
    return f"SIMULATED scenario #{run_id} ({label}); model estimate, not a measurement"
