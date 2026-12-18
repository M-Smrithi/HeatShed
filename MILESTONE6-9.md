# HeatShed — Milestones 6 to 9 (final prototype, v0.9.0)

The last four milestones in one package:
- **M6** HeatAction, AI Copilot and reports.
- **M7** IoT sensors and real-data KINFRA HeatSense.
- **M8** ML pipeline.
- **M9** Guided judge tour, polish and demo script.

The whole loop now connects:
**HeatAlert → HeatDiagnose → HeatFix → HeatROI / Budget → saved plan → HeatAction work order → retrofit applied to the digital twin → simulated verification**.
The Copilot and the reports sit on top of the loop.

## Install
```bash
cd ~/Projects/heatshed
git add -A && git commit -m "Before Milestones 6-9"
unzip -o ~/Downloads/heatshed_milestones6-9.zip
cd backend && source .venv/bin/activate
python -m pip install -r requirements.txt      # anthropic, reportlab already pinned
python -m pytest                               # expect: 125 passed
cd ../frontend && npm install && npm run build
```
Run the app as before:
```bash
uvicorn app.main:app --reload    # backend
npm run dev                      # frontend
```
Your database upgrades itself to schema 6 on start.

**Optional ML extras** (XGBoost and LightGBM; without them the app still works with Random Forest and HistGradientBoosting):
```bash
brew install libomp
python -m pip install -r requirements-ml.txt
```

**Optional Claude Copilot**: put `ANTHROPIC_API_KEY=...` in `backend/.env`, never in the frontend. Without a key the Copilot runs in a clearly labelled offline mode.

## What's new

### M6 · HeatAction (work orders)
- **Board and list views.**
  - Columns: To do, In progress, Blocked, Done, Verified, Reopened.
  - Filters for status, priority, building, assignee, overdue and text search. Filters are kept in the page address.
- **Where work orders come from:** a saved plan, an alert ("Create work order" on HeatAlert) or the Copilot (only after you press Confirm).
- **Due dates** use the plant clock, so "overdue" means overdue in the demo's time.
- **Transitions are checked on the server.**
  - Block, reopen and cancel need a reason.
  - Only Admins can verify or cancel; this also holds for direct API calls.
  - Every step goes on a timeline with who, when and why. There are comments as well.
- **Completing a retrofit with "Apply to digital twin"** records the measures as installed on the building. The building is then re-simulated from the plant clock onwards, so the readings, alerts and dashboard change.
- **Verification check** (labelled *SIMULATED CHECK*).
  - Needs at least 18 shift hours after completion.
  - Compares the shed with a counterfactual run without the fix, and passes if at least 50 % of the expected WBGT drop is seen.
  - An Admin can override a failed check, but must give a reason.
- **In-app notifications** go to the assignee, and to Admins on complete, block and reopen. No email or SMS is sent.
- **Admin → Buildings → "Fixes (n)"** removes installed measures from a building again (useful to reset a demo). The work-order history is kept.
- HeatFix and HeatROI now mark installed measures as "Already installed". A link that includes them drops them and says why.

### M6 · AI Copilot
- **12 tools**:
  - estate overview, alerts, building status, diagnosis, fix options, simulate fix, ROI, budget optimiser, work orders, propose work order, KINFRA weather, satellite summary.
  - The tools run with the signed-in user's permissions, so a Facility Manager cannot reach other buildings through the Copilot.
- **Claude mode** (with a key): a tool-use loop of up to 6 rounds on the server. The model is set by `HEATSHED_COPILOT_MODEL`.
  - If the call fails, the Copilot falls back to offline mode and says so.
- **Offline mode** (no key, or `HEATSHED_COPILOT_MODE=offline`): fixed rules answer the same kinds of questions using the same tools. It is badged "OFFLINE MODE · fixed rules, not AI".
- **Answers show each tool used**, as chips that link to the right page.
- **Work-order proposals** need a Confirm click.
- **Microphone and read-aloud** use the browser's speech features where available.
- **The log** stores tool names and timings, not message text.

### M6 · Reports
- **PDFs**: estate summary and building report. Both are scoped to the user, include a 72-hour chart and carry an honesty disclaimer on every page.
- **CSV exports**: buildings, alerts, work orders, plans, readings, and the activity log (Admin only).
- Every download is recorded in the activity log.

### M7 · IoT sensors
- **Admin → Devices.**
  - Register a device. Its key (`hsk_…`) is shown once and only a hash is stored.
  - You can rotate keys and enable or disable devices.
  - Health is shown as online, stale, offline or never; low battery and weak signal are flagged; there are accepted and rejected counts for the last 24 h, plus a list of rejected readings.
- **`POST /api/iot/readings`** with header `X-Device-Key`.
  - Checks: value ranges, a time zone on the timestamp, not in the future, not too old, duplicates and rate limits.
  - Flags: stuck sensors, sudden jumps, and a globe colder than the air.
  - The response tells the device which LED colour to show and whether to sound the buzzer.
- **Device code in `scripts/iot/`.**
  - ESP32 sketch: SHT31 plus a DS18B20 globe and roof probe.
  - MQTT bridge (paho-mqtt).
  - Simulator, which registers as a **TEST DEVICE** so its data is never labelled as a measurement.
- **HeatSense "Sensors" tab**: real sensor readings with an honest empty state when there are none.

### M7 · KINFRA real-data HeatSense
- **HeatSense → KINFRA Thumba.**
  - Live Open-Meteo weather drives the physics model for a shed **you describe**: roof, ventilation, machines, workers and height.
  - It is labelled **HYPOTHETICAL**, because no indoor data from KINFRA buildings exists.
