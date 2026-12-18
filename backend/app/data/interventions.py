"""HeatFix intervention catalogue (shared by HeatFix, HeatROI and the Budget Optimiser).

COST FIGURES ARE HEATSHED PLANNING ASSUMPTIONS, not quotations and not taken from a single
published price list. They are rounded, indicative installed costs for India (2026 rupees),
given as a low / central / high range so the uncertainty stays visible. Admins can change the
central values in the app; every result says which values were used.

Physical effects are expressed as changes to the thermal-model inputs, so the SAME model that
produces the baseline readings produces the "after" estimate. Combined packages are simulated
together (effects are not simply added).

Each entry:
  group      measures in the same group are mutually exclusive (pick one)
  applies    function(building) -> (bool, reason)
  effect     function(building, params) -> dict of model parameter changes
  qty        function(building) -> (quantity, unit) used for cost and energy
  unit_cost  (low, central, high) rupees per unit
  om_pct     yearly operation & maintenance as % of capital cost
  life_yr    service life in years (replaced within the analysis horizon if shorter)
  kw_per_unit electricity drawn per unit while running; runs = "shift_hot" (shift hours in hot
             months), "shift" (shift hours all year) or None
  pv         True if it generates electricity (solar canopy)
"""
import math

SHEET_ROOFS = {"metal_bare", "metal_painted_dark", "metal_cool_coated", "metal_insulated", "asbestos_cement"}


def _roof_area(b):
    return b["floor_area_m2"]


def _volume(b):
    return b["floor_area_m2"] * b["height_m"]


def _machine_kw(b):
    return b["machine_w_m2"] * b["floor_area_m2"] / 1000


