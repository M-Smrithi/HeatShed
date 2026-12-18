# HeatShed thermal model v0.1 — assumptions

Status: simplified, transparent model for comparing buildings and options. Not a certified
building simulation. Every output is labelled "simulated" or "estimate".

## Structure
Two heat "nodes" per building, solved every 30 s, reported hourly (equations in
`backend/app/thermal/model.py`):

| Node | Gains | Losses |
|---|---|---|
| Roof | sunlight × absorptance | outside convection (10 W/m²K), sky radiation (5.5 × emissivity W/m²K to a sky 8 °C below air), heat passed to indoor air (u_in) |
| Indoor air + contents (80 kJ/m²K) | heat from roof, machines, people (130 W each), lighting (5 W/m²) during shifts | ventilation (1.2 × 1005 × height × ACH / 3600 W/m²K), walls (2.0 W/m²K) |

## Roof types (typical magnitudes, not measured)
| Roof | Absorptance | Emissivity | u_in W/m²K | Heat capacity J/m²K | Radiant share |
|---|---|---|---|---|---|
| Bare metal sheet (weathered) | 0.80 | 0.30 | 2.5 | 4,000 | 0.30 |
| Metal sheet, dark paint | 0.90 | 0.90 | 3.5 | 4,000 | 0.50 |
| Metal sheet + 50 mm insulation | 0.80 | 0.30 | 0.7 | 6,000 | 0.12 |
| Fibre-cement sheet | 0.70 | 0.90 | 3.0 | 12,000 | 0.60 |
| Concrete (RCC) slab | 0.65 | 0.90 | 2.5 | 300,000 | 0.60 |
| Metal sheet, white reflective coating | 0.25 | 0.85 | 3.5 | 4,000 | 0.50 |

"Radiant share" = how strongly occupants feel the roof as radiant heat (inner-surface
temperature share × underside emissivity). To be refined against published measurements
in the research phase.

## Heat-stress estimate
- MRT = Ti + 0.4 × radiant share × (roof − Ti)
- Globe ≈ Ti + 0.55 × (MRT − Ti) (150 mm globe, low air speed)
- Indoor water vapour = outdoor; RH from indoor temperature
- Wet bulb: Stull (2011); natural wet bulb ≈ Tw + 0.1 × (globe − Ti)
- WBGT (estimate) = 0.7 × natural wet bulb + 0.3 × globe (ISO 7243 form, no direct sun)

## Weather (synthetic)
30 days from 1 March 2026 (calendar used only for weekdays), plus 3 spin-up days. Highs about
33 °C, lows about 25 °C, dew point about 24 °C, 5-day heatwave on 17–21 March (+2.5 °C highs).
Fixed random seed 42. To be replaced with real public weather data.

## Known limitations
- No wind, rain, wall solar gain, floor coupling to ground, or zones within a building.
- Indoor humidity ignores moisture from people and processes.
- Natural wet-bulb and globe formulas are approximations; WBGT is a screening estimate.
- Parameters are typical values, not calibrated to any real building.
