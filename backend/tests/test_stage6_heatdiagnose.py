def _causes(client, bid):
    d = client.get(f"/api/buildings/{bid}/diagnosis").json()
    return d, {c["cause"]: c for c in d["causes"]}


def test_dark_poorly_ventilated_shed_points_to_roof_and_ventilation(fresh):
    fresh.post("/api/sim/advance", json={"hours": 36})
    d, c = _causes(fresh, "B-12")
    assert c["roof_solar_gain"]["status"] == "likely"
    assert c["poor_ventilation"]["status"] == "likely"
    assert "not confirmed" in d["summary"] and d["data_status"] == "simulated"


def test_reflective_roof_shed_does_not_blame_roof(fresh):
    fresh.post("/api/sim/advance", json={"hours": 36})
    _, c = _causes(fresh, "B-11")
    assert c["roof_solar_gain"]["status"] == "unlikely"


def test_every_cause_shows_its_evidence(fresh):
    d, _ = _causes(fresh, "B-02")
    for cause in d["causes"]:
        assert cause["evidence"] and cause["recommended_inspection"]
        for e in cause["evidence"]:
            assert {"check", "value", "rule", "passed", "source"} <= e.keys()
    assert d["missing_information"]


def test_diagnosis_unknown_building(client):
    assert client.get("/api/buildings/NOPE/diagnosis").status_code == 404
