"""Synthetic hourly hot-season weather for the demo estate.

Ranges are loosely modelled on a humid coastal South Indian hot season (daily highs around
32-34 C, lows around 24-26 C, dew point around 23-25 C). They are SYNTHETIC and approximate,
and will be replaced by real public weather data later. Deterministic (fixed random seed).
"""
from datetime import datetime, timedelta

import numpy as np

START = datetime(2026, 3, 1, 0, 0)   # a Sunday
DAYS = 30
SPINUP_DAYS = 3                     # simulated before START so building temperatures settle
HEATWAVE_DAYS = range(16, 21)       # 0-based day index: 17-21 March, +2.5 C on highs


def generate(seed: int = 42, heatwave: bool = True):
    """Return dict of numpy arrays (hourly) covering spin-up + DAYS, and the timestamps.
    heatwave=False gives the same weather without the 17-21 March bump (used by the "normal" scenario)."""
    rng = np.random.default_rng(seed)
    n_days = DAYS + SPINUP_DAYS
    hours = np.arange(n_days * 24)
    hod = hours % 24
    day = hours // 24 - SPINUP_DAYS  # negative during spin-up

    tmax = 33.0 + rng.normal(0, 0.6, n_days)
    tmin = 25.0 + rng.normal(0, 0.5, n_days)
    for d in (HEATWAVE_DAYS if heatwave else ()):
        tmax[d + SPINUP_DAYS] += 2.5
        tmin[d + SPINUP_DAYS] += 1.0
    cloud = np.clip(rng.normal(0.88, 0.08, n_days), 0.6, 1.0)  # share of clear-sky sunlight
    dew = 24.0 + rng.normal(0, 0.6, n_days)

    di = hours // 24
    # Diurnal shape: minimum ~06:00, maximum ~14:00 (smooth cosine).
    phase = np.cos(2 * np.pi * (hod - 14) / 24)
    t_out = tmin[di] + (tmax[di] - tmin[di]) * (phase + 1) / 2

    # Clear-sky global horizontal irradiance, sunrise ~06:15, sunset ~18:30, peak ~950 W/m2.
    sun = np.sin(np.pi * (hod + 0.5 - 6.25) / 12.25)
    ghi = 950 * np.clip(sun, 0, None) ** 1.2 * cloud[di]

    # Relative humidity from a roughly constant daily dew point (Magnus formula).
    def es(t):
        return 6.112 * np.exp(17.62 * t / (243.12 + t))
    rh_out = np.clip(100 * es(dew[di] + 0.3 * np.sin(2 * np.pi * hod / 24)) / es(t_out), 30, 98)

    ts = [START + timedelta(hours=int(h)) - timedelta(days=SPINUP_DAYS) for h in hours]
    return {"ts": ts, "day": day, "hod": hod, "t_out": t_out, "rh_out": rh_out, "ghi": ghi}
