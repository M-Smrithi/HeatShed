# HeatShed — Milestone 3 (sign-in, roles, Admin workspace)

## What's new
- **Sign-in:** email and password with secure storage (scrypt hashes, never the password itself).
  Sessions expire after 8 hours or when the tab closes; signing out ends the session on the server.
  "Forgot password?" says honestly that email reset isn't set up (an Admin resets passwords).
- **Demo mode:** "Sign in as demo Admin / Facility Manager" buttons on the login page.
- **Two roles, enforced by the backend:**
  - Admin: everything, including users, buildings, alert thresholds, plant clock and activity log.
  - Facility Manager: only assigned buildings (demo: B-06, B-08, B-12, B-13, B-14, B-16);
    can view readings, diagnoses and their alerts, and acknowledge their alerts; can't control
    the clock, change thresholds or open Admin.
- **Admin workspace:** users (add, change role, deactivate with confirmation, reset password,
  assign buildings), buildings (edit or add; physical changes re-run the thermal model),
  activity log (search and filter), system status (backend, database, schema version) and demo reset.
- **Database upgrades:** `backend/app/migrations.py` adds tables without wiping data.
  Your existing `heatshed.db` is upgraded automatically on next start.

## Behaviour changes from Milestone 2
- Every API call except `/api/health` and the login endpoints now needs a signed-in user.
- Acknowledging an alert records the signed-in user (the free-text name is ignored).
  Two Milestone 1 tests were updated to match: `test_api_alert_lifecycle_and_acknowledge`
  (checks the signed-in name) and `test_acknowledge_requires_name` (replaced by an
  unknown-alert 404 test).
- Changing alert thresholds rebuilds alert history up to the current clock (not back to 06:00).

## Install
```bash
cd ~/Projects/heatshed
git add -A && git commit -m "Milestone 2 frontend"
unzip -o ~/Downloads/heatshed_milestone3.zip
printf "backend/demo_credentials.txt\n" >> .gitignore
```
No new packages.

Backend (venv active):
```bash
cd ~/Projects/heatshed/backend
source .venv/bin/activate
python -m app.seed
python -m pytest
```
Expect: `Seeded 16 fictional buildings …`, then `Demo accounts: admin@heatshed.demo and
manager@heatshed.demo (passwords in demo_credentials.txt …)`, then `42 passed`.

Frontend:
```bash
cd ~/Projects/heatshed/frontend
npm run build
```

Run both as before (`uvicorn app.main:app --reload` and `npm run dev`), open http://localhost:5173.

## Try it
1. You land on the sign-in page. Try a wrong password: "Incorrect email or password."
2. Click **Sign in as demo Admin**. Use +6 h to reach the afternoon.
3. **Admin → Users → Add user**; then **Deactivate** them (confirmation appears).
4. **Admin → Buildings → Edit B-13**, change the roof to "white reflective coating", save:
   readings are re-simulated; HeatSense for B-13 shows a lower peak.
5. **Admin → Activity log**: every step above is listed, including the failed sign-in.
6. Sign out (top-right menu) → **Sign in as Facility Manager**: only 6 buildings, no clock
   controls, no Settings or Admin; acknowledge one of your alerts.

## Real passwords
`backend/demo_credentials.txt` holds the generated demo passwords (local only, git-ignored).
To choose them yourself, set `HEATSHED_DEMO_ADMIN_PASSWORD` / `HEATSHED_DEMO_MANAGER_PASSWORD`
in `backend/.env` before the first run. For anything beyond a demo, set `HEATSHED_DEMO_MODE=0`.
