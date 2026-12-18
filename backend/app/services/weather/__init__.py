"""HeatShed weather service — separate from the thermal model.

Sources (selected per request, never mixed silently):
  live    Open-Meteo forecast API (current conditions + 7-day hourly forecast), stored on each
          successful fetch. If a fetch fails, the last SUCCESSFUL live data is shown with its age
          and the error. Sample data is never substituted.
  history NASA POWER hourly point API (reanalysis), used for historical context and the
          climatological normal needed for heatwave classification.
  sample  Bundled example responses in the same formats, always labelled SAMPLE (not live).

IMD's API (api.imd.gov.in) needs registration and an approved/whitelisted client; it is not
wired in. See docs/data-sources/weather.md.
"""
from .service import (KINFRA, freshness, get_kinfra_weather, history_summary, refresh_history,  # noqa: F401
                      refresh_live, status, weather_mode)
