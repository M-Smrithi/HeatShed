"""Training with chronological validation and promotion gates.

indoor_surrogate   learns HeatShed's physics model (indoor air and WBGT estimate from weather and
                   building properties). Training data = physics model output for many randomised
                   sheds on (a) the synthetic month and (b) any ingested REAL outdoor weather.
                   It is a fast emulator of the physics model, NOT a model of measured buildings.
outdoor_nowcast    next-hour outdoor air temperature from recent hours (ingested NASA POWER / ERA5-Land).
indoor_empirical   indoor air temperature from outdoor temperature history, trained on an ingested
                   indoor time-series dataset (ORNL / Bremen). Those are not Kerala factories.

Splits are chronological: train = first 60 % of hours, validation = next 20 %, test = last 20 %.
The surrogate is also tested on sheds it never saw (archetype hold-out).
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression

from app.data.demo_estate import ROOF_TYPES
from app.thermal import model as physics
from app.thermal import weather as wgen

from . import datasets, registry

ROOFS = list(ROOF_TYPES)
WX_FEATURES = ["t_out", "rh_out", "ghi", "hour_sin", "hour_cos", "on_shift", "t_out_l1", "t_out_l2", "t_out_l3", "t_out_l6",
               "ghi_l1", "ghi_l2", "ghi_l3", "ghi_r6", "t_out_r24"]
B_FEATURES = ["absorptance", "emissivity", "u_in", "rad_share", "c_roof", "ach", "machine_w_m2", "height_m", "wall_ratio", "solar_factor"]
SURROGATE_FEATURES = WX_FEATURES + B_FEATURES
GATES = {"indoor_surrogate": {"max_test_mae": 1.0, "max_holdout_mae": 1.5, "min_gain_vs_baseline": 0.25},
         "outdoor_nowcast": {"max_test_mae": 1.5, "min_gain_vs_baseline": 0.10},
         "indoor_empirical": {"max_test_mae": 1.5, "min_gain_vs_baseline": 0.10}}


def algorithms(names=("rf", "hgb", "xgboost", "lightgbm"), seed=0):
    out, skipped = {}, {}
    for n in names:
        if n == "rf":
            out[n] = lambda: RandomForestRegressor(n_estimators=120, max_depth=16, min_samples_leaf=2, n_jobs=-1, random_state=seed)
        elif n == "hgb":
            out[n] = lambda: HistGradientBoostingRegressor(max_iter=400, learning_rate=0.08, random_state=seed)
        elif n == "xgboost":
            try:
                import xgboost as xgb
                out[n] = lambda: xgb.XGBRegressor(n_estimators=500, max_depth=7, learning_rate=0.06, subsample=0.9, n_jobs=4, random_state=seed)
            except Exception as e:  # not installed, or libomp missing on macOS
                skipped[n] = f"{e.__class__.__name__}: {str(e)[:120]}"
        elif n == "lightgbm":
            try:
                import lightgbm as lgb
                out[n] = lambda: lgb.LGBMRegressor(n_estimators=500, learning_rate=0.06, num_leaves=63, random_state=seed, verbose=-1)
            except Exception as e:
                skipped[n] = f"{e.__class__.__name__}: {str(e)[:120]}"
    return out, skipped


def _mae(a, b):
    return float(np.mean(np.abs(np.asarray(a) - np.asarray(b))))


def _metrics(y, p):
    y, p = np.asarray(y), np.asarray(p)
    return {"mae": round(_mae(y, p), 3), "rmse": round(float(np.sqrt(np.mean((y - p) ** 2))), 3), "bias": round(float(np.mean(p - y)), 3),
            "p95_abs_error": round(float(np.percentile(np.abs(y - p), 95)), 3), "n": int(len(y))}


def weather_frame(w):
    """Features from an hourly weather dict (ts, t_out, rh_out, ghi)."""
    df = pd.DataFrame({"ts": pd.to_datetime(list(w["ts"])), "t_out": w["t_out"], "rh_out": w["rh_out"], "ghi": w["ghi"]})
    h = df["ts"].dt.hour
    df["hour_sin"], df["hour_cos"] = np.sin(2 * np.pi * h / 24), np.cos(2 * np.pi * h / 24)
    df["on_shift"] = ((df["ts"].dt.day_of_week <= 5) & (h >= 8) & (h < 17)).astype(float)
    for k in (1, 2, 3, 6):
        df[f"t_out_l{k}"] = df["t_out"].shift(k)
    for k in (1, 2, 3):
        df[f"ghi_l{k}"] = df["ghi"].shift(k)
    df["ghi_r6"] = df["ghi"].rolling(6, min_periods=1).mean()
    df["t_out_r24"] = df["t_out"].rolling(24, min_periods=1).mean()
    return df.bfill()


def random_sheds(n, seed=0):
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        w, d = rng.uniform(15, 60), rng.uniform(12, 45)
        out.append({"id": f"S{i}", "roof_type": ROOFS[i % len(ROOFS)], "ach": float(rng.uniform(1, 18)), "machine_w_m2": float(rng.uniform(0, 60)),
                    "height_m": float(rng.uniform(4, 12)), "width_m": w, "depth_m": d, "floor_area_m2": w * d, "workers": int(rng.integers(5, 80)),
                    "retrofits": []})
    return out


def surrogate_rows(sheds, w, skip):
    out = physics.simulate(sheds, w)
    wf = weather_frame(w).iloc[skip:].reset_index(drop=True)
    p = physics.building_params(sheds)
    frames = []
    for j in range(len(sheds)):
        f = wf.copy()
        for k in B_FEATURES:
            f[k] = float(p[k][j])
        f["shed"] = j
        f["y_t_in"] = out["t_in"][skip:, j]
        f["y_wbgt"] = out["wbgt_est"][skip:, j]
        frames.append(f)
    return pd.concat(frames, ignore_index=True)


def _chrono(df, col="ts"):
    t = np.sort(df[col].unique())
    a, b = t[int(len(t) * 0.6)], t[int(len(t) * 0.8)]
    return df[df[col] < a], df[(df[col] >= a) & (df[col] < b)], df[df[col] >= b]


def _real_weather():
    """Ingested REAL outdoor weather (never sample) for extra surrogate training, if present."""
    out = []
    for did in ("era5_land", "nasa_power"):
        try:
            df, man = datasets.load(did)
        except ValueError:
            continue
        if man["is_sample"]:
            continue
        df = df.dropna(subset=["t_out", "rh_out", "ghi"]).tail(24 * 120)
        if len(df) >= 24 * 14:
            out.append((did, {"ts": list(df["ts"].dt.to_pydatetime()), "t_out": df["t_out"].to_numpy(float),
                              "rh_out": df["rh_out"].to_numpy(float), "ghi": df["ghi"].to_numpy(float)}))
    return out


def _gates(name, test_mae, base_mae, holdout_mae=None, data_class="", chrono_ok=True, sample_label="Trained on non-sample data"):
    g = GATES[name]
    checks = [{"name": sample_label, "passed": "SAMPLE" not in data_class, "detail": data_class},
              {"name": "Chronological split (test period after training period)", "passed": bool(chrono_ok)},
              {"name": f"Test MAE ≤ {g['max_test_mae']} °C", "passed": test_mae <= g["max_test_mae"], "detail": round(test_mae, 3)},
              {"name": f"Beats the simple baseline by ≥ {int(g['min_gain_vs_baseline'] * 100)}%",
               "passed": test_mae <= base_mae * (1 - g["min_gain_vs_baseline"]), "detail": f"model {test_mae:.3f} vs baseline {base_mae:.3f}"}]
    if holdout_mae is not None:
        checks.append({"name": f"Unseen sheds MAE ≤ {g['max_holdout_mae']} °C", "passed": holdout_mae <= g["max_holdout_mae"], "detail": round(holdout_mae, 3)})
    return {"passed": all(c["passed"] for c in checks), "checks": checks}


def train_surrogate(n_sheds=48, algos=("rf", "hgb", "xgboost", "lightgbm"), user_email="cli", seed=0):
    sheds = random_sheds(n_sheds, seed)
    hold = set(range(0, n_sheds, 6))                       # every 6th shed never seen in training
    w = wgen.generate()
    parts = [("synthetic month (seed 42)", surrogate_rows(sheds, w, wgen.SPINUP_DAYS * 24))]
    for did, rw in _real_weather():
        spin = {k: (np.concatenate([np.asarray(v[:72]), np.asarray(v)]) if k != "ts" else
                    [t - pd.Timedelta(days=3) for t in v[:72]] + list(v)) for k, v in rw.items()}
        parts.append((f"real weather: {did}", surrogate_rows(sheds, spin, 72)))
    df = pd.concat([p for _, p in parts], ignore_index=True)
    seen, unseen = df[~df["shed"].isin(hold)], df[df["shed"].isin(hold)]
    tr, va, te = _chrono(seen)
    _, _, te_unseen = _chrono(unseen)
    chrono_ok = tr["ts"].max() < te["ts"].min()
    base = LinearRegression().fit(tr[["t_out", "ghi"]], tr["y_t_in"])
    base_mae = _mae(te["y_t_in"], base.predict(te[["t_out", "ghi"]]))
    cands, skipped = algorithms(algos, seed)
    results, best = {}, None
    for name, make in cands.items():
        m = make().fit(tr[SURROGATE_FEATURES], tr[["y_t_in"]].values.ravel())
        val = _mae(va["y_t_in"], m.predict(va[SURROGATE_FEATURES]))
        results[name] = {"val_mae_t_in": round(val, 3)}
        if best is None or val < results[best]["val_mae_t_in"]:
            best = name
    if best is None:
        raise RuntimeError("No algorithm available")
    m_t = cands[best]().fit(tr[SURROGATE_FEATURES], tr["y_t_in"])
    m_w = cands[best]().fit(tr[SURROGATE_FEATURES], tr["y_wbgt"])
    test = {"t_in": _metrics(te["y_t_in"], m_t.predict(te[SURROGATE_FEATURES])), "wbgt": _metrics(te["y_wbgt"], m_w.predict(te[SURROGATE_FEATURES]))}
    hold_m = {"t_in": _metrics(te_unseen["y_t_in"], m_t.predict(te_unseen[SURROGATE_FEATURES])),
              "wbgt": _metrics(te_unseen["y_wbgt"], m_w.predict(te_unseen[SURROGATE_FEATURES]))}
    data_class = "PHYSICS-MODEL OUTPUT (" + "; ".join(n for n, _ in parts) + ")"
    gates = _gates("indoor_surrogate", test["t_in"]["mae"], base_mae, hold_m["t_in"]["mae"], data_class, chrono_ok,
                   sample_label="No sample/fixture weather files used (inputs may still be generated weather; targets are physics-model output)")
    provenance = {
        "targets": "PHYSICS-MODEL OUTPUT: indoor air and WBGT estimates computed by HeatShed's thermal model. No measured indoor data.",
        "weather_inputs": [{"source": n, "type": "GENERATED (synthetic, not observed)" if n.startswith("synthetic") else "REAL (ingested observations/reanalysis)",
                            "rows": int(len(p))} for n, p in parts],
        "buildings": f"{n_sheds} randomised shed configurations (not real buildings); {len(hold)} held out entirely",
    }
    card = {"algorithm": best, "targets": ["t_in", "wbgt_est"], "features": SURROGATE_FEATURES,
            "kind": "SURROGATE of the HeatShed physics model",
            "intended_use": "Fast estimate of what the HeatShed physics model would give, for screening and what-if exploration.",
            "not_for": ["Presenting as measured indoor temperature", "Certified occupational heat assessment",
                        "Any claim of validation on real Kerala factories (no such data was used)"],
            "validated_for": [],
            "provenance": provenance,
            "data": {"data_class": data_class, "sheds": n_sheds, "holdout_sheds": len(hold), "rows": int(len(df)),
                     "train_rows": int(len(tr)), "val_rows": int(len(va)), "test_rows": int(len(te)),
                     "train_period": [str(tr["ts"].min()), str(tr["ts"].max())], "test_period": [str(te["ts"].min()), str(te["ts"].max())]},
            "metrics": {"validation_by_algorithm": results, "skipped_algorithms": skipped,
                        "baseline": {"name": "linear regression on outdoor air and sunlight", "test_mae_t_in": round(base_mae, 3)},
                        "test": {"mae_t_in": test["t_in"]["mae"], **{f"t_in_{k}": v for k, v in test["t_in"].items()},
                                 **{f"wbgt_{k}": v for k, v in test["wbgt"].items()}},
                        "unseen_sheds": {"mae_t_in": hold_m["t_in"]["mae"], "mae_wbgt": hold_m["wbgt"]["mae"]}},
            "gates": gates}
    return registry.save("indoor_surrogate", {"t_in": m_t, "wbgt": m_w, "features": SURROGATE_FEATURES}, card, user_email)


def _hourly(df):
    """Lags below are counted in rows, so rows must be hours: resample anything finer/irregular to hourly means
    (gaps stay missing; no interpolation)."""
    step = df["ts"].sort_values().diff().median()
    out = df.set_index("ts").sort_index().resample("1h").mean(numeric_only=True).reset_index()   # regular grid: missing hours stay NaN
    if pd.isna(step) or step == pd.Timedelta(hours=1):
        return out, "hourly (missing hours kept as gaps, so lags never jump across them)"
    return out, f"resampled from a median step of {step} to hourly means"


def _lagged(df, col, lags=(1, 2, 3, 6, 24)):
    x = pd.DataFrame({"ts": df["ts"]})
    for k in lags:
        x[f"l{k}"] = df[col].shift(k)
    h = df["ts"].dt.hour
    x["hour_sin"], x["hour_cos"] = np.sin(2 * np.pi * h / 24), np.cos(2 * np.pi * h / 24)
    return x


def train_outdoor(did="nasa_power", algos=("rf", "hgb", "xgboost", "lightgbm"), user_email="cli"):
    df, man = datasets.load(did)
    df, resolution = _hourly(df)
    x = _lagged(df, "t_out")
    x["y"] = df["t_out"]
    x = x.dropna()
    tr, va, te = _chrono(x)
    feats = [c for c in x.columns if c not in ("ts", "y")]
    base_mae = _mae(te["y"], te["l1"])                  # persistence: next hour = this hour
    cands, skipped = algorithms(algos)
    best, res = None, {}
    for n, make in cands.items():
        m = make().fit(tr[feats], tr["y"])
        res[n] = {"val_mae": round(_mae(va["y"], m.predict(va[feats])), 3)}
        best = n if best is None or res[n]["val_mae"] < res[best]["val_mae"] else best
    m = cands[best]().fit(tr[feats], tr["y"])
    t = _metrics(te["y"], m.predict(te[feats]))
    gates = _gates("outdoor_nowcast", t["mae"], base_mae, None, man["data_class"], tr["ts"].max() < te["ts"].min())
    card = {"algorithm": best, "targets": ["t_out_next_hour"], "features": feats, "kind": "Data-driven outdoor nowcast",
            "intended_use": "Next-hour outdoor air temperature at the dataset's location.", "not_for": ["Indoor conditions"], "validated_for": [],
            "data": {"time_resolution": resolution, "data_class": man["data_class"], "dataset": did, "manifest": {k: man[k] for k in ("rows", "time_range", "raw_files")},
                     "train_period": [str(tr["ts"].min()), str(tr["ts"].max())], "test_period": [str(te["ts"].min()), str(te["ts"].max())]},
            "metrics": {"validation_by_algorithm": res, "skipped_algorithms": skipped,
                        "baseline": {"name": "persistence (same as last hour)", "test_mae": round(base_mae, 3)}, "test": {"mae_t_in": t["mae"], **t}},
            "gates": gates}
    return registry.save("outdoor_nowcast", {"model": m, "features": feats}, card, user_email)


def train_indoor_empirical(did, algos=("rf", "hgb", "xgboost", "lightgbm"), user_email="cli", config="weather"):
    if did == "ornl":                     # dedicated experiment: multizone, 1-minute data resampled to 15 min
        from . import ornl
        table, man = datasets.load("ornl")
        return ornl.train_empirical(table, man, config, algos, user_email)
    df, man = datasets.load(did)
    if "zone_id" in df or "scenario_id" in df:
        raise ValueError(f"{did} has several zones/scenarios; it needs a dedicated adapter like ORNL's (row lags would mix zones)")
    if "t_in" not in df or "t_out" not in df:
        raise ValueError("Dataset needs t_in and t_out")
    df, resolution = _hourly(df)
    x = _lagged(df, "t_out")
    x["t_out"] = df["t_out"]
    x["y"] = df["t_in"]
    x = x.dropna()
    tr, va, te = _chrono(x)
    feats = [c for c in x.columns if c not in ("ts", "y")]
    base = LinearRegression().fit(tr[["t_out"]], tr["y"])
    base_mae = _mae(te["y"], base.predict(te[["t_out"]]))
    cands, skipped = algorithms(algos)
    best, res = None, {}
    for n, make in cands.items():
        m = make().fit(tr[feats], tr["y"])
        res[n] = {"val_mae": round(_mae(va["y"], m.predict(va[feats])), 3)}
        best = n if best is None or res[n]["val_mae"] < res[best]["val_mae"] else best
    m = cands[best]().fit(tr[feats], tr["y"])
    t = _metrics(te["y"], m.predict(te[feats]))
    gates = _gates("indoor_empirical", t["mae"], base_mae, None, man["data_class"], tr["ts"].max() < te["ts"].min())
    card = {"algorithm": best, "targets": ["t_in"], "features": feats, "kind": f"Data-driven indoor model trained on {man['title']}",
            "intended_use": f"Indoor air temperature for buildings like those in {man['title']}.",
            "not_for": ["Kerala factory sheds (not in the training data)", "Certified occupational heat assessment"], "validated_for": [],
            "domain_warning": "Trained on the buildings in this dataset (typically offices or homes in the US or Europe). Not validated for Kerala factories.",
            "data": {"time_resolution": resolution, "data_class": man["data_class"], "dataset": did, "manifest": {k: man[k] for k in ("rows", "time_range", "raw_files")},
                     "train_period": [str(tr["ts"].min()), str(tr["ts"].max())], "test_period": [str(te["ts"].min()), str(te["ts"].max())]},
            "metrics": {"validation_by_algorithm": res, "skipped_algorithms": skipped,
                        "baseline": {"name": "linear regression on outdoor air", "test_mae": round(base_mae, 3)}, "test": {"mae_t_in": t["mae"], **t}},
            "gates": gates}
    return registry.save(f"indoor_empirical_{did}", {"model": m, "features": feats}, card, user_email)
