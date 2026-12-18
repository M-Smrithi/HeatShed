# HeatShed integration report: Milestones 1–9 → v1.0.0

Date: 18-12-2026 (IST). Deliverable: `HeatShed_Final_M1-M9.zip`, the complete project, not an overlay.

## 1. Inputs inspected
| Input | Files | SHA-256 (first 12) | Result |
|---|---|---|---|
| `heatshed_milestone1.zip` (attached) | 49 | 6bc4e68ab12b | Intact; identical to the delivered M1 |
| `heatshed_milestone2.zip` (local copy) | – | – | Intact; not attached this time, local delivered copy used |
| `heatshed_milestone3.zip` (attached) | 71 | 5ea193fe17f3 | Intact; identical to the delivered M3 |
| `heatshed_milestone4.zip` (attached) | 52 | 6dc6162b2ccd | Intact; identical to the delivered M4 |
| `heatshed_milestone5.zip` (local copy) | – | – | Intact; not attached, local delivered copy used |
| `heatshed_milestones6-9.zip` (attached) | 66 | a5dc331e58f1 | Intact; identical to the delivered M6–9 |
| `heatshed_final_pass.zip` (local copy) | 30 | – | The improvement pass delivered on 16-12-2026 (ORNL, Copilot); included |
| Working project tree (M1–M9 + final pass) | 171 | – | Reference tree for the merge |

**About the repository.** This session is not linked to your Mac, so it could not open `~/Projects/heatshed` directly. Integration used the project tree in this workspace, which holds every milestone as delivered, and was cross-checked against the archives:
- **Rebuild check.** All milestone archives were extracted in order (M1 → M2 → M3 → M4 → M5 → M6–9 → final pass) into an empty folder and compared file by file with the working tree.
- **Result.** Every archived file matched the working tree **byte for byte**: 0 conflicts, 0 missing files. The milestones were incremental; each newer archive replaced files of the same name with a superset of their functionality, so no file needed a manual merge.
- **Files only in the working tree.** These are the base files the archives never carried:
  - `frontend/package.json`, `package-lock.json`, `tsconfig*.json`, `.oxlintrc.json`, `.gitignore`;
  - `public/` icons;
  - `backend/requirements.txt`.

  They are included.
- **Local or generated files, excluded:** `backend/heatshed.db`, `backend/demo_credentials.txt`, `data/processed/…png`.
- **Old test folder, excluded:** a stale `frontend_m3/` folder from M3 build testing in another local copy.

## 2. Backup and data protection
- **Git checkpoints in the workspace project** (no history was rewritten):

  | Commit | State |
  |---|---|
  | `84d3582` | M1–M9 as delivered |
  | `ad71d1a` | Final pass |
  | `5dfe06c` | Release candidate 1 |
  | `97a7695` | Integration fixes |
  | `5565eea` | Final fixes (this report is added on top) |

- **Full copy of the project before any change:** `/home/claude/hs_backup_m9`.
- **The zip is built with `git archive` from tracked files only:**
  - no `.git/`, `.venv/`, `node_modules/`, caches or `dist/`;
  - no database;
  - no `.env` and no `demo_credentials.txt`.
- **Secret scan:** no `sk-ant-…` keys, no device keys (`hsk_…`), no passwords. The demo passwords used in testing were passed as environment variables, never written into files.
- **Not modified:**
  - raw data (`data/raw/landsat/*.tif`, outlines, samples);
  - your `.env` (only `.env.example` ships).

## 3. Merge decisions
| Topic | Decision | Why |
|---|---|---|
| Overlapping files across milestones | Newest version kept | Each later milestone extended the earlier file (verified by tests for all milestones) |
| `README.md` | Rewritten as one complete guide (20 sections) | The M6–9 README assumed earlier context |
| Root `.gitignore` | **Added** | None existed at project root; it protects `.env`, `*.db`, credentials, venv, node_modules and generated ML data. `frontend/.gitignore` and `data/ml/.gitignore` are kept |
| `pages/Planned.tsx`, Vite starter images | **Removed** (unused) | The M3 "coming soon" placeholder had no route left; dead files only |
| `data/geo/kinfra_thumba_osm.geojson` (9.6 MB, your upload) | **Included** | `scripts/build_kinfra_provisional.py` needs it to rebuild the outline. OpenStreetMap data, ODbL attribution in `docs/data-sources/kinfra_provisional.md` |
| ORNL archive `20520438.zip` (43 MB) | **Not included** | Public CC BY 4.0 download; how to obtain and place it is in README §14 |
| Trained models, processed ML tables | **Not included** | Rebuilt in about 2–8 minutes with the CLI; results are reproducible with fixed seeds |
| `backend/.env.example` | Duplicate `ANTHROPIC_API_KEY` entry merged into one Copilot block | Avoids confusion |

