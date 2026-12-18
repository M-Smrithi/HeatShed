"""Dataset adapters. Raw files are placed by the user in data/ml/raw/<dataset id>/ (most of these
datasets need a free account or a manual download, so HeatShed never downloads them silently).
Ingestion converts them into one standard CSV per dataset plus a manifest with file hashes.

Column names differ between releases of these datasets, so each adapter tries a list of known
aliases and can be overridden with data/ml/raw/<id>/columns.json, for example
    {"t_in": "Indoor_Temp_C", "ts": "DateTime"}
Ingestion reports exactly which columns it used, so a wrong mapping is visible, not silent.
"""
import glob
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import ml_dir

STANDARD = {
    "outdoor": ["ts", "t_out", "rh_out", "ghi"],
    "indoor_ts": ["ts", "t_in", "t_out"],
    "indoor_survey": ["t_in", "rh_in"],
}

DATASETS = {
    "nasa_power": {
        "title": "NASA POWER hourly point data", "kind": "outdoor", "files": "*.json",
        "url": "https://power.larc.nasa.gov/", "licence": "Public, NASA Earth Science data policy (cite NASA POWER).",
        "how": "Use HeatForecast → Refresh now (Admin), or save API responses as JSON in this folder.",
    },
    "era5_land": {
        "title": "ERA5-Land hourly (Copernicus Climate Data Store)", "kind": "outdoor", "files": "*.csv",
        "url": "https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land", "licence": "Copernicus licence (free, attribution required).",
        "how": "Export a point time series as CSV (time, t2m and d2m in kelvin, ssrd in J/m² accumulated from 00 UTC).",
        "aliases": {"ts": ["time", "valid_time", "date", "datetime"], "t2m": ["t2m", "2m_temperature", "temperature_2m"],
                    "d2m": ["d2m", "2m_dewpoint_temperature", "dewpoint_temperature_2m"],
                    "ssrd": ["ssrd", "surface_solar_radiation_downwards", "surface_solar_radiation_downwards_hourly"]},
    },
    "landsat_c2": {
        "title": "Landsat Collection 2 Level-2 surface temperature (scene statistics)", "kind": "satellite", "files": "",
        "url": "https://www.usgs.gov/landsat-missions/landsat-collection-2", "licence": "Public domain (USGS).",
        "how": "Ingested through HeatScan (data/raw/landsat). Used for context; never a training target for indoor models.",
    },
    "ornl": {
        "title": "ORNL multizone office building under HVAC scenarios (Yoon et al. 2022)", "kind": "indoor_ts", "files": "*",
        "url": "https://doi.org/10.6084/m9.figshare.20520438.v3", "licence": "CC BY 4.0 (figshare); cite Yoon et al., Scientific Data 9, 775 (2022).",
        "how": "Put 20520438.zip, or its extracted Building_*.csv / Weather_*.csv files, in this folder. A dedicated adapter pairs the "
               "seven scenarios; measured office data from Tennessee, USA (not industrial, not Kerala).",
    },
    "bremen": {
        "title": "Bremen indoor climate measurements", "kind": "indoor_ts", "files": "*.csv",
        "url": "https://www.uni-bremen.de/", "licence": "Check the licence of the dataset you download.",
        "how": "Place CSV files with timestamp, indoor temperature and outdoor temperature columns (map names in columns.json).",
        "aliases": {"ts": ["timestamp", "Timestamp", "time", "Zeit", "Datum", "datetime"],
                    "t_in": ["t_in", "indoor_temp", "Raumtemperatur", "T_room", "T_in"],
                    "t_out": ["t_out", "outdoor_temp", "Aussentemperatur", "Außentemperatur", "T_out", "T_amb"],
                    "rh_in": ["rh_in", "rel_humidity", "Luftfeuchte", "RH"],
                    "zone_id": ["zone_id", "zone", "Zone", "room", "Raum"], "site_id": ["site_id", "site", "building", "Gebäude"]},
    },
    "ashrae_tcdb2": {
        "title": "ASHRAE Global Thermal Comfort Database II", "kind": "indoor_survey", "files": "*.csv",
        "url": "https://datadryad.org/stash/dataset/doi:10.6078/D1F671", "licence": "CC0 (check the release you download).",
        "how": "Place the database CSV here. Survey records, not time series: used to check indoor-outdoor relations, not to forecast.",
        "aliases": {"t_in": ["Air temperature (C)", "Ta (C)", "Ta_C", "ta"], "rh_in": ["Relative humidity (%)", "RH (%)", "rh"],
                    "t_globe": ["Globe temperature (C)", "Tg (C)", "tg"], "t_out": ["Outdoor monthly air temperature (C)", "T_out (C)", "t_out"],
                    "building_type": ["Building type", "building_type"], "country": ["Country", "country"], "climate": ["Koppen climate classification", "climate"]},
    },
}


