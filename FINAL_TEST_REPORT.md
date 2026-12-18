# HeatShed v1.0.0: final test report

Every check below was actually executed unless it is marked **NOT TESTED**.

**Environment:**
- Linux x86-64, Python 3.12.3 in a new venv created from the delivered `requirements.txt` (and `requirements-ml.txt`).
- Node 22.23.5, npm 10.9.9.
- Chromium (Playwright) for the browser checks.

**What was tested.** Everything ran on the project **extracted from `HeatShed_Final_M1-M9.zip`** into an empty folder, not on the development copy.

**Network.** The build environment has no general internet access, so external services could not be reached. Those checks are marked accordingly.

## 1. Packaging
| Check | Status | Evidence |
|---|---|---|
| Zip integrity (`testzip`) | PASS | No bad entries |
| Contents list | PASS | 168 files, 11.3 MB uncompressed, 1.2 MB zipped (README section 6 lists the layout) |
| Extract into a clean directory | PASS | All tracked source, docs, tests, scripts and data present |
| No secrets or local state in the zip | PASS | No `.env`, `*.db`, `demo_credentials.txt`, `.venv`, `node_modules`, `.git`; no API or device keys found by pattern scan |
| `.env.example`, `.gitignore`, `package-lock.json` included | PASS | |
| Install instructions match the contents | PASS | README §8 commands were run as written on the extracted copy |

## 2. Installation and build
| Check | Status | Evidence |
|---|---|---|
| `pip install -r requirements.txt` (fresh venv, Python 3.12) | PASS | Installed; `pip check`: no broken requirements |
| `pip install -r requirements-ml.txt` | PASS | XGBoost 3.4.1, LightGBM 4.7.0 |
| `npm ci` | PASS | 95 packages from the lockfile |
| TypeScript `tsc -b` | PASS | 0 errors |
| `npm run build` | PASS | Main bundle 491 kB (153 kB gzip); pages lazy-loaded |
| `npm run lint` (oxlint) | PASS (warnings) | 0 errors, 30 React style warnings |
| Frontend unit tests | NOT TESTED | The project has no frontend unit-test suite; the frontend is covered by the end-to-end run below |
| macOS Apple Silicon install | NOT TESTED | No Mac here. Every pinned package has a cp312 macOS arm64 wheel. M1–M9 were installed on your Mac earlier with the same pins |

## 3. Backend tests (pytest)
| Check | Status | Evidence |
|---|---|---|
| Discovered tests | — | **146** (the M6–9 notes said 125; the final pass added 21) |
| Full suite on the clean install | **PASS: 146 passed, 0 failed, 0 skipped** | About 2 minutes, run three times. The first run in a brand-new venv shows **2 warnings**: a third-party `DeprecationWarning` ("Bitwise inversion '~' on bool") that Python raises once when it first compiles `ortools/sat/python/cp_model.py` (OR-Tools 9.15). It is not HeatShed code, and later runs show 0 warnings |
| M1–M5 tests (stages 1–6, M3, M4, M5) | PASS | 84 tests within the 146 |
| M6 actions / Copilot / reports, M7 IoT, M8 ML | PASS | 5 + 19 + 4 + 9 + 6 |
| Final-pass ORNL + Copilot tests | PASS | 10 + 9 |

## 4. Database
| Check | Status | Evidence |
|---|---|---|
| Fresh database created and seeded | PASS | 16 buildings, schema 2–6 |
| **Upgrade of a real M5 database** (made by the M1–M5 code with user data) | PASS | Schema 2,3,4 → 2,3,4,5,6; all rows of users, buildings, alerts (285), readings (11,520), plans and audit log preserved column by column; integrity ok; 0 FK violations |
| M5 user signs in after the upgrade; M5 plan → work order | PASS | |
| Migrations are repeatable | PASS | About 10 starts (CLI + app) on one DB: each version recorded once |
| ML registry survives the app's first start after CLI use | PASS | Regression for the M8 bug |

## 5. API and permissions
| Check | Status | Evidence |
|---|---|---|
| All 58 GET routes called as Admin and as Facility Manager | PASS | 0 server errors (5xx); 404s only for ids that did not exist |
| Admin-only routes refuse the Facility Manager | PASS | Users, activity log, audit CSV, ML training and ingest, device registration → 403 |
| Manager limited to assigned buildings | PASS | Other building → 403; devices list scoped to own buildings + KINFRA; device key hashes never returned |
| Authentication (login, session, logout, roles) | PASS | pytest (M3) + browser |
| New M6–M8 endpoints | PASS | pytest for each router + end-to-end run |

