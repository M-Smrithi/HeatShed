"""ORNL adapter and empirical experiment. Uses a small SYNTHETIC fixture in the real ORNL file format
(two days per scenario). Because its file hashes differ from the reference release, it must be labelled
UNVERIFIED and its models can never pass the real-data gate."""
import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from app.ml import datasets, ml_dir, ornl, registry, train

SC = ornl.SCENARIOS
ZONES = ["Stair_101", "Room_102", "Room_103", "Room_104", "Room_105", "Room_106",
         "Stair_201", "Room_202", "Room_203", "Room_204", "Room_205", "Room_206"]
ROOMS = [z for z in ZONES if z.startswith("Room")]


def _write(folder, days=2, dup_in=("Base_Cooling",), gap_in=("FF_Heating",), nan_in=("SB_Cooling",)):
    rng = np.random.default_rng(1)
    for k, sc in enumerate(SC):
        ts = pd.date_range(f"2021-0{1 + k}-01", periods=days * 1440, freq="1min")
        hod = ts.hour + ts.minute / 60
        t_out = 20 + 6 * np.sin(2 * np.pi * (hod - 9) / 24) + k + rng.normal(0, 0.2, len(ts))
        w = pd.DataFrame({"TIMESTAMP": ts.strftime("%-m/%-d/%Y %-H:%M"), "T_out": t_out, "RH_out": 60.0, "BP": 98000.0,
                          "Dir_Solar": np.maximum(0, 600 * np.sin(np.pi * (hod - 6) / 12)) - 1, "Dif_Solar": 50.0,
                          "Glo_Solar": np.maximum(0, 700 * np.sin(np.pi * (hod - 6) / 12)) - 1.3, "WS": 1.0, "WD": 180.0})
        b = {"TIMESTAMP": w["TIMESTAMP"]}
        lagged = pd.Series(t_out).rolling(120, min_periods=1).mean().to_numpy()
        for i, z in enumerate(ZONES):
            b[f"T_{z}"] = 18 + 0.5 * lagged + 0.1 * i + rng.normal(0, 0.1, len(ts))
        for z in ZONES:
            b[f"RH_{z}"] = 50.0
        b.update({"T_Sup_RTU": 13.0, "RH_Sup_RTU": 80.0, "T_Ret_RTU": 23.0, "RH_Ret_RTU": 50.0, "AF_RTU": 1.2, "WH_RTU_Total": 30.0})
        for z in ROOMS:
            n = z.split("_")[1]
            b[f"T_VAV_{n}"], b[f"AF_VAV_{n}"], b[f"WH_RTU_VAV{n}"] = 16.0, 0.1, 2.0
        b = pd.DataFrame(b)
        if sc in nan_in:
            b.loc[100:104, "T_Room_102"] = np.nan
        if sc in gap_in:
            b, w = b.drop(index=[500, 501, 502]), w.drop(index=[500, 501, 502])
        if sc in dup_in:
            b = pd.concat([b.iloc[:10], b.iloc[[9]], b.iloc[10:]])
        for name, df in (("Building", b), ("Weather", w)):
            units = ["Unit"] + ["Deg C" if c.startswith("T") else "%" for c in df.columns[1:]]
            with open(folder / f"{name}_{sc}.csv", "w") as f:
                f.write(",".join(df.columns) + "\n" + ",".join(units) + "\n")
                df.to_csv(f, header=False, index=False)
    (folder / "Building_Information.csv").write_text("Data,Unit,Definition\nT_Room_102,Deg C,Room 102\n")
    (folder / "Weather_Information.csv").write_text("Data,Unit,Definition\nT_out,Deg C,Outdoor air temperature\n")


@pytest.fixture(scope="module")
def ornl_raw(client):
    folder = datasets.raw_dir("ornl")
    for p in folder.glob("*"):
        p.unlink()
    _write(folder)
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.glob("*")}
    man = datasets.ingest("ornl")
    return folder, hashes, man


def test_discovers_seven_pairs_and_excludes_metadata(ornl_raw):
    folder, _, man = ornl_raw
    _, d = ornl.discover(folder)
    assert sorted(d["pairs"]) == sorted(SC) and len(d["pairs"]) == 7
    assert sorted(d["metadata"]) == ["Building_Information.csv", "Weather_Information.csv"]
    assert man["metadata_files_excluded"] == d["metadata"] and not man["unmatched_files"]


def test_units_row_skipped_timestamps_parsed_and_join_correct(ornl_raw):
    folder, _, man = ornl_raw
    long = pd.read_csv(ml_dir() / "processed" / "ornl_long_1min.csv.gz", parse_dates=["timestamp"])
    assert long["indoor_temperature_c"].dtype.kind == "f"                       # 'Deg C' row did not become data
    assert long["timestamp"].min() == pd.Timestamp("2021-01-01 00:00")
    raw_w = pd.read_csv(folder / "Weather_Base_Heating.csv", skiprows=[1])
    row = raw_w.iloc[333]
    ts = pd.to_datetime(row["TIMESTAMP"], format=ornl.TS_FORMAT)
    got = long[(long.scenario_id == "Base_Heating") & (long.timestamp == ts)]
    assert len(got) == 12 and np.allclose(got["outdoor_temperature_c"], row["T_out"])   # weather joined to every zone


def test_zones_preserved_compound_key_and_issues_reported(ornl_raw):
    _, _, man = ornl_raw
    assert man["zones"] == sorted(ZONES)
    rep = {r["scenario"]: r for r in man["per_scenario"]}
    assert rep["Base_Cooling"]["building_duplicate_timestamps"] == 1          # true duplicate inside one wide file
    assert rep["FF_Heating"]["gaps_over_1_min"] == 1 and rep["FF_Heating"]["max_gap_min"] == 4.0
    assert rep["SB_Cooling"]["missing_values"]["T_Room_102"] == 5
    assert man["duplicates_removed_by_compound_key"] == 0
    # 12 zones share each timestamp: all kept
    assert man["rows_1min_long"] == 12 * sum(r["joined_rows"] for r in man["per_scenario"])


