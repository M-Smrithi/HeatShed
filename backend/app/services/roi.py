"""HeatROI: costs and benefits of a HeatFix package.

Benefits counted (and only these, so nothing is counted twice):
  1. Productivity: output lost to indoor heat during shifts, before vs after.
       loss share = slope (% per °C) × mean over shift hours of max(0, indoor air − reference)
     Slope central 2 %/°C from Somanathan, Somanathan, Sudarshan & Tewari (2021, Journal of
     Political Economy 129(6)): annual plant output in Indian manufacturing falls about 2 % per °C.
     Low 1 % and high 3 % are a HeatShed sensitivity range, NOT from the paper. Applying a
     plant-level annual estimate to indoor shift temperatures is an assumption, stated in the UI.
  2. Electricity: solar canopy generation (valued at the tariff) minus electricity used by fans,
     coolers and hoods. The sheds are not air-conditioned, so no "avoided air-conditioning" is counted.
Costs: capital cost (central unit costs), yearly O&M (% of capital), replacements when a measure's
life is shorter than the analysis horizon. No salvage value.
"""
from app.data.demo_estate import SHIFT
from app.data.interventions import BY_ID

DEFAULTS = {
    "discount_rate_pct": (10.0, "Discount rate for NPV, % per year"),
    "horizon_years": (10.0, "Years analysed"),
    "value_per_worker_shift": (1500.0, "Value of one worker-shift of output, ₹ (HeatShed assumption: replace with the plant's own figure; see the break-even value)"),
    "slope_low_pct": (1.0, "Productivity loss per °C above the reference, low case (HeatShed sensitivity)"),
    "slope_central_pct": (2.0, "Central case: about 2 % per °C (Somanathan et al. 2021)"),
    "slope_high_pct": (3.0, "High case (HeatShed sensitivity)"),
    "t_ref_c": (27.0, "Indoor air temperature above which losses are assumed to start, °C (HeatShed assumption)"),
    "hot_months": (4.0, "Months per year like the reference hot-season month; no benefit is counted in other months"),
    "working_days": (312.0, "Working days per year (6-day week)"),
    "tariff_inr_kwh": (8.0, "Electricity tariff, ₹/kWh (assumption; check the plant's bill)"),
    "pv_kwh_per_kwp_day": (4.0, "Solar generation, kWh per kWp per day (assumption for Thiruvananthapuram)"),
}
LIMITS = {"discount_rate_pct": (0, 30), "horizon_years": (1, 30), "value_per_worker_shift": (0, 100000),
          "slope_low_pct": (0, 10), "slope_central_pct": (0, 10), "slope_high_pct": (0, 10), "t_ref_c": (20, 35),
          "hot_months": (0, 12), "working_days": (0, 366), "tariff_inr_kwh": (0, 50), "pv_kwh_per_kwp_day": (0, 7)}
SOURCE = {"title": "Somanathan, Somanathan, Sudarshan and Tewari (2021), The Impact of Temperature on Productivity and Labor Supply: "
                   "Evidence from Indian Manufacturing, Journal of Political Economy 129(6)",
          "url": "https://www.journals.uchicago.edu/doi/10.1086/713733",
          "finding": "Annual plant output falls by about 2% per degree Celsius; climate control significantly mitigates the losses."}


def get_assumptions(con):
    rows = {r["key"][4:]: float(r["value"]) for r in con.execute("SELECT key, value FROM app_settings WHERE key LIKE 'roi.%'")}
    return {k: rows.get(k, v) for k, (v, _) in DEFAULTS.items()}


def merge(con, overrides):
    a = get_assumptions(con)
    for k, v in (overrides or {}).items():
        if k not in DEFAULTS:
            raise ValueError(f"Unknown assumption '{k}'")
        lo, hi = LIMITS[k]
        if v is None or not (lo <= float(v) <= hi):
            raise ValueError(f"{k} must be between {lo} and {hi}")
        a[k] = float(v)
    if not a["slope_low_pct"] <= a["slope_central_pct"] <= a["slope_high_pct"]:
        raise ValueError("Productivity slopes must be low ≤ central ≤ high")
    return a


def _hours(runs, a):
    shift_h = SHIFT["end_hour"] - SHIFT["start_hour"]
    if runs == "shift_hot":
        return shift_h * a["working_days"] * a["hot_months"] / 12
    if runs == "shift":
        return shift_h * a["working_days"]
    return 0.0