## 6. End-to-end workflow in a real browser (39 steps, all PASS)
| Step | Status |
|---|---|
| Sign in (demo Admin); Overview | PASS |
| HeatScan KINFRA with Landsat evidence and provisional label | PASS |
| HeatSense simulated chart (B-12) | PASS |
| Plant clock advanced; HeatAlert acknowledge in the UI | PASS |
| HeatDiagnose B-12 | PASS |
| HeatFix simulation; Save plan | PASS |
| HeatROI | PASS |
| Budget optimiser | PASS |
| Saved plan → "Create work order" → work order created | PASS |
| Work order Start → Mark complete with "record as installed" (digital twin re-run) | PASS |
| Simulated verification check (needs ≥ 18 shift hours; correctly blocked at 9 h, passed at 18 h) | PASS |
| Verification labelled "Simulated · not a site inspection"; Admin Verify | PASS |
| Reports: estate PDF, building PDF, CSV export downloaded | PASS |
| Copilot shows OFFLINE MODE (no key) | PASS |
| Copilot one-question heatwave plan (16 tool steps, plan card) | PASS |
| Copilot proposal creates a work order only after Confirm (1 → 2) | PASS |
| IoT: test device registered (key shown once); simulator sent readings | PASS |
| HeatSense Sensors tab shows TEST DEVICE readings; Admin → Devices health | PASS |
| KINFRA live weather: failure shown honestly, no silent sample | PASS |
| KINFRA HeatSense: hypothetical / unavailable labels | PASS |
| Guided judge tour: all 12 steps reachable | PASS |
| ML registry after CLI training; Admin → ML shows promoted and rejected | PASS |
| HeatSense "ML estimate" tab; "ORNL reference" tab ("not KINFRA") | PASS |
| iPhone 13 as Facility Manager: no sideways overflow | PASS |
| Facility Manager cannot open Admin (UI) and is blocked by the API | PASS |
| No browser page errors or app console errors | PASS |

**Mobile layout sweep:** 20 pages × 2 roles on iPhone 13 → **PASS**. Before the integration fix, HeatAlert overflowed (418 px); it was fixed and rechecked.

## 7. ML pipeline (real ORNL archive, clean install)
| Check | Status | Evidence |
|---|---|---|
| `ingest ornl` | PASS | 7 pairs, 64,792 joined minutes, 777,504 long rows, 51,840 15-min rows; all 14 files match the reference hashes |
| ORNL weather-only model | PASS (gate correctly **failed**) | Test MAE 1.456 vs baseline 1.525 (only 4.5 % better, needs 10 %). Promotion refused |
| ORNL weather + HVAC model | PASS | XGBoost, test MAE 1.091 °C, RMSE 1.622, zone hold-out 1.242; all gates passed; promoted |
| Indoor surrogate | PASS | LightGBM, test MAE 0.141 °C vs 0.873 baseline; unseen sheds 0.884; promoted |
| RF / HGB / XGBoost / LightGBM all compared | PASS | Listed in each model card |
| Outdoor nowcast training | NOT TESTED (data) | Needs real NASA POWER / ERA5-Land data; the CLI correctly stops with "nasa_power has not been ingested" |
| Other adapters (NASA POWER, ERA5-Land, Landsat, Bremen, ASHRAE) | PASS (pytest) | Parsing, manifests, compound-key de-duplication, sample-data refusal |

## 8. External services and hardware
| Check | Status | Reason |
|---|---|---|
| Claude API live call | NOT TESTED | No API key or internet here. The tool loop is tested with a fake Claude client (pytest), and fallback to offline mode is tested |
| Open-Meteo / NASA POWER live fetch | NOT TESTED (live) | No internet. The failure path ran and was shown honestly |
| OpenStreetMap map tiles | NOT TESTED | No internet. Maps render outlines without the background |
| ESP32 firmware | NOT TESTED | No hardware or Arduino toolchain here; the sketch was not compiled |
| MQTT bridge | NOT TESTED | No broker. The script compiles (`py_compile`) |
| IoT simulator | PASS | Real HTTP readings into the running app |
| Voice input (speech to text) | NOT TESTED | Needs a microphone. The unsupported-browser message and the typed fallback were browser-tested in the 16-12-2026 pass (code unchanged since) |
