# HeatShed — Milestone 4 (real satellite layer, weather service, full alert workflow, scenarios, building management)

## What's new
- **Landsat surface temperature on HeatScan (KINFRA view).** Real ingestion of your GeoTIFF: validated, de-duplicated by
  SHA-256, raw file never changed, display image reprojected with nearest-neighbour resampling (no invented detail).
  Layer toggles, opacity, legend, metadata, "REAL SATELLITE DATA" label, click-to-inspect a pixel, and a clear warning
  that this scene has **0 valid pixels over the campus**.
- **HeatForecast (new page): weather service for KINFRA Thumba.** Open-Meteo (current + 7-day forecast), NASA POWER
  (history for the climatological normal), and a bundled sample. Every view shows its source, timestamps and freshness.
  The green LIVE badge appears only when data is under 90 minutes old; otherwise "STALE · last update N h ago".
  A failed live request is shown as a failure. It is never filled with sample or simulated data.
  The heatwave check uses IMD's coastal rule only when a normal is available. The weather service is separate from the thermal model.
- **HeatAlert, full workflow.** Severity Medium/High/Critical from two rules (WBGT estimate and indoor air temperature).
  Lifecycle Open → Acknowledged → Assigned → Escalated → Resolved → Reopened. Each step records the user, the plant-clock
  time and the reason, and resolve, escalate and reopen require a reason. Comments, a timeline, filters kept in the URL, and a summary
  strip you can click. An alert that was resolved while still hot reopens automatically if its severity rises. There is one alert per
  building per heat episode, and every alert is labelled "SIMULATED EVENT". Estate-level **outdoor heat advisories** (Low/Medium) are separate.
  Temperature-rule settings are on the Settings page.
- **In-app notifications** (bell, unread count, mark read). They go to the Admins and the assigned Facility Managers for High/Critical alerts,
  assignments and escalations. No email, SMS or push is sent, and the UI says so.
- **Demo Scenario Controller** (Admin only, new page): Normal, Rising temperature, Heatwave, High-risk building
  (ventilation failure), Critical heat event, Custom. A scenario changes the weather from the current plant-clock time onward and
  re-runs the thermal model. The normal alert engine then reacts as the clock moves. While a scenario runs, a striped
  SIMULATED banner shows on every page and every value is labelled "SIMULATED scenario #N". The scenario-vs-baseline comparison
  has a chart and a per-building table. Stop returns the future to the baseline. Demo reset restores everything.
- **Admin building management v2.** Search; filter by type, risk and status; details panel with a location map; add with an
  optional custom ID (e.g. WH-101, unique even across archived buildings); a building-type list; placement by clicking the estate plan
  (overlaps are refused); size, roof material with its properties, ventilation, machines, workers and workload; Facility Manager
  assignment. Edit re-runs the model **from the plant clock onward** and keeps earlier history. Archive is a soft delete with a reason:
  history is kept and the active alert is closed with that reason. Restore is available. All of it is enforced on the server.
- **Clickable Overview.** The metric cards and the risk distribution open HeatScan or HeatAlert with the matching filter.

## Behaviour changes from Milestone 3 (documented test changes)
- Building edits no longer rewrite past readings or rebuild alert history. `test_editing_roof_reruns_the_thermal_model` became
  `…_from_now_on` and checks that history before the plant clock is unchanged.
- Deactivate became **Archive/Restore** endpoints. `test_building_validation_deactivate_and_create` became `…_archive_and_create`,
  and the new building is placed at x 245 because the overlap check refuses the old spot (it overlapped B-16).
- Alert-threshold changes apply from now on. `test_config_update_is_validated_and_rebuilds_history` became `…_applies_going_forward`.
- `test_unacknowledged_red_escalates` now checks the wording "no email or SMS is sent".
- `test_stage5` in-memory fixture runs the migrations (new alert columns live there).
- Alerts that opened and cleared before the demo start are marked "Resolved · System (demo history)" so the inbox starts clean.
  A Milestone 3 database is upgraded the same way (closed alerts resolved by "System (upgrade)").

## Install
```bash
cd ~/Projects/heatshed
git add -A && git commit -m "Before Milestone 4"
unzip -o ~/Downloads/heatshed_milestone4.zip
printf "data/processed/\n" >> .gitignore
```
The zip includes your Landsat file as `data/raw/landsat/KINFRA_Landsat_LST_20251031.tif`. It is byte-identical to the file you uploaded
(SHA-256 4487328a…294bc); only the `_1` suffix was dropped from the name. A sidecar `.json` next to it holds the satellite, date and cloud cover.
No new Python or npm packages (`httpx` was already in requirements.txt).

Add to `backend/.env` (optional; defaults shown):
```
HEATSHED_WEATHER_MODE=live
HEATSHED_WEATHER_AUTOREFRESH=1
```

Backend (venv active):
```bash
cd ~/Projects/heatshed/backend
source .venv/bin/activate
python -m pytest          # expect: 67 passed
python -m app.seed        # optional: fresh demo database (your existing one is upgraded automatically otherwise)
uvicorn app.main:app --reload
```
Frontend:
```bash
cd ~/Projects/heatshed/frontend
npm run build && npm run dev
```

## Try it (5 minutes)
1. Sign in as demo Admin → **HeatForecast** → **Refresh now**. On your laptop this should fetch Open-Meteo and NASA POWER.
   Switch to **Sample data** to see the purple "SAMPLE DATA · NOT LIVE" label.
2. **HeatScan → KINFRA Thumba**: the Landsat layer, its warning, and click a sea pixel (about 28–29 °C) versus a campus pixel (masked).
3. **Overview** → click "In elevated or severe heat" → HeatScan opens filtered.
4. **Scenarios → Critical heat event → Start**, then **+6 h** twice. Watch the banner, the bell and HeatAlert.
5. **HeatAlert**: Assign → comment → Resolve (reason) → Reopen. Check **Admin → Activity log**.
6. **Admin → Buildings → Add building**: ID `WH-101`, type Warehouse, click an empty spot on the plan, pick the Facility Manager → Add.
   It appears on Overview, HeatScan and HeatSense, and for the manager. Archive it with a reason, set the filter to Archived, then Restore.
7. Sign in as the Facility Manager: Scenarios and Admin are refused, and the API answers 403 even if called directly.