def evaluate(b, measures, base, fix, a, unit_costs):
    """base/fix: HeatFix metrics dicts. unit_costs: {id: (low, central, high)}."""
    items, capex, om, kwh_used, pv_kwh = [], 0.0, 0.0, 0.0, 0.0
    for mid in measures:
        m = BY_ID[mid]
        qty, unit = m["qty"](b)
        lo, c, hi = unit_costs[mid]
        cap = qty * c
        used = qty * m["kw_per_unit"] * _hours(m["runs"], a)
        gen = qty * a["pv_kwh_per_kwp_day"] * 365 if m.get("pv") else 0.0
        items.append({"id": mid, "label": m["label"], "quantity": qty, "unit": unit, "capex": round(cap),
                      "capex_low": round(qty * lo), "capex_high": round(qty * hi), "om_per_year": round(cap * m["om_pct"] / 100),
                      "life_yr": m["life_yr"], "kwh_used_per_year": round(used), "kwh_generated_per_year": round(gen)})
        capex += cap
        om += cap * m["om_pct"] / 100
        kwh_used += used
        pv_kwh += gen
    energy_net = (pv_kwh - kwh_used) * a["tariff_inr_kwh"]
    shifts_hot = a["working_days"] * a["hot_months"] / 12
    d_excess = base["excess_degC_above_ref"] - fix["excess_degC_above_ref"]
    per_slope = {k: a[f"slope_{k}_pct"] / 100 * d_excess * a["value_per_worker_shift"] * b["workers"] * shifts_hot
                 for k in ("low", "central", "high")}
    r, H = a["discount_rate_pct"] / 100, int(round(a["horizon_years"]))
    out = {}
    for case, prod in per_slope.items():
        flows = [-capex]
        for y in range(1, H + 1):
            repl = sum(it["capex"] for it in items if y % it["life_yr"] == 0 and y < H)
            flows.append(prod + energy_net - om - repl)
        npv = sum(f / (1 + r) ** t for t, f in enumerate(flows))
        cum, payback = 0.0, None
        for t, f in enumerate(flows):
            prev = cum
            cum += f
            if t > 0 and payback is None and cum >= 0:
                payback = round(t - 1 + (-prev / f if f else 0), 1)
        out[case] = {"productivity_per_year": round(prod), "npv": round(npv), "payback_years": payback,
                     "cashflows": [round(f) for f in flows]}
    # Break-even: the value of one worker-shift at which the central-case NPV is exactly zero.
    pv_annuity = sum(1 / (1 + r) ** t for t in range(1, H + 1))
    k = a["slope_central_pct"] / 100 * d_excess * b["workers"] * shifts_hot * pv_annuity   # NPV gained per ₹ of shift value
    npv_without_productivity = out["central"]["npv"] - per_slope["central"] * pv_annuity
    break_even = round(-npv_without_productivity / k) if k > 0 else None
    if break_even is not None and break_even < 0:
        break_even = 0   # pays for itself on electricity alone
    annual_wh = int(round((base["worker_hours_high_or_worse"] - fix["worker_hours_high_or_worse"]) * a["hot_months"]))
    cum_disc, cd = [], 0.0
    for t, f in enumerate(out["central"]["cashflows"]):
        cd += f / (1 + r) ** t
        cum_disc.append(round(cd))
    return {
        "items": items, "capex": round(capex), "capex_low": sum(i["capex_low"] for i in items), "capex_high": sum(i["capex_high"] for i in items),
        "om_per_year": round(om), "energy_net_per_year": round(energy_net), "kwh_generated_per_year": round(pv_kwh),
        "kwh_used_per_year": round(kwh_used), "excess_degC_drop": round(d_excess, 3),
        "cases": out, "cumulative_discounted_central": cum_disc,
        "break_even_value_per_worker_shift": break_even, "npv_without_productivity": round(npv_without_productivity),
        "annual_worker_hours_high_avoided": annual_wh,
        "cost_per_worker_hour_avoided": round(capex / annual_wh) if annual_wh > 0 else None,
        "assumptions": a, "source": SOURCE,
        "not_counted": ["Avoided air-conditioning (the sheds are not air-conditioned)", "Health-care, absenteeism and turnover savings",
                        "Salvage value at the end of the horizon", "Tax effects and subsidies"],
    }