def test_raw_files_untouched_and_fixture_is_unverified(ornl_raw):
    folder, hashes, man = ornl_raw
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.glob("*")} == hashes
    assert man["verified_against_reference_hashes"] is False and man["data_class"].startswith("UNVERIFIED")


def test_resample_15_min_without_interpolation(ornl_raw):
    t, _ = datasets.load("ornl")
    g = t[(t.scenario_id == "FF_Heating") & (t.zone_id == "Room_102")].set_index("timestamp")
    assert (g.index.to_series().diff().dropna() == pd.Timedelta(minutes=15)).all()
    assert g["valid_minutes"].max() == 15 and g["valid_minutes"].min() >= ornl.MIN_MINUTES_PER_BIN


def test_features_use_only_past_and_present(ornl_raw):
    t, _ = datasets.load("ornl")
    sub = t[t.scenario_id == "Base_Cooling"].copy()
    f1 = ornl.features(sub)
    cut = sub["timestamp"].sort_values().iloc[len(sub) // 2]
    sub2 = sub.copy()
    sub2.loc[sub2.timestamp > cut, "outdoor_temperature_c"] += 15                  # change the future only
    f2 = ornl.features(sub2)
    cols = ornl.CONFIGS["weather_hvac"]["features"]
    a = f1[f1.timestamp <= cut].sort_values(["zone_id", "timestamp"])[cols].to_numpy(float)
    b = f2[f2.timestamp <= cut].sort_values(["zone_id", "timestamp"])[cols].to_numpy(float)
    assert np.allclose(a, b, equal_nan=True)
    assert ornl.TARGET not in cols and "indoor_relative_humidity" not in cols
    lag = f1[(f1.zone_id == "Room_102")].set_index("timestamp")
    ts = lag.index[40]
    assert lag.loc[ts, "t_out_lag_1h"] == pytest.approx(lag.loc[ts - pd.Timedelta(hours=1), "outdoor_temperature_c"])   # 1 h, not 1 row


def test_chronological_split_per_scenario(ornl_raw):
    t, _ = datasets.load("ornl")
    split, periods = ornl.chrono_split(ornl.features(t))
    assert sorted(periods) == sorted(SC)
    for p in periods.values():
        assert pd.Timestamp(p["train"][1]) + pd.Timedelta(hours=ornl.EMBARGO_H) <= pd.Timestamp(p["val"][0])
        assert pd.Timestamp(p["val"][1]) < pd.Timestamp(p["test"][0])
    tr = split["train"][~split["train"].zone_id.isin(ornl.HOLDOUT_ZONES)]
    checks = ornl.leakage_checks({"train": tr, "val": split["val"], "test": split["test"]}, periods, ornl.HOLDOUT_ZONES)
    assert all(c["passed"] for c in checks)


def test_training_card_registry_and_unverified_cannot_be_promoted(ornl_raw, client):
    m = train.train_indoor_empirical("ornl", algos=("hgb",), user_email="test", config="weather_hvac")
    c = m["card"]
    assert m["name"] == "indoor_empirical_ornl_hvac" and c["validated_for"] == []
    assert any("Not validated for Kerala" in s for s in c["statements"]) and any("KINFRA" in s for s in c["statements"])
    assert set(c["metrics"]["test_breakdown"]["by_scenario"]) == set(SC)
    assert set(c["metrics"]["zone_holdout"]["by_zone"]) == set(ornl.HOLDOUT_ZONES)
    assert set(c["metrics"]["leave_one_scenario_out"]) == set(SC)
    for k in ("mae", "rmse", "bias", "p95_abs_error", "n"):
        assert k in c["metrics"]["test"]
    real = next(g for g in c["gates"]["checks"] if g["name"].startswith("Real measured data"))
    assert real["passed"] is False and m["status"] == "rejected"
    with pytest.raises(ValueError):
        registry.promote(m["id"], "test")
    r = client.post(f"/api/ml/models/{m['id']}/promote")
    assert r.status_code == 409
    ev = client.get("/api/ml/ornl/evaluation", params={"scenario": "Base_Cooling", "zone": "Room_104", "name": "indoor_empirical_ornl_hvac"}).json()
    assert ev["series"] and "not KINFRA" in ev["label"] and ev["split"] == "zone_holdout"


def test_generic_dedupe_keeps_zones_and_hourly_lags(client):
    folder = datasets.raw_dir("bremen")
    for p in folder.glob("*"):
        p.unlink()
    ts = pd.date_range("2022-01-01", periods=96, freq="30min")
    df = pd.concat([pd.DataFrame({"timestamp": ts, "t_in": 21.0, "t_out": 5.0, "zone_id": z}) for z in ("A", "B")])
    df.to_csv(folder / "bremen.csv", index=False)
    man = datasets.ingest("bremen")
    assert man["rows"] == 192                                     # identical timestamps in two zones are both kept
    with pytest.raises(ValueError, match="dedicated adapter"):
        train.train_indoor_empirical("bremen", algos=("hgb",))
    out, how = train._hourly(pd.DataFrame({"ts": ts, "t_out": np.arange(96.0)}))
    assert len(out) == 48 and "resampled" in how


def test_admin_only_training_api(manager):
    assert manager.post("/api/ml/train", json={"kind": "indoor_empirical", "dataset": "ornl", "config": "weather"}).status_code == 403
    assert manager.post("/api/ml/datasets/ornl/ingest").status_code == 403