## 4. Integration fixes made during testing
| Issue found | Fix |
|---|---|
| HeatAlert overflowed sideways on phones (418 px on a 390 px screen) | Layout grids had no column template below their breakpoint; added `grid-cols-1` to all 21 page-level grids (same pattern as the M5 HeatFix fix). Rechecked 20 pages × 2 roles on iPhone 13: no overflow |
| Colour names leaked into text ("−1.3 below orange", "Escalate unacknowledged red", "Orange threshold") | Changed to the level names Normal / Caution / Elevated / Severe |
| Dates shown as ISO (`2026-03-17`, `…T06:00`) in about 40 places | Central helpers in `lib/format.ts`. Plant dates are `DD-MM-YYYY` and plant times `DD-MM-YYYY HH:MM`; real-world times are `DD-MM-YYYY HH:MM IST` (Asia/Kolkata). PDF reports and the work-order timeline note use the same format. CSV and API keep ISO 8601 for machines |
| Numbers grouped with the browser locale in a few places | `en-IN` grouping everywhere (floor areas, row counts) |
| 3 lint `jsx-key` warnings | Keys added (they were harmless, but now clean) |

## 5. Database migrations
- **Schema.** The base schema is created on first start; migrations 2–6 follow, recorded in `schema_version` (see README §10). New in M6–M9:
  - **5:** `buildings.retrofits`, `actions`, `action_events`, `action_comments`, `copilot_log`;
  - **6:** `devices`, `sensor_readings` (unique per device and timestamp), `sensor_rejects`, `ml_models`.
- **Upgrade test.** A real **M5 database** was created by the M1–M5 code with user activity (a new manager account, a saved plan, an acknowledged alert, 285 alerts, 11,520 readings), then opened by the final app:
  - schema went from 2,3,4 to 2,3,4,5,6;
  - every original row was preserved (checked column by column);
  - 0 foreign-key violations; integrity "ok";
  - the M5 user can still sign in;
  - a work order was created from the M5 plan.
- **Repeatability.** After about ten app and CLI starts on one database, each migration was recorded exactly once.
- **Bug fixed in the final pass (existing since M8).** Running the ML CLI on a fresh database before the app's first start could lose the model registry. Fixed, with a regression test, and re-verified here: CLI-trained models were still present after the app started.

## 6. Dependencies
| File | Change |
|---|---|
| `backend/requirements.txt` | None in this integration. M6–M9 added `reportlab==5.1.3` and `anthropic==2.20.0` (already pinned); `httpx`, `ortools`, `rasterio` came from M4–M5 |
| `backend/requirements-ml.txt` | Optional (M8): `xgboost==3.4.1`, `lightgbm==4.7.0`; macOS needs `brew install libomp` |
| `frontend/package.json` / lockfile | None in this integration. React 19.3, Vite 8.4, TypeScript 5.9, Tailwind 4.3, Recharts 3.11, Leaflet 1.9 |
| IoT bridge only | `paho-mqtt==2.1.0` (documented, not required by the app) |

**Runtimes:** Python 3.12, Node 20.19+ / 22.12+. No packages were upgraded.

## 7. Test and build results (summary)
See `FINAL_TEST_REPORT.md` for every check with PASS / FAIL / NOT TESTED.
- **Backend:** **146 collected, 146 passed, 0 failed.** This was run on a fresh extraction of the final zip with a new venv from `requirements.txt` (Python 3.12.3).
- **Frontend:** `npm ci` OK. `tsc -b` OK. `npm run build` OK (main bundle 491 kB, 153 kB gzipped). `npm run lint`: 0 errors, 30 style warnings.
- **End to end:** **39 of 39 steps passed** in a real browser against the extracted project:
  - the full HeatScan → … → Reports workflow;
  - the Copilot;
  - IoT with the simulator;
  - ML;
  - the tour;
  - mobile layout and permissions.
- **ML pipeline (real ORNL archive):**
  - ingested 777,504 rows;
  - **weather + HVAC model passed** every gate (test MAE 1.091 °C, against 1.525 °C for the baseline);
  - **weather-only model failed** its gate, and its promotion was refused;
  - **surrogate passed** (0.141 °C).

## 8. Known issues
- **Not reachable from the build environment** (no internet), so not exercised live: Claude API, Open-Meteo, NASA POWER and map tiles. Their failure paths are tested and shown honestly.
- **Lint:** 30 non-blocking React style warnings (`set-state-in-effect`, `only-export-components`) remain from earlier milestones.
- **First-run pytest warnings:** the first test run in a new venv shows 2 `DeprecationWarning`s from OR-Tools 9.15 (`ortools/sat/python/cp_model.py`, "Bitwise inversion '~' on bool"). Python raises them once while compiling that third-party file; later runs show none. They are harmless and are not from HeatShed code.
- **Map tiles:** in-app maps show outlines without the OpenStreetMap background when offline.

## 9. Features that need external hardware, credentials or data
| Feature | Needs | Without it |
|---|---|---|
| Claude Copilot | `ANTHROPIC_API_KEY` | Labelled OFFLINE MODE with the same 18 tools (tested) |
| Live KINFRA weather, NASA POWER history | Internet | Failure shown; labelled sample only on request (tested) |
| Map background | Internet (OpenStreetMap tiles) | Outlines and data still drawn |
| Real sensor readings | ESP32 + SHT31 + DS18B20, or another HTTP client | Simulator as a TEST DEVICE (tested) |
| MQTT ingestion | MQTT broker + `paho-mqtt` | HTTP ingestion (tested) |
| ORNL empirical model | `20520438.zip` in `data/ml/raw/ornl/` | Other models still work |
| Outdoor nowcast model | Real NASA POWER or ERA5-Land data | The training command stops with a clear error (tested) |
| XGBoost / LightGBM | `requirements-ml.txt` (+ libomp on macOS) | RF and HGB still train; skipped algorithms are recorded (tested) |
