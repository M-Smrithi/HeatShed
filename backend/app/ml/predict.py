"""Predictions from the PROMOTED indoor surrogate. Every output is labelled ML ESTIMATE and comes
with the model version and its test error against the physics model."""
import numpy as np

from app.db import connect, row_to_building
from app.services import simrun
from app.thermal import model as physics
from app.thermal import weather as wgen

from . import registry
from .train import B_FEATURES, weather_frame

LABEL = "ML ESTIMATE (surrogate of the HeatShed physics model; not a measurement, not validated on real buildings)"


def _model():
    m = registry.promoted("indoor_surrogate")
    if m is None:
        raise LookupError("No indoor_surrogate model has been promoted. Train one in Admin → ML models.")
    return m, registry.load(m)


def _features(b, w, skip):
    f = weather_frame(w).iloc[skip:].reset_index(drop=True)
    p = physics.building_params([b])
    for k in B_FEATURES:
        f[k] = float(p[k][0])
    return f


def predict_series(b, w, skip):
    m, bundle = _model()
    f = _features(b, w, skip)
    X = f[bundle["features"]]
    return {"available": True, "model": f"{m['name']} v{m['version']} ({m['algorithm']})", "label": LABEL,
            "test_mae_t_in": m["card"]["metrics"]["test"]["mae_t_in"],
            "t_in": [round(float(v), 2) for v in bundle["t_in"].predict(X)], "wbgt": [round(float(v), 2) for v in bundle["wbgt"].predict(X)]}


def predict_building(bid, hours=72):
    """Surrogate vs physics for a demo building over the last `hours` of the plant clock."""
    with connect() as con:
        b = row_to_building(con.execute("SELECT * FROM buildings WHERE id=?", (bid,)).fetchone())
        w = simrun.weather_series(con, "weather")
        cur = simrun.cursor(con)
        phys = {r["ts"]: dict(r) for r in con.execute("SELECT ts, t_in, wbgt_est FROM readings WHERE building_id=? AND ts<=? ORDER BY ts DESC LIMIT ?",
                                                     (bid, cur, hours))}
    skip = wgen.SPINUP_DAYS * 24
    r = predict_series(b, w, skip)
    keys = [t.strftime("%Y-%m-%dT%H:%M") for t in w["ts"][skip:]]
    series = [{"ts": k, "t_in_ml": r["t_in"][i], "wbgt_ml": r["wbgt"][i], "t_in_physics": phys[k]["t_in"], "wbgt_physics": phys[k]["wbgt_est"]}
              for i, k in enumerate(keys) if k in phys]
    err = [abs(s["t_in_ml"] - s["t_in_physics"]) for s in series]
    return {**{k: v for k, v in r.items() if k not in ("t_in", "wbgt")}, "building_id": bid, "series": series,
            "mae_vs_physics_window": round(float(np.mean(err)), 3) if err else None}
