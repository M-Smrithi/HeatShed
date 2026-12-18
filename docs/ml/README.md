# HeatShed ML pipeline

## Three separate experiments
They are never merged into one model.

| Model (registry name) | Learns from | Target | What it is | What it is not |
|---|---|---|---|---|
| `indoor_surrogate` | HeatShed physics-model output for 48 randomised sheds. Weather inputs: the generated synthetic month, plus real NASA POWER / ERA5-Land weather if ingested | Physics-model indoor air and WBGT estimate | A fast emulator of the thermal model (labelled **ML ESTIMATE**) | A model of measured buildings. A low error here only means it copies the physics model well. |
| `indoor_empirical_ornl` / `indoor_empirical_ornl_hvac` | **Measured** ORNL office-building data (Tennessee, USA), 7 HVAC scenarios × 12 zones | Measured 15-min indoor air temperature | Reference experiment on real measurements | Industrial, Kerala or KINFRA data. Not a WBGT or heat-stress model. |
| `outdoor_nowcast` | Real NASA POWER or ERA5-Land hourly data (never sample data) | Next-hour outdoor air temperature | Location-specific nowcast | An indoor model |

Every model card has `validated_for: []`, a `not_for` list and the data class.

## ORNL empirical experiment

### Dataset
- Yoon, Y., et al. (2022). *Datasets of a multizone office building under different HVAC system operation scenarios.* Scientific Data 9, 775. https://doi.org/10.1038/s41597-022-01858-6
- Files: https://doi.org/10.6084/m9.figshare.20520438.v3 (`20520438.zip`, licence CC BY 4.0).
- Put the zip, or its extracted CSVs, in **`data/ml/raw/ornl/`** at the project root (not `backend/data/...`). `python -m app.ml.cli datasets` prints the exact folder. The adapter reads the zip directly, and raw files are never modified.

### Ingestion: `app/ml/ornl.py`
1. **Pairing.** Pairs `Building_<scenario>.csv` with `Weather_<scenario>.csv` by suffix (all 7 found). The two `*_Information.csv` files are metadata and are excluded.
2. **Units row.** Skips the second row (`Unit, Deg C, %, …`).
3. **Timestamps.** Parses `TIMESTAMP` as `%m/%d/%Y %H:%M` and converts all channels to numbers.
4. **Join.** Inner join of building and weather on timestamp. Joined rows per scenario:

   | Base_Cooling | Base_Heating | FF_Cooling | FF_Heating | Pre_Heating | SB_Cooling | SB_Heating |
   |---|---|---|---|---|---|---|
   | 10,080 | 10,078 | 8,639 | 8,635 | 7,200 | 11,520 | 8,640 |

   That is **64,792** joined minutes in total. Gaps over 1 minute are rare (at most 4 per scenario; the largest is 3 minutes).
5. **Long form.** Reshaped to one row per `scenario_id + zone_id + timestamp`: **777,504 rows**, 12 zones (10 rooms and 2 stairwells).
   - De-duplication uses that compound key: 0 rows removed. Zones share timestamps legitimately.
   - A duplicate timestamp inside one wide file would be a true duplicate; none were found.
6. **Fields kept.** Only fields that exist in the files:
   - Indoor temperature and humidity.
   - Outdoor temperature and humidity, pressure, direct / diffuse / global solar radiation, wind speed and direction.
   - RTU supply temperature, humidity, airflow and energy.
   - Per-zone VAV supply temperature, airflow and energy. Stairwells have no VAV box, so these stay missing there.
7. **Solar.** Small negative night-time pyranometer values are clipped to 0. Per-minute counts:

   | Global | Diffuse | Direct |
   |---|---|---|
   | 29,596 | 5,043 | 5,385 |

8. **Integrity.** Each file is checked against the SHA-256 of the reference copy:
   - All 14 matched, so the data is labelled **REAL MEASURED DATA**.
   - Different files are labelled **UNVERIFIED** and can never pass the real-data gate.
   - The hashes come from the supplied archive; they were not checked online against figshare.
9. **Outputs:**
   - `ornl_long_1min.csv.gz`
   - `ornl_15min.csv`
   - `ornl.manifest.json` (hashes, row counts, gaps, missing values, date ranges)

### Time resolution
- **Resampling.** The 1-minute data is resampled to **15-minute bins** per scenario and zone: 51,840 rows.
  - Temperatures, humidity, solar, wind, pressure and airflow use the mean; wind direction uses a circular mean.
  - Energy (Wh) is summed.
  - A bin needs at least 10 valid minutes, otherwise it stays missing. Nothing is interpolated.
