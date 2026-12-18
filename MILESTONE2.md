# HeatShed — Milestone 2 (frontend: design system + first five modules)

Working pages: **Overview, HeatScan, HeatSense, HeatAlert, HeatDiagnose, Settings**.
HeatFix, HeatROI, Budget Optimiser, AI Copilot and HeatAction are in the menu marked "Soon";
their pages say plainly that they are not built yet.

## 1. Save your current work first (project root)
```bash
cd ~/Projects/heatshed
git add -A && git commit -m "Milestone 1 backend"
```

## 2. Unzip (this milestone REPLACES some files on purpose)
```bash
cd ~/Projects/heatshed
unzip -o ~/Downloads/heatshed_milestone2.zip
```
Files replaced: the Vite template's `frontend/index.html`, `frontend/vite.config.ts`,
`frontend/src/main.tsx`, `frontend/src/App.tsx`, `frontend/src/index.css`, and 4 backend files
(`app/main.py`, `app/api/buildings.py`, `app/services/heatalert.py`, `tests/test_stage2_estate.py`).
New: `frontend/src/{lib,components,pages}/`, `frontend/public/heatshed.svg`, `backend/app/api/geo.py`.
Optional clean-up: `rm frontend/src/App.css` (no longer used).

## 3. One new frontend package (icons)
```bash
cd ~/Projects/heatshed/frontend
npm install lucide-react@1.91.0
npm run build
```
Expect: `✓ built in …` with no errors.

## 4. Check the backend still passes (backend folder, venv active)
```bash
cd ~/Projects/heatshed/backend
source .venv/bin/activate
python -m app.seed
python -m pytest
```
Expect: `27 passed`

## 5. Run both (two Terminal tabs)
Tab 1 — backend:
```bash
cd ~/Projects/heatshed/backend && source .venv/bin/activate
uvicorn app.main:app --reload
```
Tab 2 — frontend:
```bash
cd ~/Projects/heatshed/frontend
npm run dev
```
Open http://localhost:5173. The frontend forwards `/api` calls to port 8000 (see vite.config.ts).

## 6. What to try
1. Overview at 06:00 on 17 Mar: everything green. Press ▶ (1 simulated hour every 1.4 s) and
   watch buildings turn yellow → orange → red as the afternoon heats up.
2. Click a building on the map; it becomes the selected building on every page.
3. HeatScan → filter by roof type; switch "Modelled heat (today)" / "Risk level now";
   switch to "KINFRA Thumba (provisional)" to see the campus outline and candidate buildings
   (needs internet for map tiles).
4. HeatSense → indoor vs outdoor, WBGT estimate with alert bands, roof and humidity.
5. HeatAlert → open an alert, read why it fired, acknowledge it with your name.
6. HeatDiagnose → B-12 shows roof, machines and ventilation as likely causes, with evidence.
7. Settings → change a threshold; alert history rebuilds. Reset with ↺ in the top bar.

## Design system
Colours, layout and rules: `docs/design/design-system.md`. Tokens live in
`frontend/src/index.css` (`@theme`). Every number carries a data-status chip
(Synthetic, Simulated, Estimate, OpenStreetMap, Provisional).
