"""HeatShed simplified building thermal model (v0.1).

Two connected heat "nodes" per building, solved every 30 s and reported hourly:

  Roof node (per m2 of roof, roof area = floor area):
    c_roof * dTr/dt = a*G - h_c*(Tr - To) - h_r*(Tr - Tsky) - u_in*(Tr - Ti)
  Indoor node (per m2 of floor):
    c_in * dTi/dt = u_in*(Tr - Ti) + q_int - (H_vent + H_wall)*(Ti - To)

  a      roof solar absorptance            G     sunlight on the roof, W/m2
  h_c    outside convection, 10 W/m2K      h_r   sky radiation = 5.5 * emissivity, W/m2K
  Tsky   effective sky temperature = To - 8 C
  u_in   roof-to-indoor transfer, W/m2K    c_*   heat capacity, J/m2K
  q_int  machines + people (130 W each) + lighting (5 W/m2) during shifts, W/m2
  H_vent ventilation = 1.2 kg/m3 * 1005 J/kgK * height * ACH / 3600, W/m2K (per m2 floor)
  H_wall walls = 2.0 W/m2K * wall area / floor area

Derived comfort and heat-stress ESTIMATES (not measurements):
  Mean radiant temp  MRT = Ti + 0.4*rad_share*(Tr - Ti)        (roof seen by occupants)
  Globe temp         Tg  = Ti + 0.55*(MRT - Ti)                 (150 mm globe, low air speed)
  Indoor humidity    same water vapour as outdoor air -> RH_in from Ti
  Wet bulb           Stull (2011) formula; natural wet bulb Tnwb = Tw + 0.1*(Tg - Ti)
  Indoor WBGT        0.7*Tnwb + 0.3*Tg                          (ISO 7243 form, no direct sun)

What-if parameters used by HeatFix (defaults leave the baseline unchanged):
  solar_factor  share of sunlight reaching the roof (a solar canopy shades part of it)        default 1
  evap_ach      extra air changes per hour supplied through an evaporative cooler           default 0
  evap_eff      cooler saturation efficiency: supply = To - eff*(To - Twb_out)              default 0
                The cooler also ADDS water vapour: supply vapour pressure moves the same
                share of the way towards saturation at the outdoor wet-bulb temperature.

All parameters are documented in docs/assumptions/thermal_model.md. The model is for
comparing buildings and options, not a certified building simulation.
"""
import numpy as np

from app.data.demo_estate import ROOF_TYPES, SHIFT

MODEL_VERSION = "heatshed-thermal-0.1"
H_C = 10.0
SKY_DROP = 8.0
U_WALL = 2.0
C_IN = 80_000.0
PERSON_W = 130.0
LIGHT_W_M2 = 5.0
DT = 30.0


def sat_vp(t):
    return 6.112 * np.exp(17.62 * t / (243.12 + t))


def stull_wet_bulb(t, rh):
    rh = np.clip(rh, 5, 99)
    return (t * np.arctan(0.151977 * np.sqrt(rh + 8.313659)) + np.arctan(t + rh)
            - np.arctan(rh - 1.676331) + 0.00391838 * rh ** 1.5 * np.arctan(0.023101 * rh) - 4.686035)


def building_params(buildings, overrides=None):
    """Vectorised parameter arrays for a list of building dicts. overrides: list of dicts
    (same length) to change any parameter for what-if runs (used by HeatFix later)."""
    keys = ["absorptance", "emissivity", "u_in", "c_roof", "rad_share", "ach", "machine_w_m2",
            "height_m", "floor_area_m2", "workers", "wall_ratio", "solar_factor", "evap_ach", "evap_eff"]
    rows = []
    for i, b in enumerate(buildings):
        rt = ROOF_TYPES[b["roof_type"]]
        perim = 2 * (b["width_m"] + b["depth_m"])
        row = {**{k: rt[k] for k in ("absorptance", "emissivity", "u_in", "c_roof", "rad_share")},
               "ach": b["ach"], "machine_w_m2": b["machine_w_m2"], "height_m": b["height_m"],
               "floor_area_m2": b["floor_area_m2"], "workers": b["workers"],
               "wall_ratio": perim * b["height_m"] / b["floor_area_m2"],
               "solar_factor": 1.0, "evap_ach": 0.0, "evap_eff": 0.0}
        for mid in b.get("retrofits") or []:   # measures recorded as installed (HeatAction)
            from app.data.interventions import BY_ID
            row.update(BY_ID[mid]["effect"](b, row))
        if overrides and overrides[i]:
            row.update(overrides[i])
        rows.append(row)
    return {k: np.array([r[k] for r in rows], dtype=float) for k in keys}