- **Why 15 minutes.** 1-minute sensor noise carries little information about building response. 15 minutes keeps the diurnal and HVAC dynamics, matches typical BMS/IoT logging, and gives about 670 steps per scenario. Hourly data would leave about 170.
- **Lag features use time, not rows.** "1 h ago" is a shift of 4 bins on a regular 15-minute index. Rolling means use time windows (6 h, 24 h, 72 h). Everything looks backward only; a test checks that changing future weather leaves past features unchanged.

### Task and features
- **Task.** A **nowcast** of the current 15-minute mean indoor air temperature of a zone. It is **not a forecast**, and it uses **no past indoor readings**.
- **`weather` configuration:**
  - Outdoor temperature, humidity, solar (global, direct, diffuse), wind, pressure.
  - Temperature lags (1, 3, 6 h), rolling means (6, 24, 72 h) and solar means (3 h, 72 h).
  - Hour and day of week.
  - Floor, stairwell flag, zone number.
  - HVAC mode (Base / FF / SB / Pre) and season.
- **`weather_hvac` configuration:** everything above, plus measured RTU supply temperature, airflow and energy, and the zone's VAV supply temperature, airflow and energy. This needs BMS data.
- **Excluded as leakage:**
  - Return-air temperature and humidity (mixed room air, i.e. a blend of the target).
  - Indoor humidity (same sensor as the target).

### Validation
- **Chronological split per scenario.** Each scenario is a separate one-week experiment, so each is split along its own time axis:
  - first 60 % → train, next 20 % → validation, last 20 % → test;
  - a **6-hour embargo** at the start of validation and of test.
- **Zone hold-out.** `Room_104` and `Room_205` (one per floor) are never used for training, and are evaluated on the test period.
  - **Caveat:** all zones are in one building, so a held-out zone is **not** a held-out building.
- **Leave-one-scenario-out.** A stress test, not a gate: train on six weeks, test on the unseen seventh.
- **Leakage checks** (all passed):
  - time order within every scenario;
  - no (scenario, zone, timestamp) in both train and test;
  - hold-out zones absent from training;
  - no target-derived features.
- **Algorithms.** Random Forest, HistGradientBoosting, XGBoost and LightGBM. The winner is chosen on **validation** MAE only.
- **Baselines.** The gate uses the stronger of these two:
  - the mean of the same zone and scenario in the training period;
  - ridge regression on outdoor temperature, its 6 h / 24 h means, solar, hour, zone and HVAC mode.
- **Gates** (fixed before the first run and not changed):
  - real verified data;
  - all leakage checks;
  - test MAE ≤ 1.5 °C;
  - zone hold-out MAE ≤ 2.0 °C;
  - at least 10 % better than the stronger baseline.

### Results (clean install: Python 3.12, scikit-learn 1.10, XGBoost 3.4.1, LightGBM 4.7.0, on the supplied archive)
Train / validation / test / hold-out rows: 25,900 / 6,940 / 7,000 / 1,400.

| | Weather only | Weather + HVAC |
|---|---|---|
| Algorithm chosen (validation MAE) | LightGBM (0.733) | XGBoost (0.673) |
| Validation MAE: RF / HGB / XGB / LGBM | 0.764 / 0.801 / 0.765 / 0.733 | 0.695 / 1.014 / 0.673 / 0.734 |
| Test MAE: RF / HGB / XGB / LGBM | 1.274 / 1.455 / 1.506 / 1.456 | 1.064 / 1.513 / 1.091 / 1.250 |
| **Test MAE / RMSE / bias / P95** (chosen model) | 1.456 / 2.015 / +0.50 / 4.55 °C | **1.091 / 1.622 / +0.11 / 3.25 °C** |
| Baseline: zone × scenario mean | 1.525 | 1.525 |
| Baseline: ridge regression | 3.363 | 3.363 |
| Zone hold-out MAE | 1.489 | 1.242 |
| Cooling / heating MAE | 1.43 / 1.48 | 1.29 / 0.91 |
| Gates | **failed** (only 4.5 % better than baseline) | **all passed**, promoted |

By scenario, chosen weather + HVAC model:

