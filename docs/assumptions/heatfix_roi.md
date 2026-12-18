# HeatFix, HeatROI and the Budget Optimiser: assumptions (Milestone 5)

All results are **simulated estimates for the fictional demo estate**. They are meant for comparing options, not as a promise of site results.

## Reference period
Every HeatFix, HeatROI and optimiser number uses the **no-scenario synthetic hot-season month**: 1–30 March 2026, which includes the 17–21 March heatwave.
It reads `weather_baseline`, so a running demo scenario never changes these results.
Shift hours are Mon–Sat 08:00–17:00. Each building's workload class sets its thresholds.

## How measures enter the model (`backend/app/data/interventions.py`)
| Measure | Model change | Quantity for cost | Central cost (low–high) | Life |
|---|---|---|---|---|
| Cool roof coating | absorptance 0.25 (0.30 on RCC), emissivity 0.85 | m² roof | ₹300 (200–450) /m² | 7 y |
| Roof insulation | u_in 0.7, radiant share ≤ 0.12 | m² roof | ₹850 (600–1,200) /m² | 20 y |
| Radiant barrier | radiant share × 0.4, u_in × 0.7 | m² roof | ₹220 (150–320) /m² | 15 y |
| Roof turbo ventilators | +3 ACH | 1 per 150 m² (min 2) | ₹5,500 (4,000–8,000) each | 10 y |
| Wall exhaust fans | +8 ACH; 0.4 kW each in hot-month shifts | 12,000 m³/h per fan | ₹16,000 (12,000–22,000) each | 10 y |
| Evaporative coolers | +10 ACH at 75% saturation efficiency, adds water vapour; 1.1 kW each | 18,000 m³/h per cooler | ₹85,000 (60,000–1,20,000) each | 10 y |
| Rooftop solar canopy | sunlight on roof × 0.46 | kWp = 60% of roof / 6.5 m² | ₹45,000 (38,000–55,000) /kWp | 25 y |
| Machine exhaust hoods | machine heat × 0.6; 0.75 kW each, all shifts | 1 per 15 kW of machine heat | ₹60,000 (40,000–90,000) each | 12 y |
| Spot fans | **not modelled**: WBGT ignores air speed | — | — | — |

The costs are **HeatShed planning assumptions**, given as rounded indicative installed costs in 2026 rupees. They are not quotations. Admins can change the central values in Settings.
Measures in the same family replace each other: insulation or radiant barrier; exhaust fans or evaporative coolers.
Packages are simulated together, so effects overlap; the HeatFix page shows the single-measure effects next to the combined effect.

## Model additions (thermal model v0.1, defaults keep the baseline unchanged)
- `solar_factor` scales the sunlight reaching the roof. The heat radiated down by the panels themselves is ignored.
- `evap_ach` and `evap_eff` set the evaporative supply air. Supply temperature = To − eff × (To − outdoor wet bulb). Supply vapour pressure moves the same share of the way towards saturation at the wet bulb. Indoor vapour is the airflow-weighted mix.
  In humid air this is why WBGT falls much less than air temperature.

## Heat metrics
- Shift-average and peak WBGT estimate, and peak indoor air temperature.
- Shift hours at High or worse and at Critical, using the same rules as HeatAlert (vectorised; a test checks they agree).
- Worker-hours at High or worse = those hours × the building's workers.

## Money (HeatROI)
- **Productivity:** loss share = slope × average over shift hours of max(0, indoor air − 27 °C).
  - Central slope 2 %/°C, from Somanathan, Somanathan, Sudarshan & Tewari (2021, *JPE* 129(6)): "annual plant output falls by about 2% per degree Celsius" in Indian manufacturing.
  - Applying it to indoor shift temperatures is a HeatShed assumption.
  - The low (1 %) and high (3 %) slopes are a HeatShed sensitivity range, not from the paper.
  - Value of a worker-shift: ₹1,500 by default. This is a HeatShed assumption; enter the plant's own figure.
  - The benefit is counted for 4 hot months a year by default; other months count zero.
- **Electricity:** solar generation (4 kWh/kWp/day) minus fan, cooler and hood use, both valued at ₹8/kWh. These are assumptions.
  No "avoided air-conditioning" is counted, because the sheds are not air-conditioned.
- **Costs:** capital cost, yearly upkeep (% of capital), and a replacement when a measure's life ends inside the horizon. No salvage value, no taxes, no subsidies.
- **Outputs:**
  - NPV and payback for each slope.
  - Break-even value of a worker-shift: the value at which central NPV = 0. This is the most robust single number to show a judge.
  - Cost per worker-hour taken out of High-or-worse heat.

## Budget Optimiser
- **Candidates:** every applicable, modelled, non-conflicting package of up to 1–3 measures per building, all simulated in one model run.
- **Solver:** OR-Tools CP-SAT with binary choices.
  - At most one package per building, and total central capital cost ≤ budget.
  - Costs are scaled to ₹100 units; the solver rounds them.
- **Goals:**
  - Worker-hours per year moved out of High-or-worse heat.
  - Total NPV (central).
  - Worst buildings first: exposure weighted ×5 if the building has Critical shift hours, ×2 if it has High, ×1 otherwise.
- **Comparisons:**
  - A "value per rupee, take in order" greedy list, shown to make clear the optimiser is not a sorted list.
  - A frontier at 25–200 % of the budget.