def raw_dir(did):
    d = ml_dir() / "raw" / did
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _manifest_path(did):
    return ml_dir() / "processed" / f"{did}.manifest.json"


def status():
    out = []
    for did, d in DATASETS.items():
        files = sorted(glob.glob(str(raw_dir(did) / d["files"]))) if d["files"] else []
        mp = _manifest_path(did)
        man = json.loads(mp.read_text()) if mp.exists() else None
        out.append({"id": did, **{k: d[k] for k in ("title", "kind", "url", "licence", "how")}, "raw_files": [Path(f).name for f in files],
                    "raw_folder": str(raw_dir(did)), "processed": man})
    return out


def _pick(df, aliases, override):
    used, missing = {}, []
    for std, names in aliases.items():
        names = [override[std]] if std in override else names
        hit = next((n for n in names if n in df.columns), None)
        if hit:
            used[std] = hit
        else:
            missing.append(std)
    return used, missing


def _load_nasa(files):
    from app.services.weather.providers import parse_nasa_power
    rows, sample = [], False
    for f in files:
        j = json.loads(Path(f).read_text())
        sample = sample or "_sample_note" in j
        rows += parse_nasa_power(j)["rows"]
    df = pd.DataFrame(rows).rename(columns={"time": "ts", "t_air": "t_out", "rh": "rh_out"})
    df["ts"] = pd.to_datetime(df["ts"])
    return df[["ts", "t_out", "rh_out", "ghi"]], ({"ts": "key YYYYMMDDHH", "t_out": "T2M", "rh_out": "RH2M", "ghi": "ALLSKY_SFC_SW_DWN"}), sample


def _rh_from_dew(t, td):
    es = lambda x: 6.112 * np.exp(17.62 * x / (243.12 + x))
    return np.clip(100 * es(td) / es(t), 0, 100)


def _load_era5(files, override):
    frames, used = [], {}
    for f in files:
        df = pd.read_csv(f)
        used, missing = _pick(df, DATASETS["era5_land"]["aliases"], override)
        if missing:
            raise ValueError(f"{Path(f).name}: missing columns {missing}. Found {list(df.columns)[:12]}. Add a columns.json mapping.")
        x = pd.DataFrame({"ts": pd.to_datetime(df[used["ts"]]), "t_out": df[used["t2m"]] - 273.15,
                          "rh_out": _rh_from_dew(df[used["t2m"]] - 273.15, df[used["d2m"]] - 273.15), "ssrd": df[used["ssrd"]]})
        x = x.sort_values("ts")
        if override.get("ssrd_accumulated", True):   # de-accumulate per day (ERA5-Land accumulates from 00 UTC)
            day = x["ts"].dt.date
            x["ghi"] = x.groupby(day)["ssrd"].diff().fillna(x["ssrd"]).clip(lower=0) / 3600
        else:
            x["ghi"] = x["ssrd"] / 3600
        frames.append(x[["ts", "t_out", "rh_out", "ghi"]])
    return pd.concat(frames), used, False


def _load_generic(did, files, override):
    d = DATASETS[did]
    frames, used = [], {}
    need = STANDARD[d["kind"]]
    for f in files:
        df = pd.read_csv(f, sep=None, engine="python")
        used, missing = _pick(df, d["aliases"], override)
        miss = [m for m in missing if m in need]
        if miss:
            raise ValueError(f"{Path(f).name}: missing {miss}. Found columns {list(df.columns)[:15]}. Add data/ml/raw/{did}/columns.json.")
        x = pd.DataFrame({std: df[col] for std, col in used.items()})
        if "ts" in x:
            x["ts"] = pd.to_datetime(x["ts"], errors="coerce")
        frames.append(x)
    return pd.concat(frames), used, False


