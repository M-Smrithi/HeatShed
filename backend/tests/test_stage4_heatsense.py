import numpy as np
import pytest

from app.data.demo_estate import building_records
from app.thermal import model, weather


@pytest.fixture(scope="module")
def sim():
    w = weather.generate()
    return w, building_records()


def _peak_indoor(b, w, override=None):
    out = model.simulate([b], w, [override] if override else None)
    return out["t_in"][weather.SPINUP_DAYS * 24:, 0].max(), out


def test_stull_wet_bulb_reference_value():
    # Stull (2011) gives about 13.7 C at 20 C and 50 % relative humidity.
    assert model.stull_wet_bulb(np.array(20.0), np.array(50.0)) == pytest.approx(13.7, abs=0.1)


def test_reflective_roof_is_cooler_than_dark_roof(sim):
    w, bs = sim
    b12 = next(b for b in bs if b["id"] == "B-12")
    base, _ = _peak_indoor(b12, w)
    cool, _ = _peak_indoor(b12, w, {"absorptance": 0.25})
    assert cool < base - 2


def test_more_ventilation_lowers_peak(sim):
    w, bs = sim
    b12 = next(b for b in bs if b["id"] == "B-12")
    assert _peak_indoor(b12, w, {"ach": 12})[0] < _peak_indoor(b12, w)[0]


def test_indoor_follows_outdoor_without_sun_or_machines(sim):
    w, bs = sim
    calm = {k: (np.zeros_like(v) if k == "ghi" else v) for k, v in w.items()}
    out = model.simulate([bs[0]], calm, [{"machine_w_m2": 0, "workers": 0}])
    diff = out["t_in"][100:, 0] - out["t_out"][100:, 0]
    assert np.abs(diff).max() < 3.5  # only lighting gains remain


def test_readings_endpoint_up_to_cursor(fresh):
    r = fresh.get("/api/buildings/B-12/readings", params={"hours": 24}).json()
    assert r["data_status"] == "simulated"
    assert len(r["readings"]) == 24
    assert r["readings"][-1]["ts"] == r["cursor_ts"]
    assert all(x["provenance"].startswith("simulated") for x in r["readings"])


def test_full_record_is_30_days_hourly(client):
    r = client.get("/api/buildings/B-01/readings", params={"scope": "all"}).json()
    assert len(r["readings"]) == 30 * 24


def test_advancing_clock_reveals_new_readings(fresh):
    before = fresh.get("/api/sim/state").json()["cursor_ts"]
    after = fresh.post("/api/sim/advance", json={"hours": 6}).json()["to_ts"]
    assert after > before
    last = fresh.get("/api/buildings/B-12/readings", params={"hours": 1}).json()["readings"][-1]["ts"]
    assert last == after


def test_advance_rejects_bad_input(client):
    assert client.post("/api/sim/advance", json={"hours": 0}).status_code == 422