def simulate(buildings, weather, overrides=None):
    """Run the model. Returns dict of arrays shaped (n_hours, n_buildings)."""
    p = building_params(buildings, overrides)
    n_h = len(weather["t_out"])
    nb = len(buildings)
    h_r = 5.5 * p["emissivity"]
    h_vent = 1.2 * 1005 * p["height_m"] * p["ach"] / 3600
    h_evap = 1.2 * 1005 * p["height_m"] * p["evap_ach"] / 3600
    tw_out = stull_wet_bulb(np.asarray(weather["t_out"]), np.asarray(weather["rh_out"]))
    use_evap = bool(np.any(p["evap_ach"] > 0))
    h_wall = U_WALL * p["wall_ratio"]
    people = p["workers"] * PERSON_W / p["floor_area_m2"]
    tr = np.full(nb, weather["t_out"][0])
    ti = np.full(nb, weather["t_out"][0])
    out = {k: np.zeros((n_h, nb)) for k in ("t_in", "t_roof")}
    steps = int(3600 / DT)
    for h in range(n_h):
        to0 = weather["t_out"][h]
        to1 = weather["t_out"][min(h + 1, n_h - 1)]
        g = weather["ghi"][h] * p["solar_factor"]
        ts = weather["ts"][h]
        on_shift = ts.weekday() in SHIFT["workdays"] and SHIFT["start_hour"] <= ts.hour < SHIFT["end_hour"]
        q_int = (p["machine_w_m2"] + people + LIGHT_W_M2) if on_shift else 0.1 * p["machine_w_m2"]
        for s in range(steps):
            to = to0 + (to1 - to0) * s / steps
            q_roof = (p["absorptance"] * g - H_C * (tr - to) - h_r * (tr - (to - SKY_DROP))
                      - p["u_in"] * (tr - ti))
            q_in = p["u_in"] * (tr - ti) + q_int - (h_vent + h_wall) * (ti - to)
            if use_evap:
                q_in = q_in - h_evap * (ti - (to - p["evap_eff"] * (to - tw_out[h])))
            tr = tr + DT * q_roof / p["c_roof"]
            ti = ti + DT * q_in / C_IN
        out["t_roof"][h] = tr
        out["t_in"][h] = ti
    t_out = weather["t_out"][:, None]
    vp = sat_vp(t_out) * weather["rh_out"][:, None] / 100
    if use_evap:   # evaporative air carries extra water vapour into the shed
        vp_supply = vp + p["evap_eff"] * (sat_vp(tw_out[:, None]) - vp)
        vp = (p["ach"] * vp + p["evap_ach"] * vp_supply) / (p["ach"] + p["evap_ach"])
    rh_in = np.clip(100 * vp / sat_vp(out["t_in"]), 5, 100)
    mrt = out["t_in"] + 0.4 * p["rad_share"] * (out["t_roof"] - out["t_in"])
    t_globe = out["t_in"] + 0.55 * (mrt - out["t_in"])
    t_nwb = stull_wet_bulb(out["t_in"], rh_in) + 0.1 * (t_globe - out["t_in"])
    out.update({"rh_in": rh_in, "t_globe_est": t_globe, "t_nwb_est": t_nwb,
                "wbgt_est": 0.7 * t_nwb + 0.3 * t_globe,
                "t_out": np.repeat(t_out, nb, axis=1)})
    return out