def ingest(did):
    if did not in DATASETS:
        raise ValueError(f"Unknown dataset '{did}'")
    d = DATASETS[did]
    if did == "ornl":
        from . import ornl
        man, _ = ornl.ingest(raw_dir(did), ml_dir() / "processed")
        _manifest_path(did).write_text(json.dumps(man, indent=2, default=str))
        return man
    if d["kind"] == "satellite":
        from app.services import satellite
        obs = satellite.list_observations()
        df = pd.DataFrame([{"date": o["acquisition_date"], "valid_pixels": o["valid_pixels"], "total_pixels": o["total_pixels"],
                            "mean_c": (o["stats"] or {}).get("mean_c"), "campus_valid": o["campus"].get("valid_pixels_touching")} for o in obs])
        files, used, sample = [], {"source": "satellite_observations table"}, False
    else:
        files = sorted(glob.glob(str(raw_dir(did) / d["files"])))
        if not files:
            raise ValueError(f"No raw files for {did}. {d['how']} Folder: {raw_dir(did)}")
        cp = raw_dir(did) / "columns.json"
        override = json.loads(cp.read_text()) if cp.exists() else {}
        if did == "nasa_power":
            df, used, sample = _load_nasa(files)
        elif did == "era5_land":
            df, used, sample = _load_era5(files, override)
        else:
            df, used, sample = _load_generic(did, files, override)
        sample = sample or any("sample" in Path(f).name.lower() for f in files)
    issues = []
    if "ts" in df:
        bad = int(df["ts"].isna().sum())
        if bad:
            issues.append(f"{bad} rows with unreadable timestamps dropped")
            df = df.dropna(subset=["ts"])
        key = ["ts"] + [k for k in ("site_id", "scenario_id", "zone_id") if k in df]   # never merge different zones/sites
        before = len(df)
        df = df.sort_values("ts").drop_duplicates(key if d["kind"] != "indoor_survey" else None)
        if before - len(df):
            issues.append(f"{before - len(df)} duplicate rows removed (key: {' + '.join(key)})")
    for col, (lo, hi) in {"t_out": (-40, 60), "t_in": (-10, 60), "rh_out": (0, 100), "rh_in": (0, 100), "ghi": (0, 1500)}.items():
        if col in df:
            bad = (df[col] < lo) | (df[col] > hi)
            if bad.any():
                issues.append(f"{int(bad.sum())} {col} values outside {lo}..{hi} set to missing")
                df.loc[bad, col] = np.nan
    out = ml_dir() / "processed" / f"{did}.csv"
    df.to_csv(out, index=False)
    man = {"dataset": did, "title": d["title"], "kind": d["kind"], "rows": int(len(df)), "columns_used": used,
           "time_range": [str(df["ts"].min()), str(df["ts"].max())] if "ts" in df and len(df) else None,
           "raw_files": [{"name": Path(f).name, "sha256": _sha(f)} for f in files], "issues": issues,
           "data_class": "SAMPLE (not real data; cannot be used for promoted models)" if sample else "REAL (as provided by the source)",
           "is_sample": bool(sample), "ingested_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "licence": d["licence"]}
    _manifest_path(did).write_text(json.dumps(man, indent=2))
    return man


def load(did):
    if did == "ornl":
        from . import ornl
        p = ml_dir() / "processed" / f"ornl_{ornl.RESOLUTION_MIN}min.csv"
        if not p.exists() or not _manifest_path(did).exists():
            raise ValueError("ornl has not been ingested")
        df = pd.read_csv(p, parse_dates=["timestamp"])
        return df, json.loads(_manifest_path(did).read_text())
    p = ml_dir() / "processed" / f"{did}.csv"
    if not p.exists():
        raise ValueError(f"{did} has not been ingested")
    df = pd.read_csv(p)
    if "ts" in df:
        df["ts"] = pd.to_datetime(df["ts"])
    return df, json.loads(_manifest_path(did).read_text())
