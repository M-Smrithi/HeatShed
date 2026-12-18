"""Provider clients: build requests, validate and normalise responses. No database code here."""
from datetime import datetime, timedelta

import httpx

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
NASA_POWER_URL = "https://power.larc.nasa.gov/api/temporal/hourly/point"
HOURLY_VARS = ["temperature_2m", "relative_humidity_2m", "apparent_temperature", "wind_speed_10m",
               "wind_direction_10m", "precipitation", "precipitation_probability", "shortwave_radiation"]
CURRENT_VARS = ["temperature_2m", "relative_humidity_2m", "apparent_temperature", "wind_speed_10m",
                "wind_direction_10m", "precipitation", "shortwave_radiation"]
POWER_PARAMS = ["T2M", "RH2M", "WS2M", "ALLSKY_SFC_SW_DWN", "PRECTOTCORR"]
POWER_FILL = -999.0


class WeatherError(Exception):
    pass


def _num(v, lo, hi, name):
    if v is None:
        return None
    if not isinstance(v, (int, float)):
        raise WeatherError(f"{name}: expected a number, got {type(v).__name__}")
    if not (lo <= v <= hi):
        raise WeatherError(f"{name}={v} outside plausible range {lo}..{hi}")
    return float(v)


RANGES = {"temperature_2m": (-40, 60), "apparent_temperature": (-50, 75), "relative_humidity_2m": (0, 100),
          "wind_speed_10m": (0, 250), "wind_direction_10m": (0, 360), "precipitation": (0, 500),
          "precipitation_probability": (0, 100), "shortwave_radiation": (0, 1500),
          "temperature_2m_max": (-40, 60), "temperature_2m_min": (-40, 60)}


# ---------------- Open-Meteo ----------------
def open_meteo_params(lat, lon):
    return {"latitude": lat, "longitude": lon, "current": ",".join(CURRENT_VARS), "hourly": ",".join(HOURLY_VARS),
            "daily": "temperature_2m_max,temperature_2m_min", "timezone": "Asia/Kolkata", "forecast_days": 7}


def parse_open_meteo(j: dict) -> dict:
    """Validate an Open-Meteo forecast response and return a normalised dict."""
    if not isinstance(j, dict) or j.get("error"):
        raise WeatherError(f"Open-Meteo error: {j.get('reason') if isinstance(j, dict) else 'not JSON object'}")
    for k in ("current", "hourly", "daily", "latitude", "longitude"):
        if k not in j:
            raise WeatherError(f"Open-Meteo response missing '{k}'")
    cur = {"time": j["current"].get("time")}
    for v in CURRENT_VARS:
        cur[v] = _num(j["current"].get(v), *RANGES[v], v)
    if not cur["time"] or cur["temperature_2m"] is None:
        raise WeatherError("Open-Meteo current block has no time or temperature")
    hourly = j["hourly"]
    n = len(hourly.get("time", []))
    if n == 0:
        raise WeatherError("Open-Meteo hourly forecast is empty")
    hours = []
    for i in range(n):
        row = {"time": hourly["time"][i]}
        for v in HOURLY_VARS:
            series = hourly.get(v)
            if series is not None and len(series) != n:
                raise WeatherError(f"Open-Meteo hourly '{v}' length mismatch")
            row[v] = _num(series[i], *RANGES[v], v) if series is not None else None
        hours.append(row)
    days = []
    d = j["daily"]
    for i, day in enumerate(d.get("time", [])):
        days.append({"date": day, "t_max": _num(d["temperature_2m_max"][i], *RANGES["temperature_2m_max"], "t_max"),
                     "t_min": _num(d["temperature_2m_min"][i], *RANGES["temperature_2m_min"], "t_min")})
    return {"latitude": j["latitude"], "longitude": j["longitude"], "timezone": j.get("timezone"),
            "elevation": j.get("elevation"), "current": cur, "hourly": hours, "daily": days,
            "units": {**j.get("current_units", {}), **j.get("hourly_units", {})}}


def fetch_open_meteo(lat, lon, client: httpx.Client | None = None) -> dict:
    c = client or httpx.Client(timeout=15)
    try:
        r = c.get(OPEN_METEO_URL, params=open_meteo_params(lat, lon))
    except httpx.HTTPError as e:
        raise WeatherError(f"Cannot reach Open-Meteo: {e.__class__.__name__}") from e
    if r.status_code != 200:
        raise WeatherError(f"Open-Meteo returned HTTP {r.status_code}")
    try:
        j = r.json()
    except ValueError as e:
        raise WeatherError("Open-Meteo did not return JSON") from e
    return parse_open_meteo(j)


# ---------------- NASA POWER ----------------
def nasa_power_params(lat, lon, start: str, end: str):
    return {"parameters": ",".join(POWER_PARAMS), "community": "RE", "longitude": lon, "latitude": lat,
            "start": start, "end": end, "format": "JSON", "time-standard": "LST"}


def parse_nasa_power(j: dict) -> dict:
    try:
        p = j["properties"]["parameter"]
    except (KeyError, TypeError) as e:
        raise WeatherError("NASA POWER response missing properties.parameter") from e
    if "T2M" not in p:
        raise WeatherError("NASA POWER response has no T2M (air temperature)")
    keys = sorted(p["T2M"].keys())
    rows, missing = [], 0
    for k in keys:
        if len(k) != 10 or not k.isdigit():
            raise WeatherError(f"Unexpected NASA POWER time key '{k}'")
        row = {"time": f"{k[:4]}-{k[4:6]}-{k[6:8]}T{k[8:10]}:00"}
        for name, key, rng in (("t_air", "T2M", (-40, 60)), ("rh", "RH2M", (0, 100)), ("wind", "WS2M", (0, 100)),
                               ("ghi", "ALLSKY_SFC_SW_DWN", (0, 1500)), ("precip", "PRECTOTCORR", (0, 500))):
            v = p.get(key, {}).get(k)
            if v is None or v == POWER_FILL:
                row[name] = None
                missing += 1
            else:
                row[name] = _num(v, *rng, key)
        rows.append(row)
    coords = j.get("geometry", {}).get("coordinates", [None, None, None])
    return {"longitude": coords[0], "latitude": coords[1], "rows": rows, "missing_values": missing,
            "time_standard": "LST (local solar time)"}


def fetch_nasa_power(lat, lon, start: str, end: str, client: httpx.Client | None = None) -> dict:
    datetime.strptime(start, "%Y%m%d")
    datetime.strptime(end, "%Y%m%d")
    c = client or httpx.Client(timeout=60)
    try:
        r = c.get(NASA_POWER_URL, params=nasa_power_params(lat, lon, start, end))
    except httpx.HTTPError as e:
        raise WeatherError(f"Cannot reach NASA POWER: {e.__class__.__name__}") from e
    if r.status_code != 200:
        raise WeatherError(f"NASA POWER returned HTTP {r.status_code}")
    try:
        return parse_nasa_power(r.json())
    except ValueError as e:
        raise WeatherError("NASA POWER did not return JSON") from e


def default_history_window(today=None):
    today = today or datetime.utcnow().date()
    end = today - timedelta(days=7)   # POWER hourly data lags real time by several days
    return (end - timedelta(days=365 * 3)).strftime("%Y%m%d"), end.strftime("%Y%m%d")
