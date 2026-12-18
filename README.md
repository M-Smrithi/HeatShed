<div align="center">

# 🌡️ HeatShed

### AI-powered industrial heat intelligence and optimisation platform

*From a satellite view of a hot industrial park to a costed, tracked and verified cooling plan for each factory shed.*

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6?logo=typescript&logoColor=white)
![Tests](https://img.shields.io/badge/backend%20tests-146%20passing-2ea44f)
![Version](https://img.shields.io/badge/version-1.0.0-orange)

</div>

---

## Why HeatShed exists

Walk into a metal-roofed factory shed in Kerala on a March afternoon and you feel the problem at once. The roof radiates heat, the air barely moves, machines add more, and the people working there carry the cost: fatigue, mistakes, heat illness and lost output.

Most small and medium industrial units have **no idea how hot their sheds really get**. Nobody measures it, so nobody acts. When someone does want to fix it, they face a second wall: *which* fix is worth the money? Is it a cool roof, better ventilation, insulation or evaporative cooling? And for which building first?

HeatShed is my attempt to close that gap. It brings satellite screening, weather, a physics model of a shed, sensors, machine learning and an investment optimiser into one workflow that a facility manager can actually use. It is honest about where every number comes from.

> **Study area:** KINFRA Small Industries Park, Menamkulam, Thumba, Thiruvananthapuram, Kerala, India.
> The working demo runs on a **fictional 16-shed estate**. Every indoor value there is *simulated* and labelled that way. HeatShed never invents real factory measurements.

---

## Contents

- [What it does](#what-it-does)
- [The workflow](#the-workflow)
- [Modules](#modules)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Machine learning](#machine-learning)
- [Datasets and licences](#datasets-and-licences)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Training the models](#training-the-models)
- [IoT: simulator, ESP32 and MQTT](#iot-simulator-esp32-and-mqtt)
- [Testing](#testing)
- [API documentation](#api-documentation)
- [Running the demo](#running-the-demo)
- [Known limitations](#known-limitations)
- [Roadmap](#roadmap)
- [References and acknowledgements](#references-and-acknowledgements)
- [Licence](#licence)

---

## What it does

**Objectives**

1. **Find** sheds that are likely to overheat, using satellite surface temperature, weather and a building model.
2. **Understand** *why* a shed is hot: roof, ventilation, machine heat, occupancy or the building itself.
3. **Test** cooling measures *before* spending money, and see their effect on heat stress.
4. **Decide** what to fund with a fixed budget, using real optimisation instead of a gut-feel ranking.
5. **Act and verify**: turn the decision into work orders, track them, and check the result.

**The idea in one line:** a digital twin of each shed, fed by real weather (and sensors where available), wrapped in a workflow that ends in action rather than a dashboard.

### Honesty is a feature

Industrial heat is a safety topic, so HeatShed labels every value with its source and never mixes them:

| Label | What it means |
|---|---|
| 🛰️ **Satellite** | Real Landsat land-surface temperature (~100 m pixels). Surface, not air or indoor temperature. |
| 🌦️ **Real weather** | Live Open-Meteo / NASA POWER data for KINFRA, with its freshness. If a fetch fails, the app says so. |
| 📟 **Measured** | Readings from a real IoT sensor. |
| 🧪 **Test device** | Simulator or bench readings. Never counted as measurements. |
| 🧮 **Simulated** | Physics-model indoor conditions for the fictional estate. |
| 🤖 **ML estimate** | Output of the ML surrogate, which learned the physics model, not real factories. |
| 🏢 **ORNL reference** | Measured data from a US office building, used only as a reference experiment. |
| 💭 **Hypothetical** | A KINFRA shed *you* describe, driven by real weather. |

---

## The workflow

```mermaid
flowchart LR
    A[🛰️ HeatScan<br/>satellite screening] --> B[🌡️ HeatSense<br/>indoor conditions]
    B --> C[🚨 HeatAlert<br/>risk alerts]
    C --> D[🩺 HeatDiagnose<br/>root causes]
    D --> E[🔧 HeatFix<br/>test measures]
    E --> F[₹ HeatROI<br/>cost and return]
    F --> G[🎯 Budget Optimiser<br/>best portfolio]
    G --> H[📋 HeatAction<br/>work orders + verification]
    H --> I[📄 Reports]
    J[💬 AI Copilot] -.can run the whole chain.-> A
```

Ask the Copilot *"A heatwave is approaching. I have ₹10 lakh. Which buildings are most exposed, why, and what should I fund?"* It runs the chain for you: heatwave what-if, diagnosis, measure comparison, budget optimisation, draft work orders and a report. It changes nothing until you press **Confirm**.

---

## Modules

| Module | What you can do |
|---|---|
| **Overview** | One screen for the estate: hottest sheds, active alerts, open work orders, heat levels (Normal / Caution / Elevated / Severe). |
| **HeatScan** | Map of the estate and of the real KINFRA campus (provisional OSM outline) with a Landsat 9 surface-temperature layer. It shows scene date, pixel size, valid-pixel coverage and a plain warning that 100 m pixels can't compare individual sheds. |
| **HeatSense** | Hourly indoor air temperature and a WBGT heat-stress *estimate* per shed. Source tabs: **Simulation**, **ML estimate**, **Sensors**, **ORNL reference**. The **KINFRA** mode drives a shed you describe with live weather. |
| **HeatForecast** | Live KINFRA weather (Open-Meteo) and history (NASA POWER), with freshness in IST. |
| **HeatAlert** | Configurable risk thresholds and a real workflow: acknowledge, notes, escalation and resolution, with general protective advice for safety staff. |
| **HeatDiagnose** | Ranked likely causes, each with its evidence, a confidence level and the information that's missing. |
| **HeatFix** | Simulate nine cooling measures (cool roof coating, roof insulation, radiant barrier, turbo ventilators, wall exhaust fans, evaporative coolers, rooftop solar canopy, machine exhaust hoods, spot fans) with the same thermal model. Overlapping effects are handled honestly, and plans can be saved. |
| **HeatROI** | Cost ranges, NPV, payback and break-even per worker-shift, in ₹ with Indian digit grouping. |
| **Budget Optimiser** | Google OR-Tools picks the best combination of packages for a budget and explains why. It's compared with a simple ranked list. |
| **HeatAction** | Work orders on a board or list. Start, block, complete (optionally recording the fix in the digital twin), comment, reopen and cancel, with a full timeline. A **simulated** verification check compares runs with and without the fix, clearly marked *not a site inspection*. |
| **AI Copilot** | Claude tool-calling over 18 backend tools, with your permissions. It keeps context across follow-ups and shows results as cards built from backend data. A labelled offline mode works without an API key, plus optional voice input and read-aloud. |
| **Reports** | Estate and building PDFs (sources, units, model versions, disclaimer) and CSV exports. |
| **Scenarios** | Admin-only demo controller: heatwave, rising temperature, ventilation failure, critical event or custom. |
| **Admin** | Users and roles, buildings, IoT devices (hashed keys, health, rejected readings), the ML model registry, the activity log and system status. |

There are two roles, **Admin** and **Facility Manager**. Permissions are enforced on the server, so a manager sees only their assigned buildings even through direct API calls.

---

## Architecture

```mermaid
flowchart TB
    subgraph Browser["Browser · React + Vite + TypeScript"]
        UI[16 pages · Leaflet maps · Recharts · guided tour]
    end
    subgraph Backend["FastAPI · Python 3.12"]
        API[19 routers · auth + role checks]
        SVC[Services: alerts · diagnose · heatfix · ROI · OR-Tools budget<br/>work orders · Copilot · reports · IoT · weather · satellite]
        PHY[Two-node shed thermal model]
        ML[ML: adapters · ORNL pipeline · training · registry]
    end
    DB[(SQLite<br/>migrations 2–6)]
    DATA[/data: Landsat GeoTIFF ·<br/>KINFRA outline · samples · ML files/]
    IOT[ESP32 · MQTT bridge · simulator]
    EXT[Claude API · Open-Meteo · NASA POWER · OSM tiles]

    UI <-->|JSON + bearer token| API
    API --> SVC --> PHY
    SVC --> ML
    SVC <--> DB
    ML <--> DATA
    IOT -->|POST /api/iot/readings| API
    SVC -.optional.-> EXT
```

**How the digital twin works.** Each shed is a two-node thermal model (roof and indoor air). It's stepped every 30 seconds from weather, sunlight, ventilation, machine heat and occupancy. It runs on a *plant clock* that you can advance or reset, so a week of heat can be demonstrated in minutes. Recording a fix as installed re-simulates that shed from "now".

---

## Tech stack

| Layer | Tools |
|---|---|
| **Backend** | Python 3.12, FastAPI, Pydantic 2, Uvicorn, SQLite |
| **Modelling** | NumPy, pandas, SciPy, scikit-learn; optional XGBoost and LightGBM |
| **Optimisation** | Google OR-Tools (CP-SAT) |
| **Geospatial** | rasterio, shapely, pyproj, Leaflet |
| **AI** | Anthropic SDK (server-side tool use) plus an offline rule engine |
| **Reports** | reportlab (PDF), CSV |
| **Frontend** | React 19, Vite 8, TypeScript 5.9, Tailwind CSS 4, Recharts 3, React Router 7 |
| **IoT** | ESP32 (Arduino), SHT31, DS18B20 globe thermometer, optional MQTT (paho-mqtt) |
| **Quality** | pytest (146 tests), TypeScript checks, oxlint, Playwright end-to-end run |

---

## Machine learning

HeatShed runs **three separate ML experiments**. They answer different questions, so they are never merged into one model or one headline number.

### 1 · Indoor surrogate (emulates the physics model)

- **What it is:** a fast LightGBM emulator of HeatShed's own thermal model.
- **Training data:** 48 randomised synthetic sheds and a generated weather month. Every 6th shed is held out entirely, and the split is chronological.
- **Targets:** physics-model output, **not measurements**.
- **Result:** test MAE **0.141 °C** (baseline 0.873 °C); **0.884 °C** on sheds it never saw.
- **What the result means:** it copies the physics model faithfully. It says **nothing** about accuracy on real factories.

### 2 · ORNL empirical model (learns from real measurements)

- **Data:** measured 1-minute data from **one office building at Oak Ridge National Laboratory, Tennessee, USA**. It covers 7 HVAC scenarios and 12 zones, 777,504 zone-minutes in all.
- **Task:** a nowcast of current indoor air temperature (15-minute bins) from weather plus measured HVAC data. It is not a forecast and uses no past indoor readings.
- **Validation:**
  - per-scenario chronological split with a 6-hour embargo;
  - two zones never used in training;
  - leakage checks;
  - four algorithms compared against two baselines.

| Model | Algorithm | Test MAE | RMSE | Unseen-zone MAE | Gates |
|---|---|---|---|---|---|
| **Weather + HVAC** | XGBoost | **1.091 °C** | 1.622 °C | 1.242 °C | ✅ all passed |
| Weather only | LightGBM | 1.456 °C | 2.015 °C | 1.489 °C | ❌ rejected |
| Baseline (same zone and scenario average) | – | 1.525 °C | – | – | – |

The weather-only model was **rejected**: it beat the baseline by only 4.5 %, and the gate requires 10 %. The gate was fixed before training and was not moved afterwards.

**Where the empirical model is weak:** when the HVAC is switched off, the building heats up over several days and the model under-predicts by about 2–2.6 °C. That free-floating case is the one closest to an unventilated shed. It's a big part of why HeatShed's shed estimates come from a physics model, and why real sensors are the next step.

> ⚠️ The ORNL model is an **empirical reference experiment**. It is not validated for KINFRA or any Kerala industrial building, and it is **not** a certified occupational heat-stress assessment. Every model card has `validated_for: []`.

### 3 · Outdoor nowcast

A next-hour outdoor temperature model trained on real NASA POWER or ERA5-Land data, with a persistence baseline. It needs real downloaded weather; see [Training the models](#training-the-models).

### Validation gates and the registry

- **Model cards.** Every trained model gets one, recording data, method, algorithm comparison, baselines, per-scenario errors, provenance, what it is for and what it is **not** for.
- **Promotion.** A model can only be promoted if **every** gate passes; failed models stay visible as *rejected*.
- **Where to see them:** Admin → ML models in the app, or the command line.

---

## Datasets and licences

| Dataset | Used for | In this repo? | Licence / terms |
|---|---|---|---|
| **ORNL multizone office building** (Yoon et al., 2022) | Empirical model | ❌ Download yourself (43 MB) | CC BY 4.0, [figshare](https://doi.org/10.6084/m9.figshare.20520438.v3) |
| **Landsat 9 Collection 2 L2 surface temperature** (31-10-2025, exported via Google Earth Engine) | HeatScan layer | ✅ small GeoTIFF + metadata | USGS Landsat data, no restrictions on use |
| **KINFRA provisional campus outline** (derived from OpenStreetMap) | HeatScan, KINFRA mode | ✅ | © OpenStreetMap contributors, ODbL 1.0 |
| **Open-Meteo** | Live KINFRA weather | Fetched live | CC BY 4.0 |
| **NASA POWER** | Weather history, nowcast | Fetched live | NASA open data |
| ERA5-Land, ASHRAE TCDB II, Bremen | Optional adapters | ❌ | See each provider's terms |
| Sample weather files | Offline demo | ✅ | Illustrative values, clearly labelled SAMPLE |

The raw OpenStreetMap export used to build the campus outline isn't published. It's large and contains contact tags of local businesses. `docs/data-sources/kinfra_provisional.md` explains how to re-export it.

---

## Getting started

### Prerequisites

| | Version | Notes |
|---|---|---|
| **Python** | **3.12** | Use a virtual environment. On macOS, the python.org or Anaconda 3.12 build works (keep the base env untouched). |
| **Node.js** | **20.19+ or 22.12+** | with npm 10+ |
| Optional | `brew install libomp` | macOS only, for XGBoost / LightGBM |
| Optional | Anthropic API key | Claude mode in the Copilot |

### 1 · Clone

```bash
git clone https://github.com/M-Smrithi/HeatShed.git
cd HeatShed
```

### 2 · Backend (macOS and Linux)

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# optional ML extras (on macOS run `brew install libomp` first)
python -m pip install -r requirements-ml.txt

cp .env.example .env          # edit it; never commit .env
uvicorn app.main:app --reload # → http://127.0.0.1:8000
```

The first start creates `backend/heatshed.db`, builds the demo estate and simulates its first days. Database migrations run automatically.

### 3 · Frontend

```bash
cd frontend
npm ci
npm run dev                   # → http://localhost:5173
```

Open **http://localhost:5173** and click **Sign in as demo Admin**.

---

## Configuration

All settings live in `backend/.env`; copy them from `backend/.env.example`.

| Variable | Default | What it does |
|---|---|---|
| `HEATSHED_DEMO_MODE` | `1` | Shows the one-click demo sign-in buttons |
| `HEATSHED_DEMO_ADMIN_PASSWORD` / `HEATSHED_DEMO_MANAGER_PASSWORD` | empty | Demo passwords. If empty, random ones go to `backend/demo_credentials.txt` (git-ignored) |
| `ANTHROPIC_API_KEY` | empty | Enables Claude in the Copilot. It's read **only** by the backend and never sent to the browser |
| `HEATSHED_COPILOT_MODEL` | `claude-sonnet-5-5` | Claude model |
| `HEATSHED_COPILOT_MODE` | `auto` | `offline` forces the rule engine |
| `HEATSHED_WEATHER_MODE` | `live` | `sample` never touches the internet |
| `HEATSHED_WEATHER_AUTOREFRESH` | `1` | Background weather refresh every 30 min |
| `HEATSHED_DB` | `heatshed.db` | SQLite file |
| `HEATSHED_ML_DIR` | `../data/ml` | Datasets, processed tables and trained models |
| `HEATSHED_CORS_ORIGINS` | `http://localhost:5173,…` | Allowed frontend origins |

---

## Training the models

Run these inside `backend/` with the virtual environment active.

```bash
python -m app.ml.cli datasets            # status and the exact raw-data folders
```

**Indoor surrogate** (about 15 s – 1.5 min):

```bash
python -m app.ml.cli train-surrogate
```

**ORNL empirical model:**

```bash
# 1. Download 20520438.zip from https://doi.org/10.6084/m9.figshare.20520438.v3
# 2. Put it in data/ml/raw/ornl/ at the project root (not inside backend/)
mkdir -p ../data/ml/raw/ornl && cp ~/Downloads/20520438.zip ../data/ml/raw/ornl/

python -m app.ml.cli ingest ornl              # ~20 s · pairs 7 scenarios, checks file hashes
python -m app.ml.cli train-indoor ornl all    # weather-only + weather+HVAC (~2–7 min)
```

**Review and promote:**

```bash
python -m app.ml.cli models
python -m app.ml.cli promote <id>             # refused unless every gate passed
```

**Outdoor nowcast** (needs internet): press **HeatForecast → Refresh now** in the app, then:

```bash
python -m app.ml.cli ingest nasa_power
python -m app.ml.cli train-outdoor nasa_power
```

The same actions are available in **Admin → ML models**. Results appear in HeatSense under **ML estimate** and **ORNL reference**. The full method and every number are in [`docs/ml/README.md`](docs/ml/README.md).

---

## IoT: simulator, ESP32 and MQTT

### Simulator (no hardware needed)

1. In the app: **Admin → Devices → Add device**, tick **Test device** and copy the key (`hsk_…`, shown once).
2. Run:
   ```bash
   HEATSHED_URL=http://127.0.0.1:8000 DEVICE_ID=SIM-B12 DEVICE_KEY=hsk_... \
     backend/.venv/bin/python scripts/iot/simulate_device.py 5 --hot
   ```
3. Open **HeatSense → Sensors**. Readings appear labelled **TEST DEVICE**.

### ESP32 (needs hardware)

**Parts:**

| Part | Connection |
|---|---|
| ESP32 dev board | – |
| SHT31 air sensor | I²C: SDA 21, SCL 22 |
| DS18B20 in a black globe | GPIO 4, with a 4.7 kΩ pull-up |
| Second DS18B20 on the roof (optional) | – |
| Buzzer | GPIO 25 |
| RGB LED | GPIO 26 / 27 / 14 |

**Arduino libraries:** Adafruit SHT31, OneWire, DallasTemperature, ArduinoJson.

**Setup:**
1. In `scripts/iot/heatshed_esp32.ino`, set your Wi-Fi details, `HEATSHED_URL` (your computer's LAN IP), `DEVICE_ID` and `DEVICE_KEY`. Never commit real credentials.
2. Start the backend with `uvicorn app.main:app --host 0.0.0.0 --port 8000`, then flash the board.
3. It posts every 60 s. The server's reply sets the LED colour and buzzer.

### MQTT (needs a broker)

```bash
pip install paho-mqtt==2.1.0
python scripts/iot/mqtt_bridge.py
```

Full details are in [`docs/iot/README.md`](docs/iot/README.md).

> The simulator and the ingestion API are covered by automated tests. The ESP32 firmware and MQTT bridge haven't been tested on real hardware or a real broker yet.

---

## Testing

```bash
# backend: 146 tests
cd backend && source .venv/bin/activate && python -m pytest

# frontend: type-check, production build, lint
cd frontend && npx tsc -b && npm run build && npm run lint
```

`FINAL_TEST_REPORT.md` lists every verification of v1.0.0 with a PASS, FAIL or NOT TESTED status. It covers database upgrades, permissions, a 39-step browser run of the full workflow, phone layouts and the ML pipeline.

---

## API documentation

With the backend running, FastAPI serves interactive docs:

- **Swagger UI:** http://127.0.0.1:8000/docs
- **ReDoc:** http://127.0.0.1:8000/redoc
- **Health check:** http://127.0.0.1:8000/api/health

Almost every route needs a bearer token, which you get from `POST /api/auth/login`. Sensor ingestion (`POST /api/iot/readings`) uses the device's `X-Device-Key` header instead.

---

## Running the demo

| Role | Email | Sees |
|---|---|---|
| **Demo Admin** | `admin@heatshed.demo` | Everything, including Scenarios, Settings and Admin |
| **Facility Manager** | `manager@heatshed.demo` | Only buildings B-06, B-08, B-12, B-13, B-14, B-16 |

- Use the **Sign in as…** buttons on the login page (with `HEATSHED_DEMO_MODE=1`). Passwords come from `.env` or `backend/demo_credentials.txt`.
- Press the **compass (Tour)** button for a 12-step guided tour with *do it for me* actions.
- [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) is a 6–8 minute walkthrough with likely questions and answers.
- Use the top bar to **advance the plant clock** (+1 h / +6 h) or **reset** the demo.

---

## Known limitations

These are worth knowing before you judge the numbers:

- **The demo estate is fictional and its indoor values are simulated.** There is no real KINFRA indoor, sensor or productivity data in this project.
- **The surrogate imitates the physics model.** Its low error doesn't show real-world accuracy.
- **The ORNL model comes from one US office building.** It is weakest when HVAC is off and is not validated for Kerala factories.
- **WBGT values are estimates**, not certified occupational measurements. Alert thresholds are demo settings for qualified safety staff to set properly.
- **The KINFRA campus outline is provisional** (from OpenStreetMap), and the exact facility hasn't been confirmed.
- **Landsat's ~100 m pixels** screen the campus; they can't rank individual sheds.
- **Not yet exercised live:** the Claude API, ESP32 hardware and the MQTT broker.
- **Notifications are in-app only.**

## Roadmap

- Install real sensors in a few KINFRA sheds and validate the physics model against them.
- Retrain the empirical model on measured *industrial* data rather than office data.
- Add email and SMS alerting, and multi-site support.
- Use finer satellite data (or drone thermal surveys) for shed-level screening.
- Add a mobile companion app for floor supervisors.

---

## References and acknowledgements

- Yoon, Y., et al. (2022). *Datasets of a multizone office building under different HVAC system operation scenarios.* **Scientific Data**, 9, 775. https://doi.org/10.1038/s41597-022-01858-6 · data: https://doi.org/10.6084/m9.figshare.20520438.v3
- Somanathan, E., Somanathan, R., Sudarshan, A., & Tewari, M. (2021). *The impact of temperature on productivity and labor supply: Evidence from Indian manufacturing.* **Journal of Political Economy**, 129(6). Used for the 2 %/°C productivity assumption, with a 1–3 % sensitivity range.
- U.S. Geological Survey: Landsat Collection 2 Level-2 Science Products.
- © OpenStreetMap contributors (ODbL 1.0).
- Open-Meteo (CC BY 4.0) and the NASA POWER project for weather data.
- Stull, R. (2011). *Wet-bulb temperature from relative humidity and air temperature.* **Journal of Applied Meteorology and Climatology**, 50(11).
- ISO 7243 and ACGIH guidance on WBGT heat-stress assessment, as background for the alert levels (HeatShed is not a certified assessment tool).
- Built with FastAPI, React, Google OR-Tools, scikit-learn, XGBoost, LightGBM, Leaflet and Recharts.

## Licence

No open-source licence has been chosen for this code yet, so all rights are reserved by the author for now. Please get in touch if you'd like to use it. The bundled third-party data keeps its own licence (see [Datasets and licences](#datasets-and-licences)).

---

<div align="center">

Built by **[@M-Smrithi](https://github.com/M-Smrithi)** · HeatShed v1.0.0

</div>
