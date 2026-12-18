"""HeatSense real-data mode for KINFRA Thumba.

There is no indoor data from KINFRA buildings, so HeatShed never shows invented "KINFRA readings".
Instead this mode shows, side by side and labelled:
  * Real outdoor weather (Open-Meteo, or the clearly labelled sample if the user chooses it).
  * PHYSICS ESTIMATE: the HeatShed thermal model run on that real weather for a HYPOTHETICAL shed
    whose roof, ventilation and machine heat the user chooses. It is not a KINFRA building.
  * ML ESTIMATE: the promoted surrogate model on the same inputs (if one is promoted).
  * MEASURED readings from sensors registered at the KINFRA site (none until someone installs one).
"""
from datetime import datetime, timedelta

import numpy as np

from app.data.demo_estate import ROOF_TYPES
from app.services import iot
from app.services import weather as weather_svc
from app.thermal import model

ARCHETYPE_DEFAULT = {"roof_type": "metal_bare", "ach": 6.0, "machine_w_m2": 15.0, "workers": 30, "width_m": 30.0, "depth_m": 20.0,
                     "height_m": 7.0, "workload_class": "moderate"}


class SenseError(ValueError):
    pass


def archetype(v):
    a = {**ARCHETYPE_DEFAULT, **{k: x for k, x in (v or {}).items() if x is not None}}
    if a["roof_type"] not in ROOF_TYPES:
        raise SenseError("Unknown roof type")
    a.update(id="HYPOTHETICAL", name="Hypothetical shed at KINFRA Thumba", floor_area_m2=a["width_m"] * a["depth_m"], retrofits=[])
    return a


def weather_inputs(source):
    w = weather_svc.get_kinfra_weather(source)
    if not w["available"]:
        return None, w
    hours = w["hourly"]
    ts = [datetime.fromisoformat(h["time"]) for h in hours]
    arr = {}
    filled = 0
    for key, src in (("t_out", "temperature_2m"), ("rh_out", "relative_humidity_2m"), ("ghi", "shortwave_radiation")):
        v = np.array([np.nan if h[src] is None else h[src] for h in hours], dtype=float)
        bad = np.isnan(v)
        if bad.all():
            raise SenseError(f"Weather has no {src} values")
        if bad.any():
            filled += int(bad.sum())
            idx = np.arange(len(v))
            v[bad] = np.interp(idx[bad], idx[~bad], v[~bad])
        arr[key] = v
    return {"ts": ts, **arr, "interpolated_values": filled}, w


def _with_spinup(wx):
    """Repeat the first day three times before the real series so the shed starts warm."""
    first = 24 if len(wx["ts"]) >= 24 else len(wx["ts"])
    pre_ts, pre = [], {k: [] for k in ("t_out", "rh_out", "ghi")}
    for d in (3, 2, 1):
        pre_ts += [t - timedelta(days=d) for t in wx["ts"][:first]]
        for k in pre:
            pre[k] += list(wx[k][:first])
    out = {"ts": pre_ts + list(wx["ts"])}
    for k in pre:
        out[k] = np.concatenate([np.array(pre[k]), wx[k]])
    return out, len(pre_ts)


def estimate(source="live", arch=None):
    a = archetype(arch)
    wx, meta = weather_inputs(source)
    base = {"site": "KINFRA Thumba (Menamkulam), Thiruvananthapuram", "archetype": a, "weather_source": source}
    devices = iot.list_devices(None, "kinfra")
    sensor = iot.readings(site="kinfra", hours=48)
    if wx is None:
        return {**base, "available": False, "weather": {k: meta.get(k) for k in ("error", "hint", "last_attempt")},
                "devices": devices, "sensor_readings": sensor,
                "message": "Live weather is not available, so no estimate is made. Nothing is substituted; you can choose the labelled sample instead."}
    full, skip = _with_spinup(wx)
    out = model.simulate([a], full)
    series = [{"ts": wx["ts"][i].strftime("%Y-%m-%dT%H:%M"), "t_out": round(float(wx["t_out"][i]), 2), "rh_out": round(float(wx["rh_out"][i]), 1),
               "ghi": round(float(wx["ghi"][i]), 1), "t_in_est": round(float(out["t_in"][skip + i, 0]), 2),
               "wbgt_est": round(float(out["wbgt_est"][skip + i, 0]), 2), "t_roof_est": round(float(out["t_roof"][skip + i, 0]), 2)}
              for i in range(len(wx["ts"]))]
    ml = None
    try:
        from app.ml import predict as mlp
        ml = mlp.predict_series(a, full, skip)
    except Exception as e:  # no promoted model or ML not installed: say so, never fake
        ml = {"available": False, "reason": str(e) or e.__class__.__name__}
    if ml and ml.get("available"):
        for s, v in zip(series, ml["t_in"]):
            s["t_in_ml"] = v
    return {**base, "available": True,
            "weather": {"data_class": meta["data_class"], "is_live": meta["is_live"], "fetched_at": meta["fetched_at"],
                        "freshness": meta["freshness"], "provider": meta["provider"], "interpolated_values": wx["interpolated_values"]},
            "series": series, "ml": {k: v for k, v in (ml or {}).items() if k != "t_in"},
            "devices": devices, "sensor_readings": sensor,
            "labels": {"t_out": meta["data_class"], "t_in_est": "PHYSICS ESTIMATE for a hypothetical shed (not a KINFRA building, not a measurement)",
                       "t_in_ml": "ML ESTIMATE (surrogate of the physics model)", "sensor": "MEASURED (sensor) or TEST DEVICE, as labelled per reading"}}
