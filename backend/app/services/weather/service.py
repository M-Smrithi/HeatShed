"""Weather storage, freshness, heatwave classification. Separate from the thermal model."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean

import httpx

from app.config import BACKEND_DIR
from app.db import connect

from .providers import WeatherError, default_history_window, fetch_nasa_power, fetch_open_meteo, parse_nasa_power, parse_open_meteo

KINFRA = {"name": "KINFRA Thumba (Menamkulam), Thiruvananthapuram", "latitude": 8.5538674, "longitude": 76.8585355}
SAMPLE_DIR = BACKEND_DIR.parent / "data" / "sample" / "weather"
STALE_CURRENT = timedelta(minutes=90)
STALE_FORECAST = timedelta(hours=6)


def weather_mode() -> str:
    m = os.getenv("HEATSHED_WEATHER_MODE", "live").strip().lower()
    return m if m in ("live", "sample", "off") else "live"


def _now():
    return datetime.now(timezone.utc)


def _store(provider, kind, is_live, payload=None, status="ok", error=None, valid_from=None, valid_to=None):
    with connect() as con:
        con.execute("INSERT INTO weather_observations (provider, kind, is_live, fetched_at, valid_from, valid_to, latitude, longitude, payload, status, error) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (provider, kind, int(is_live), _now().isoformat(timespec="seconds"), valid_from, valid_to,
                     KINFRA["latitude"], KINFRA["longitude"], json.dumps(payload or {}), status, error))


def refresh_live(client: httpx.Client | None = None, retries: int = 3) -> dict:
    """Fetch Open-Meteo once (with retries). Stores success or the failure; never invents data."""
    import time
    last = None
    for attempt in range(retries):
        try:
            data = fetch_open_meteo(KINFRA["latitude"], KINFRA["longitude"], client)
            _store("open-meteo", "forecast", True, data, valid_from=data["hourly"][0]["time"], valid_to=data["hourly"][-1]["time"])
            return {"ok": True, "attempts": attempt + 1}
        except WeatherError as e:
            last = str(e)
            if attempt < retries - 1 and client is None:
                time.sleep(2 ** attempt)
    _store("open-meteo", "forecast", True, status="error", error=last)
    return {"ok": False, "error": last, "attempts": retries}


def refresh_history(start=None, end=None, client: httpx.Client | None = None) -> dict:
    s, e = default_history_window()
    start, end = start or s, end or e
    with connect() as con:
        dup = con.execute("SELECT 1 FROM weather_observations WHERE provider='nasa-power' AND status='ok' AND valid_from=? AND valid_to=?",
                          (start, end)).fetchone()
    if dup:
        return {"ok": True, "skipped": "already downloaded"}
    try:
        data = fetch_nasa_power(KINFRA["latitude"], KINFRA["longitude"], start, end, client)
    except WeatherError as e:
        _store("nasa-power", "history", True, status="error", error=str(e), valid_from=start, valid_to=end)
        return {"ok": False, "error": str(e)}
    _store("nasa-power", "history", True, data, valid_from=start, valid_to=end)
    return {"ok": True, "rows": len(data["rows"]), "missing_values": data["missing_values"]}


def _latest(provider, ok_only=True):
    with connect() as con:
        q = "SELECT * FROM weather_observations WHERE provider=? AND is_live=1" + (" AND status='ok'" if ok_only else "") + " ORDER BY id DESC LIMIT 1"
        r = con.execute(q, (provider,)).fetchone()
        return dict(r) if r else None


def freshness(fetched_at: str | None, limit: timedelta) -> dict:
    if not fetched_at:
        return {"state": "never", "age_minutes": None}
    age = _now() - datetime.fromisoformat(fetched_at)
    return {"state": "fresh" if age <= limit else "stale", "age_minutes": round(age.total_seconds() / 60)}


def _sample(name):
    return json.loads((SAMPLE_DIR / name).read_text())


def history_summary(source="live"):
    """Daily maxima from NASA POWER history and a same-window climatological normal."""
    if source == "sample":
        data, label = parse_nasa_power(_sample("nasa_power_hourly_sample.json")), "SAMPLE"
    else:
        r = _latest("nasa-power")
        if not r:
            return None
        data, label = json.loads(r["payload"]), "REANALYSIS (NASA POWER)"
    days = {}
    for row in data["rows"]:
        if row["t_air"] is not None:
            days.setdefault(row["time"][:10], []).append(row["t_air"])
    daily_max = {d: max(v) for d, v in days.items() if len(v) >= 20}
    return {"label": label, "days": len(daily_max), "daily_max": daily_max, "missing_values": data["missing_values"]}


def _normal_max(hist, date_str):
    """Mean daily max for +/-15 days around the same calendar date in other years."""
    if not hist:
        return None
    target = datetime.strptime(date_str, "%Y-%m-%d")
    vals = []
    for d, v in hist["daily_max"].items():
        dd = datetime.strptime(d, "%Y-%m-%d")
        if dd.year == target.year and dd >= target - timedelta(days=15):
            continue
        doy = abs((dd.replace(year=2000) - target.replace(year=2000)).days)
        if min(doy, 366 - doy) <= 15:
            vals.append(v)
    return (round(mean(vals), 1), len(vals)) if len(vals) >= 20 else None


def classify_day(t_max, normal):
    """IMD-style coastal heatwave rule: actual max >= 37 °C AND departure >= 4.5 °C from normal."""
    if t_max is None:
        return {"class": "unknown", "reason": "No forecast maximum"}
    if normal is None:
        return {"class": "hot" if t_max >= 35 else "normal", "reason": "No climatological normal available, so heatwave "
                "criteria cannot be checked; 'hot' means forecast max >= 35 °C (HeatShed screening rule)."}
    dep = round(t_max - normal[0], 1)
    if t_max >= 37 and dep >= 4.5:
        return {"class": "heatwave", "departure_c": dep, "normal_c": normal[0],
                "reason": "Meets the IMD coastal heatwave rule (max >= 37 °C and >= 4.5 °C above normal). Not an official IMD warning."}
    return {"class": "hot" if t_max >= 35 else "normal", "departure_c": dep, "normal_c": normal[0],
            "reason": f"{dep:+.1f} °C from the normal of {normal[0]} °C (NASA POWER, {normal[1]} days)."}


def get_kinfra_weather(source="live"):
    """Current + forecast for KINFRA, with source, timestamps and freshness. Never mixes sources."""
    base = {"location": KINFRA, "mode": weather_mode(), "requested_source": source}
    if source == "sample":
        data = parse_open_meteo(_sample("open_meteo_forecast_sample.json"))
        fetched = None
        label, is_live = "SAMPLE DATA (not live)", False
        fresh_cur = fresh_fc = {"state": "sample", "age_minutes": None}
        hist = history_summary("sample")
    else:
        ok = _latest("open-meteo")
        last_any = _latest("open-meteo", ok_only=False)
        if not ok:
            return {**base, "available": False, "data_class": None,
                    "error": (last_any or {}).get("error") or "No live weather has been fetched yet.",
                    "last_attempt": (last_any or {}).get("fetched_at"),
                    "hint": "Press Refresh (Admin), check the internet connection, or view the clearly labelled sample data."}
        data, fetched = json.loads(ok["payload"]), ok["fetched_at"]
        label, is_live = "WEATHER MODEL DATA (Open-Meteo)", True
        fresh_cur, fresh_fc = freshness(fetched, STALE_CURRENT), freshness(fetched, STALE_FORECAST)
        hist = history_summary("live")
        if last_any and last_any["status"] == "error" and last_any["id"] > ok["id"]:
            base["last_error"] = {"at": last_any["fetched_at"], "error": last_any["error"]}
    days = []
    for d in data["daily"]:
        days.append({**d, **classify_day(d["t_max"], _normal_max(hist, d["date"]))})
    return {**base, "available": True, "is_live": is_live, "data_class": label,
            "provider": "Open-Meteo" if source != "sample" else "Sample file in Open-Meteo format",
            "provider_note": "Open-Meteo 'current' values come from weather models, not a station measurement at KINFRA.",
            "fetched_at": fetched, "freshness": {"current": fresh_cur, "forecast": fresh_fc},
            "current": data["current"], "hourly": data["hourly"], "daily": days,
            "history": {"label": hist["label"], "days": hist["days"]} if hist else None}


def status():
    with connect() as con:
        rows = [dict(r) for r in con.execute(
            "SELECT provider, kind, status, error, fetched_at FROM weather_observations ORDER BY id DESC LIMIT 20")]
    om_ok, nasa_ok = _latest("open-meteo"), _latest("nasa-power")
    return {"mode": weather_mode(), "location": KINFRA,
            "open_meteo": {"last_success": om_ok["fetched_at"] if om_ok else None,
                           "freshness": freshness(om_ok["fetched_at"] if om_ok else None, STALE_CURRENT)},
            "nasa_power": {"last_success": nasa_ok["fetched_at"] if nasa_ok else None,
                           "window": [nasa_ok["valid_from"], nasa_ok["valid_to"]] if nasa_ok else None},
            "imd": {"connected": False, "reason": "IMD API needs registration and an approved client; not configured."},
            "recent_attempts": rows}
