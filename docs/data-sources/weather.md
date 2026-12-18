# Weather data sources (Milestone 4)

HeatShed keeps two weather streams apart:

| Stream | Used by | Source | Label in the UI |
|---|---|---|---|
| Demo-estate weather | Thermal model, alerts, scenarios (fictional estate) | `app/thermal/weather.py`, seed 42 | SYNTHETIC / SIMULATED |
| KINFRA weather | HeatForecast page (real study area) | Open-Meteo, NASA POWER, or bundled sample files | WEATHER MODEL DATA (Open-Meteo), REANALYSIS (NASA POWER), SAMPLE DATA (not live) |

The KINFRA stream never feeds the demo-estate thermal model, and the demo stream is never shown as real weather.

## Open-Meteo (current and 7-day forecast)
* Endpoint: `https://api.open-meteo.com/v1/forecast` for 8.5539 N, 76.8585 E, timezone Asia/Kolkata.
* Variables: temperature_2m, relative_humidity_2m, apparent_temperature, wind_speed_10m, wind_direction_10m,
  precipitation, precipitation_probability, shortwave_radiation; daily max and min.
* "Current" values come from weather models, not a station at KINFRA. The UI says so.
* Validation (`app/services/weather/providers.py`): required blocks present, array lengths match, every value inside a
  plausible range (for example air temperature −40 to 60 °C). Any failure rejects the whole response.
* Refresh: every 30 minutes (background task, 3 tries with back-off). Successful and failed attempts are stored in
  `weather_observations`.
* Freshness: current conditions are "fresh" for 90 minutes, then "STALE · last update N h ago". The green LIVE badge is shown
  only when fresh. When a refresh fails, the last good data is shown with its age and the error.

## NASA POWER (history)
* Endpoint: `https://power.larc.nasa.gov/api/temporal/hourly/point`, parameters T2M, RH2M, WS2M, ALLSKY_SFC_SW_DWN, PRECTOTCORR,
  community RE, local solar time. Fill value −999 becomes "missing".
* Window: about 3 years ending 7 days ago (POWER lags real time).
* Used for the climatological normal: mean daily maximum within ±15 days of the same calendar date in other years (at least 20 days needed).
* This is reanalysis and satellite-derived data, not a station record.

## Heatwave check
IMD's rule for coastal stations: actual maximum ≥ 37 °C **and** departure from normal ≥ 4.5 °C. HeatShed applies it to forecast daily
maxima only when a normal is available. Without history it says the criteria cannot be checked. "Hot" (≥ 35 °C) is HeatShed's own screening
label. None of this is an official IMD warning.

## IMD
IMD's API needs registration and an approved/whitelisted client. It is not connected, and the status panel says so.

## Sample files
`data/sample/weather/open_meteo_forecast_sample.json` and `nasa_power_hourly_sample.json` have the same structure as the real
responses so the parsers and the UI can be tested offline. **Their values are illustrative, generated for the demo; they are not observed,
forecast or NASA POWER values.** They are shown only when the user picks "Sample data", with the badge "SAMPLE DATA · NOT LIVE".

## Not verified in this sandbox
The build sandbox cannot reach api.open-meteo.com or power.larc.nasa.gov (blocked by its network proxy). The live path is covered by tests
with mocked HTTP responses. Check it on your laptop: Admin, HeatForecast, "Refresh now".