- **If live weather is unavailable**, the page says so and nothing is substituted.
- **"Sample weather"** is an explicit, labelled choice.
- The source selector covers simulation, ML estimate and sensors.

### M8 · ML pipeline
- **Dataset adapters**:
  - NASA POWER, ERA5-Land (unit conversion, RH from dewpoint, de-accumulated radiation), Landsat C2, ORNL, Bremen and ASHRAE TCDB II.
  - Each adapter handles column aliases or a `columns.json` override, and writes a manifest with sha256, sample flag and issues.
  - **Raw files are never changed.**
- **Indoor surrogate model.**
  - Learns the physics model across 48 random sheds and real ingested weather (never sample data).
  - The split is chronological (60/20/20) and every 6th shed is held out entirely.
  - It competes RF, HistGradientBoosting, XGBoost and LightGBM against a linear baseline.
- **Validation gates**:
  - MAE ≤ 1.0 °C;
  - MAE ≤ 1.5 °C on unseen sheds;
  - at least 25 % better than the baseline;
  - no sample data;
  - chronological split.
  - Promotion is refused unless every gate passes.
- **Also included**:
  - an outdoor model (against a persistence baseline);
  - an empirical indoor model for ORNL/Bremen/ASHRAE data, carrying the warning "Not validated for Kerala factories".
- **Model registry.**
  - Versions, cards (with `not_for` and `validated_for: []`), and promote/retire actions.
  - Admin → ML models in the UI, or the `python -m app.ml.cli` commands.
- **HeatSense "ML estimate" tab**: compares the ML and physics results and shows the MAE. It is labelled *ML ESTIMATE (surrogate…)*, never as a measurement.

### M9 · Tour and polish
- **Guided judge tour** (compass button in the top bar, or `?tour=1`): 12 steps with "do it for me" actions. The scenario step is shown to Admins only.
- **`DEMO_SCRIPT.md`**: a 5-minute script and likely judge questions with answers.
- **Fixes**:
  - phone layouts;
  - Indian number grouping (₹13,38,750) in Copilot answers;
  - level names in all text (Normal, Caution, Elevated, Severe);
  - demo reset now works with open work orders.

## Database
| Migration | Adds |
|---|---|
| 5 | `buildings.retrofits`, `actions`, `action_events`, `action_comments`, `copilot_log` |
| 6 | `devices`, `sensor_readings` (unique per device and timestamp), `sensor_rejects`, `ml_models` |

## New endpoints
```
POST  /api/admin/buildings/{id}/clear-retrofits     (Admin)
GET   /api/actions   ·  POST /api/actions
GET   /api/actions/summary
GET   /api/actions/{id}  ·  PATCH /api/actions/{id}
GET   /api/actions/{id}/verification
POST  /api/actions/{id}/transition                  start|block|complete|verify|reopen|cancel
POST  /api/actions/{id}/comments
GET   /api/copilot/status  ·  POST /api/copilot/chat
GET   /api/reports/estate.pdf
GET   /api/reports/building/{id}.pdf
GET   /api/reports/{kind}.csv                       buildings|alerts|actions|plans|readings|audit
POST  /api/iot/readings  (X-Device-Key)  ·  POST /api/iot/readings/batch
GET   /api/iot/readings
GET   /api/iot/devices  ·  POST /api/iot/devices    (Admin)
POST  /api/iot/devices/{id}/rotate-key              (Admin)
POST  /api/iot/devices/{id}/enable|disable          (Admin)
GET   /api/iot/rejects                              (Admin)
GET   /api/heatsense/sources/{id}
GET   /api/heatsense/kinfra?source=live|sample&roof_type&ach&machine_w_m2&workers&height_m
GET   /api/ml/datasets  ·  POST /api/ml/datasets/{id}/ingest   (Admin)
GET   /api/ml/models  ·  POST /api/ml/train  ·  POST /api/ml/models/{id}/promote|retire   (Admin)
GET   /api/ml/predict/building/{id}
```

## ML on your laptop (about 1 minute)
```bash
cd backend
python -m app.ml.cli ingest nasa_power    # needs internet; or put files in data/ml/raw/
python -m app.ml.cli train-surrogate
python -m app.ml.cli models
python -m app.ml.cli promote <id>         # refused unless all gates passed
```
Or use Admin → ML models → "Train indoor surrogate".
Trained models live in `data/ml/` and are git-ignored.

## Known limitations
- **Indoor temperatures are simulated**: from a physics model, or from an ML surrogate of that model.
  - None are measurements until a real sensor is installed.
  - Model-derived risk levels are not certified occupational measurements.
- **The ML surrogate learns the physics model, not real sheds.** Its gates show it copies the model accurately; they say nothing about accuracy on real factories.
  - The empirical indoor model, trained on European or US office datasets, is not validated for Kerala factories, and its card says so.
- **The KINFRA campus outline is provisional** (OSM way 315265626). The anchor building is unconfirmed. There is no KINFRA indoor data.
- **The verification check compares two simulations**, so it shows the workflow, not a field measurement.
- **Notifications are in-app only.**
- **Not tested from the build environment**:
  - live Claude calls and live Open-Meteo weather (no internet there; both have tested fallbacks, and the Claude loop is tested with a fake client);
  - the ESP32 sketch on real hardware.
- **The main JS bundle is about 1.2 MB** (342 kB gzipped), fine for a demo.
