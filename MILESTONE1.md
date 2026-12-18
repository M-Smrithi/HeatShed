# HeatShed — Milestone 1 (backend core)

What's included: FastAPI app, SQLite database, fictional demo estate, HeatSense simulated
readings, HeatAlert rules and history, HeatDiagnose, and 25 tests. Plus the provisional
KINFRA campus layer and documentation.

Everything runs on the **fictional demo estate**. KINFRA geography is provisional and lives
separately in `data/geo/` (see `docs/data-sources/kinfra_provisional.md`).

## Install (from the project root, ~/Projects/heatshed)

```bash
cd ~/Projects/heatshed
unzip -n ~/Downloads/heatshed_milestone1.zip      # -n = never overwrite existing files
printf "backend/heatshed.db\nbackend/.env\n" >> .gitignore
```

Every command below runs in the **backend folder with the venv active**:

```bash
cd ~/Projects/heatshed/backend
source .venv/bin/activate
```

## Stage 1 — app and health endpoint
```bash
python -m pytest tests/test_stage1_health.py
```
Expect: `2 passed`

## Stage 2–3 — database and fictional demo estate
```bash
python -m app.seed
python -m pytest tests/test_stage2_estate.py
```
Expect: `Seeded 16 fictional buildings, 11520 simulated readings (2026-03-01T00:00 to 2026-03-30T23:00) ...`
then `3 passed`. (`python -m app.seed` is also a full reset: it rebuilds `heatshed.db`.)

## Stage 4 — HeatSense thermal model and readings
```bash
python -m pytest tests/test_stage4_heatsense.py
```
Expect: `8 passed` (checks the wet-bulb formula, that a reflective roof and more ventilation
cool a shed, and the readings API).

## Stage 5 — HeatAlert
```bash
python -m pytest tests/test_stage5_heatalert.py
```
Expect: `8 passed` (single spikes ignored, sustained heat opens an alert, hysteresis,
escalation, acknowledgement, config validation).

## Stage 6 — HeatDiagnose
```bash
python -m pytest tests/test_stage6_heatdiagnose.py
```
Expect: `4 passed`

## All tests
```bash
python -m pytest
```
Expect: `25 passed`

## Run the API and try it in the browser
```bash
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000/docs. Try in order:
1. `GET /api/health` → `"buildings_loaded": 16`
2. `GET /api/sim/state` → `cursor_ts` = `2026-03-17T06:00` (morning of a heatwave day)
3. `POST /api/sim/advance` with `{"hours": 8}` → clock moves to 14:00, alert events appear
4. `GET /api/buildings/B-12` → `"level_name": "red"`, WBGT estimate about 36
5. `GET /api/alerts?status=open` → open alerts with explanation and actions
6. `POST /api/alerts/{id}/acknowledge` with `{"by": "Shift supervisor"}`
7. `GET /api/buildings/B-12/diagnosis` → roof and ventilation "likely"
8. `POST /api/sim/reset` → back to 06:00, alert history rebuilt
Stop the server with Ctrl+C.

## Optional: rebuild the KINFRA provisional layer
Put your `kinfra_thumba_osm.geojson` in `data/geo/`, then from the project root:
```bash
cd ~/Projects/heatshed && source backend/.venv/bin/activate
python scripts/build_kinfra_provisional.py data/geo/kinfra_thumba_osm.geojson
```
Expect: `campus 105.74 acres, 224 candidate buildings, Softland anchor -> way/1202335858 ...`

## API summary
| Method | Path | Purpose |
|---|---|---|
| GET | /api/health | Status |
| GET | /api/estates | Estates (demo is `fictional_demo`) |
| GET | /api/buildings | Buildings with current level |
| GET | /api/buildings/{id} | One building, latest reading, thresholds |
| GET | /api/buildings/{id}/readings?hours=48&scope=upto_cursor\|all | HeatSense readings |
| GET | /api/weather?hours=48 | Synthetic outdoor weather |
| GET/POST | /api/sim/state, /api/sim/advance, /api/sim/reset | Simulation clock |
| GET | /api/alerts?status=open\|closed&building_id= | Alerts with events and actions |
| POST | /api/alerts/{id}/acknowledge | Acknowledge |
| GET/PUT | /api/alert-config, /api/alert-config/{class} | Thresholds (validated) |
| GET | /api/buildings/{id}/diagnosis?window_hours=72 | HeatDiagnose |

## Files added
```
backend/app/        main.py config.py db.py seed.py schemas.py
backend/app/api/    health, buildings, sim, alerts, diagnose
backend/app/services/ heatalert.py heatdiagnose.py
backend/app/thermal/  model.py weather.py
backend/app/data/     demo_estate.py
backend/tests/      conftest + 5 stage test files
backend/pytest.ini  backend/.env.example
scripts/build_kinfra_provisional.py
data/geo/kinfra_thumba_campus_provisional.geojson
docs/assumptions/   thermal_model.md heat_alerts.md
docs/data-sources/  kinfra_provisional.md
docs/design/        design-system.md (red theme for the frontend milestone)
```
