# HeatAlert rules (demo defaults)

| Workload | Reference WBGT R | Yellow from | Orange from | Red from |
|---|---|---|---|---|
| Light | 31.0 | 29.5 | 31.0 | 33.5 |
| Moderate | 29.5 | 28.0 | 29.5 | 32.0 |
| Heavy | 28.0 | 26.5 | 28.0 | 30.5 |

These are DEMO DEFAULTS for the fictional estate, not values from any standard. A competent
person must set them from the site's chosen guidance (e.g. ISO 7243 or ACGIH TLV tables),
allowing for workload, clothing and acclimatisation. Editable via `PUT /api/alert-config/{class}`.

- Raise a level only after 2 consecutive hourly readings at or above it.
- Lower only after 2 readings below the band minus 0.5 °C (prevents flicker).
- Unacknowledged Red for 1 simulated hour → "escalated" event. Demo only: nothing is sent.
- Recommended actions are a demo list; replace with the site's heat-response procedure.
- Finding from the simulation: in humid hot-season conditions most uninsulated metal sheds
  exceed these demo thresholds most afternoons. That is a model result, not a measurement.
