# HeatShed — Milestone 5 (HeatFix, HeatROI, Budget Optimiser)

The three "Soon" money-and-fix modules are now real, connected features:
**HeatAlert → HeatDiagnose → HeatFix → HeatROI → Budget Optimiser → saved plans** (HeatAction picks these up next).

## What's new
- **HeatFix** (intervention simulator).
  - Pick measures for a building: cool roof, roof insulation, radiant barrier, turbo ventilators, exhaust fans, evaporative coolers, solar canopy or machine hoods.
  - The same thermal model is re-run on the reference hot month, so results never depend on a running demo scenario.
  - You see shift-average WBGT, peak indoor air, shift hours and worker-hours at High or worse, before and after, plus heatwave-day charts with the alert bands.
  - "What each measure contributes": packages are simulated together, so their effects overlap rather than add up.
  - Alternatives replace each other (insulation or radiant barrier; fans or coolers).
  - Spot fans are listed but marked **not modelled**, because WBGT ignores air speed.
  - Evaporative coolers add humidity in the model. In humid Kerala air, WBGT therefore falls much less than air temperature, and the page says so.
- **HeatROI.**
  - Capital cost as a low–central–high range, upkeep, replacements and electricity (solar generation minus fan, cooler and hood use).
  - Productivity gain as a **range** (1 / 2 / 3 % per °C), anchored on Somanathan et al. 2021 (about 2 %/°C). NPV and payback for each case, with a cash-flow chart.
  - **Break-even value of a worker-shift**: "this pays back if one worker-shift is worth more than ₹X".
  - Every assumption is editable on the page; Admins can save them as defaults.
  - The page lists what is not counted, so nothing is counted twice or invented.
- **Budget Optimiser.**
  - Every allowed package of up to 1–3 measures for every building is simulated (about 400 packages at 2 measures), then **OR-Tools CP-SAT** picks at most one per building within the budget.
  - Three goals: worker-hours out of High heat, total NPV, or worst buildings first.
  - Each choice comes with a plain reason, alongside a comparison with a simple ranked list (on the demo estate at ₹20 lakh the optimiser gets about 14 % more) and a curve showing what 25–200 % of the budget buys.
  - Facility Managers can optimise only their own buildings.
- **Saved plans**: save from HeatFix, HeatROI, or "Save all as plans" in the optimiser. Each stores a snapshot of the results and costs, ready for HeatAction.
- **Links between modules**:
  - HeatDiagnose causes have "Test … in HeatFix" buttons.
  - Alerts link to the diagnosis and HeatFix.
  - HeatFix, HeatROI and the optimiser pass packages to each other through the page address.
- **Settings → HeatFix unit costs** (Admin only): change the central cost of any measure; low and high scale with it.

## Database
Migration 4 adds `budget_runs` and `fix_plans`. Your existing database upgrades on start.

## Install
```bash
cd ~/Projects/heatshed
git add -A && git commit -m "Before Milestone 5"
unzip -o ~/Downloads/heatshed_milestone5.zip
cd backend && source .venv/bin/activate
python -m pip show ortools >/dev/null || python -m pip install -r requirements.txt   # ortools 9.15 is already in requirements.txt
python -m pytest            # expect: 84 passed
cd ../frontend && npm run build
```
Then run `uvicorn app.main:app --reload` (backend) and `npm run dev` (frontend) as usual.

## Try it (4 minutes)
1. HeatDiagnose for B-12 → "Test cool roof coating in HeatFix".
2. Add "Wall exhaust fans": shift-average WBGT falls from about 32.9 to 29.1 °C, and worker-hours at High or worse drop by about two thirds.
3. "Costs and payback" → HeatROI. Type 600 into "Value of one worker-shift" and watch the NPV and break-even update.
4. Budget Optimiser → ₹20 lakh → Optimise. Read the reasons, compare with the ranked list, then "Save all as plans".
5. Settings → HeatFix unit costs: change the cool roof cost, re-run the optimiser and see the choice change.

Assumptions and sources: `docs/assumptions/heatfix_roi.md`.
