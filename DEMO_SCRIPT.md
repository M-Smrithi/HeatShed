# HeatShed judge demo (6–8 minutes)

## Before judges arrive
1. Start the backend and frontend, sign in as **demo Admin**, and press **Reset** in the top bar.
2. **ML models**, run once on the laptop (about 8 minutes in total), inside `backend/` with the venv active:
   ```bash
   python -m app.ml.cli ingest ornl            # needs data/ml/raw/ornl/20520438.zip
   python -m app.ml.cli train-indoor ornl all
   python -m app.ml.cli train-surrogate
   python -m app.ml.cli models                 # note the ids of the candidates that passed
   python -m app.ml.cli promote <surrogate id>
   python -m app.ml.cli promote <ornl_hvac id>
   ```
   The weather-only ORNL model fails its gates. That is expected; show it as an honest result.
3. **Optional:**
   - `ANTHROPIC_API_KEY` in `backend/.env`, so the Copilot badge reads **CLAUDE**. Without a key it reads **OFFLINE MODE** and the whole script still works, because the same backend tools run.
   - HeatForecast → **Refresh now**, for live KINFRA weather.
   - A test sensor: `python scripts/iot/simulate_device.py 15 --hot`.

The **Tour** button (compass icon) walks through the module pages with "do it for me" buttons.

## Part 1: one question, the whole workflow (3 minutes)
| # | Where | Do | Say |
|---|---|---|---|
| 1 | Overview | Point at the fictional-estate label. | "Tin-roof sheds in Kerala get dangerously hot. Nobody measures it, so nobody acts. Every number here is labelled: simulated, estimate, measured or real weather." |
| 2 | AI Copilot | Click **Try the full workflow**: *"A heatwave is approaching. I have ₹10 lakh. Find the buildings most likely to be exposed to heat, explain the causes, protect workers and give me the best investment plan."* | "One question. Watch the tool chips: it runs a heatwave what-if on every shed, diagnoses the top three, compares cooling measures, runs the real budget optimiser, drafts work orders and prepares a report. No number is written by the language model; the cards are the backend's own results." |
| 3 | The plan card | Scroll through it: budget, allocated and remaining; three priority sheds with causes and best measures; the portfolio with the optimiser's reasons; worker-protection guidance; report button. | "It funds five sheds for ₹9.75 lakh and explains why a priority shed may get a cheaper measure: the optimiser maximises worker-hours moved out of high heat across the whole budget." |
| 4 | Proposals | Press **Confirm and create** on one row. Click **Estate heat report (PDF)**. | "Nothing is created until I confirm. That is now a work order in HeatAction." |
| 5 | Follow-ups | **Clear** (bin icon), then ask in turn: *Which building is hottest?*, *Why?*, *What would be the best solution?*, *How much would that cost?*, *Can I do it within ₹5 lakh?* | "It keeps the context: same building, same measure, then the same budget question. The chip above the input shows what it is talking about, and access is re-checked on the server every time." |

## Part 2: the evidence behind it (3 minutes)
| # | Where | Do | Say |
|---|---|---|---|
| 6 | HeatDiagnose → HeatFix | B-12, then cool roof + exhaust fans. | "The same physics model re-runs the shed. Effects overlap, so a package is not the sum of its parts." |
| 7 | HeatROI → Budget | Value of a worker-shift **600**; then **₹20 lakh** and **Optimise**. | "Costs and productivity are ranges, and the honest headline is the break-even. OR-Tools beats a ranked list." |
| 8 | HeatAction | Open the work order: **Start**, **Mark complete** (record as installed), **+6 h** ×3, **Verify**. | "Completing it updates the digital twin. The check is purple and says *Simulated · not a site inspection*: it compares two model runs." |
| 9 | Admin → ML models | Open the ORNL weather + HVAC row. | "This is real measured data: a US office building, 777,504 zone-minutes, 7 HVAC scenarios. Chronological split, two zones never seen in training, four algorithms against two baselines. Test error is 1.09 °C against 1.53 for the best baseline. The weather-only model **failed** its gate, and we kept the gate." |
| 10 | HeatSense → ORNL reference | Scenario **FF Cooling**, zone **Room 104**. | "Here is where it is weak: with HVAC off, the building keeps heating over days and the model under-predicts by about 2.5 °C. That is the case most like a shed, and it is exactly why our shed estimates use a physics model and why sensors are the next step." |
| 11 | HeatScan → KINFRA | Landsat layer. | "Real Landsat on the provisional KINFRA outline. One 100 m pixel covers several sheds, so the app says building-level comparison is not reliable." |
| 12 | HeatSense → KINFRA | Live weather; change the roof. | "Real weather driving a shed I describe, labelled hypothetical." |

**Close:** "From a heatwave warning to a costed, confirmed plan in one question, and every number says where it came from."

## Likely questions
- **Is the Copilot really AI?**
  - With a key, Claude chooses the tools (up to 8 model calls, a safety limit) and writes the explanation; the numbers come from tool results.
  - Without a key, the badge says *fixed rules, not AI*, and the same tools run.
- **Is any of this real data?**
  - The estate is fictional and simulated.
  - Real: the Landsat scene, the KINFRA outline (OpenStreetMap, provisional), Open-Meteo and NASA POWER weather, the ORNL measurements, and sensors when connected.
- **Is the ML validated for Kerala?** No.
  - The surrogate copies our physics model; a low error proves only that.
  - The ORNL model is trained on a US office building and is a reference experiment. `validated_for` is empty on every card.
- **Why trust 2 %/°C?** It comes from Somanathan et al. (2021, *JPE*). We show 1–3 % and the break-even.
- **Safety standard?** The thresholds are demo settings. A competent person sets them from ISO 7243 or ACGIH. HeatShed supports safety staff; it does not replace them.
