"""Build (or rebuild) the fictional demo estate.

Run from the backend folder:   python -m app.seed
This deletes the database file and recreates it, so it is also a full "reset".
"""
import json

from app.config import get_settings
from app.data.demo_estate import ESTATE, building_records
from app.db import connect, init_schema, ts_str
from app.services import heatalert
from app.thermal import model, weather

WEATHER_PROVENANCE = "synthetic (HeatShed weather generator, seed 42; not observed weather)"
READING_PROVENANCE = f"simulated ({model.MODEL_VERSION} on synthetic weather; not a measurement)"


def seed_demo(verbose: bool = False):
    path = get_settings().db_path
    if path.exists():
        path.unlink()
    init_schema()
    buildings = building_records()
    w = weather.generate()
    out = model.simulate(buildings, w)
    skip = weather.SPINUP_DAYS * 24  # spin-up hours are not stored
    ts = [ts_str(t) for t in w["ts"][skip:]]

    with connect() as con:
        con.execute("INSERT INTO estates VALUES (?,?,?,?,?,?)",
                    (ESTATE["id"], ESTATE["name"], ESTATE["kind"], ESTATE["crs"], ESTATE["description"], ESTATE["provenance"]))
        cols = ["id", "estate_id", "name", "use_type", "footprint", "centroid_x", "centroid_y", "floor_area_m2",
                "width_m", "depth_m", "height_m", "roof_type", "roof_label", "has_insulation", "ach", "machine_w_m2",
                "workers", "workload_class", "acclimatised", "provenance"]
        for b in buildings:
            row = {**b, "footprint": json.dumps(b["footprint"])}
            con.execute(f"INSERT INTO buildings ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                        [row[c] for c in cols])
        con.executemany("INSERT INTO weather VALUES (?,?,?,?,?,?)",
                        [(ESTATE["id"], ts[i], round(float(w["t_out"][skip + i]), 2), round(float(w["rh_out"][skip + i]), 1),
                          round(float(w["ghi"][skip + i]), 1), WEATHER_PROVENANCE) for i in range(len(ts))])
        rows = []
        for j, b in enumerate(buildings):
            for i in range(len(ts)):
                h = skip + i
                rows.append((b["id"], ts[i], *(round(float(out[k][h, j]), 2) for k in
                            ("t_in", "rh_in", "t_roof", "t_globe_est", "t_nwb_est", "wbgt_est", "t_out")),
                             READING_PROVENANCE))
        con.executemany("INSERT INTO readings VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
        con.executemany("INSERT INTO readings_baseline VALUES (?,?,?,?,?,?,?,?,?,?)", rows)  # used to undo scenarios
        con.execute("INSERT INTO weather_baseline SELECT * FROM weather")
        heatalert.install_default_config(con)
        demo_start = ts_str(weather.START.replace(day=17, hour=6))  # morning before the heatwave peak
        con.execute("INSERT INTO sim_state VALUES (1,?,?,?,?)", (ts[0], ts[-1], demo_start, ts[0]))
    heatalert.reset_and_replay_to_demo_start()
    from app.services.auth import CREDENTIALS_FILE, ensure_demo_accounts
    ensure_demo_accounts()
    from app.services import satellite
    satellite.ingest_folder()
    if verbose:
        print(f"Seeded {len(buildings)} fictional buildings, {len(rows)} simulated readings "
              f"({ts[0]} to {ts[-1]}), database: {path}")
        print(f"Demo accounts: admin@heatshed.demo and manager@heatshed.demo (passwords in {CREDENTIALS_FILE.name}, "
              f"or use the demo sign-in buttons)")


if __name__ == "__main__":
    seed_demo(verbose=True)