| Scenario | Test MAE | Bias | Zone hold-out MAE | Unseen-scenario MAE |
|---|---|---|---|---|
| Base_Cooling | 0.37 | +0.21 | 0.31 | 1.16 |
| Base_Heating | 0.33 | +0.02 | 0.22 | 1.32 |
| FF_Cooling (HVAC off) | 2.57 | −2.57 | 2.54 | 6.68 |
| FF_Heating (HVAC off) | 2.30 | +2.08 | 2.82 | 10.54 |
| Pre_Heating | 0.81 | −0.74 | 1.13 | 1.32 |
| SB_Cooling | 1.17 | +1.15 | 1.08 | 3.53 |
| SB_Heating | 0.31 | +0.01 | 1.04 | 1.62 |

### What the results mean
- **HVAC-controlled weeks** are predicted well (0.3–0.8 °C): setpoints dominate, and HVAC data tells the model what the system is doing.
- **Weather alone barely beats "same zone, same week" averages.** In a conditioned office, weather explains little of indoor temperature.
- **Free-floating weeks (HVAC off)** are under-predicted by 2–2.6 °C in cooling.
  - The building keeps heating over several days, and a one-week experiment gives too little history to learn that.
  - This is the case most like an unconditioned shed, and it is exactly where the empirical model is weakest. That is why HeatShed's shed estimates come from a physics model, and why on-site sensors are the next step.
- **Unseen HVAC modes fail badly** (up to 10.5 °C). The model cannot extrapolate to an operating mode it has not seen.

### Feature history, disclosed
- **Iteration 1** had no 72-hour terms. Results:
  - weather-only test MAE 1.511, rejected;
  - weather + HVAC 1.141 (zone hold-out 1.008), passed.
- After inspecting the iteration-1 test results, iteration 2 added 72-hour outdoor temperature and solar means (a thermal-mass memory). **This means the test period had been seen once before the final model was chosen.**
- The gates were not changed. Weather + HVAC improved on test (1.091) but got worse on the held-out zones (1.242). The winner was chosen by the pre-set rule: validation MAE (0.673 vs 0.718).

## Indoor surrogate (retrained in this pass)
- **Provenance.** Targets are physics-model output. Weather inputs are listed separately in the card: generated synthetic month vs real ingested weather. Here only the generated month was available.
- **Validation MAE** (LightGBM chosen):

  | RF | HGB | XGB | LGBM |
  |---|---|---|---|
  | 0.223 | 0.182 | 0.170 | 0.167 |

- **Test MAE:** 0.141 °C (air) and 0.176 °C (WBGT), against 0.873 °C for the baseline.
- **Unseen sheds:** 0.884 °C (air) and 0.565 °C (WBGT).
- The gate formerly called "trained on non-sample data" now reads "No sample/fixture weather files used (inputs may still be generated weather; targets are physics-model output)".

## Outdoor nowcast
Not trained in this environment: no real NASA POWER or ERA5-Land file was available, and the environment cannot download one. To train it on your laptop:
```bash
# HeatForecast → Refresh now (Admin) saves NASA POWER data, or put the JSON/CSV in data/ml/raw/nasa_power/ or data/ml/raw/era5_land/
python -m app.ml.cli ingest nasa_power
python -m app.ml.cli train-outdoor nasa_power
```

## Other datasets
- **Landsat** surface temperature is outdoor context only, never a training target.
- **ASHRAE Thermal Comfort Database II** is survey data (cross-sectional), not a time series.
- **Bremen** uses the generic adapter, which keeps zone and site IDs. The generic empirical trainer refuses multi-zone data that would need a dedicated adapter.
- **Row lags.** Generic trainers put data on a regular hourly grid first, so row lags always mean hours and never jump across gaps.

## Commands (inside `backend/`, venv active)
```bash
python -m app.ml.cli datasets                 # what is there, the exact raw folders
python -m app.ml.cli ingest ornl              # ~25 s
python -m app.ml.cli train-indoor ornl        # weather-only model
python -m app.ml.cli train-indoor ornl hvac   # weather + HVAC model
python -m app.ml.cli train-indoor ornl all    # both (~5–7 min with the leave-one-scenario-out stress test)
python -m app.ml.cli train-surrogate          # ~1.5 min
python -m app.ml.cli models
python -m app.ml.cli promote <id>             # refused unless every gate passed
```
The same actions are in **Admin → ML models**, which offers:
- train buttons for all experiments;
- a version comparison per model;
- full model cards (gates, algorithm comparison, baselines, per-scenario errors, leakage checks, provenance);
- promote and retire.

HeatSense → **ORNL reference** shows measured vs predicted for any scenario and zone. It is labelled "not this building and not KINFRA".