CATALOGUE = [
    {
        "id": "cool_roof", "label": "Cool roof coating", "group": "roof_surface", "modelled": True,
        "what": "White, highly reflective elastomeric coating on the outer roof surface. Reflects most sunlight so the roof heats far less.",
        "changes": "Roof solar absorptance to 0.25 (0.30 on concrete) and thermal emissivity to 0.85.",
        "applies": lambda b: (b["roof_type"] != "metal_cool_coated", "Roof already has a reflective coating"),
        "effect": lambda b, p: {"absorptance": 0.30 if b["roof_type"] == "rcc_slab" else 0.25, "emissivity": 0.85},
        "qty": lambda b: (_roof_area(b), "m² of roof"),
        "unit_cost": (200, 300, 450), "om_pct": 2.0, "life_yr": 7, "kw_per_unit": 0, "runs": None,
        "caveat": "Reflectance drops as the coating gets dirty; plan cleaning and recoating.",
    },
    {
        "id": "underdeck_insulation", "label": "Roof insulation", "group": "roof_underside", "modelled": True,
        "what": "About 50 mm of insulation under a sheet roof (or over-deck on a concrete slab). Slows heat flowing from the hot roof into the shed.",
        "changes": "Roof-to-room heat transfer to 0.7 W/m²K; radiant heat felt from the roof reduced to 0.12.",
        "applies": lambda b: (b["roof_type"] != "metal_insulated", "Roof is already insulated"),
        "effect": lambda b, p: {"u_in": 0.7, "rad_share": min(p["rad_share"], 0.12),
                                **({} if b["roof_type"] == "rcc_slab" else {"c_roof": p["c_roof"] + 2000})},
        "qty": lambda b: (_roof_area(b), "m² of roof"),
        "unit_cost": (600, 850, 1200), "om_pct": 0.5, "life_yr": 20, "kw_per_unit": 0, "runs": None,
        "caveat": "Check the roof structure and fire rating of the insulation material.",
    },
    {
        "id": "radiant_barrier", "label": "Radiant barrier (reflective foil)", "group": "roof_underside", "modelled": True,
        "what": "Reflective foil laminate under sheet roofing. Cuts the radiant heat workers feel from a hot roof; cheaper than full insulation.",
        "changes": "Radiant share × 0.4; roof-to-room heat transfer × 0.7.",
        "applies": lambda b: (b["roof_type"] in SHEET_ROOFS and b["roof_type"] != "metal_insulated",
                              "Only for uninsulated sheet roofs"),
        "effect": lambda b, p: {"rad_share": p["rad_share"] * 0.4, "u_in": p["u_in"] * 0.7},
        "qty": lambda b: (_roof_area(b), "m² of roof"),
        "unit_cost": (150, 220, 320), "om_pct": 0.5, "life_yr": 15, "kw_per_unit": 0, "runs": None,
        "caveat": "Works only while the foil stays clean and has an air gap.",
    },
    {
        "id": "turbo_vents", "label": "Roof turbo ventilators", "group": "natural_vent", "modelled": True,
        "what": "Wind-driven roof ventilators that let hot air out at the ridge. No electricity.",
        "changes": "+3 air changes per hour (assumed average; real flow depends on wind).",
        "applies": lambda b: (b["roof_type"] in SHEET_ROOFS, "Needs a sheet roof"),
        "effect": lambda b, p: {"ach": p["ach"] + 3},
        "qty": lambda b: (max(2, math.ceil(b["floor_area_m2"] / 150)), "ventilators"),
        "unit_cost": (4000, 5500, 8000), "om_pct": 3.0, "life_yr": 10, "kw_per_unit": 0, "runs": None,
        "caveat": "Flow falls on still days, which are often the hottest.",
    },
    {
        "id": "exhaust_fans", "label": "Wall exhaust fans", "group": "mech_vent", "modelled": True,
        "what": "900 mm industrial exhaust fans that pull outdoor air through the shed during shifts.",
        "changes": "+8 air changes per hour (about 12,000 m³/h per fan).",
        "applies": lambda b: (True, ""),
        "effect": lambda b, p: {"ach": p["ach"] + 8},
        "qty": lambda b: (max(1, math.ceil(8 * _volume(b) / 12000)), "fans"),
        "unit_cost": (12000, 16000, 22000), "om_pct": 3.0, "life_yr": 10, "kw_per_unit": 0.4, "runs": "shift_hot",
        "caveat": "Brings in outdoor air: helps only while indoor air is hotter than outdoor air.",
    },
    {
        "id": "evaporative", "label": "Evaporative air coolers", "group": "mech_vent", "modelled": True,
        "what": "Industrial evaporative coolers that blow water-cooled outdoor air into the shed.",
        "changes": "+10 air changes per hour of air cooled at 75% saturation efficiency. The air also becomes more humid, and the model counts that.",
        "applies": lambda b: (True, ""),
        "effect": lambda b, p: {"evap_ach": p["evap_ach"] + 10, "evap_eff": 0.75},
        "qty": lambda b: (max(1, math.ceil(10 * _volume(b) / 18000)), "coolers (18,000 m³/h)"),
        "unit_cost": (60000, 85000, 120000), "om_pct": 6.0, "life_yr": 10, "kw_per_unit": 1.1, "runs": "shift_hot",
        "caveat": "In humid coastal air the extra moisture cancels much of the cooling for heat stress (WBGT). Uses water.",
    },
    {
        "id": "solar_canopy", "label": "Rooftop solar canopy", "group": "roof_shade", "modelled": True,
        "what": "Solar panels raised on frames over about 60% of the roof. They shade the roof and generate electricity.",
        "changes": "Sunlight reaching the roof × 0.46 (60% covered, panels block about 90%).",
        "applies": lambda b: (True, ""),
        "effect": lambda b, p: {"solar_factor": p["solar_factor"] * 0.46},
        "qty": lambda b: (round(0.6 * _roof_area(b) / 6.5, 1), "kWp"),
        "unit_cost": (38000, 45000, 55000), "om_pct": 1.0, "life_yr": 25, "kw_per_unit": 0, "runs": None, "pv": True,
        "caveat": "Needs a structural check of the roof. The model ignores heat radiated down by the panels.",
    },
    {
        "id": "machine_hoods", "label": "Exhaust hoods over hot machines", "group": "process", "modelled": True,
        "what": "Capture hoods and ducts that take heat from hot machines straight outside.",
        "changes": "Machine heat entering the shed × 0.6.",
        "applies": lambda b: (b["machine_w_m2"] >= 10, "Machine heat too low for hoods to matter"),
        "effect": lambda b, p: {"machine_w_m2": p["machine_w_m2"] * 0.6},
        "qty": lambda b: (max(1, math.ceil(_machine_kw(b) / 15)), "hoods"),
        "unit_cost": (40000, 60000, 90000), "om_pct": 3.0, "life_yr": 12, "kw_per_unit": 0.75, "runs": "shift",
        "caveat": "Effect depends on how much machine heat a hood can capture; check with the machine supplier.",
    },
    {
        "id": "spot_fans", "label": "Spot fans at workstations", "group": "air_movement", "modelled": False,
        "what": "Pedestal or ceiling fans that move air over workers.",
        "changes": "NOT MODELLED. Air movement helps the body lose heat, but WBGT does not include air speed, so HeatShed cannot show the effect in WBGT. In very hot, humid air, fans can even add heat.",
        "applies": lambda b: (True, ""),
        "effect": lambda b, p: {},
        "qty": lambda b: (max(1, math.ceil(b["workers"] / 4)), "fans"),
        "unit_cost": (3000, 4500, 7000), "om_pct": 5.0, "life_yr": 7, "kw_per_unit": 0.08, "runs": "shift_hot",
        "caveat": "Useful as a comfort measure; not included in the optimiser because its benefit is not modelled.",
    },
]
BY_ID = {m["id"]: m for m in CATALOGUE}
SOURCE_NOTE = ("Costs: HeatShed planning assumptions (indicative installed costs in India, 2026 rupees), "
               "shown as low / central / high. Not quotations. Replace with supplier quotes before deciding.")
