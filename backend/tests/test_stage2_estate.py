def test_demo_estate_is_labelled_fictional(client):
    estates = client.get("/api/estates").json()
    demo = next(e for e in estates if e["id"] == "demo")
    assert demo["kind"] == "fictional_demo"
    assert "fictional" in demo["name"].lower()
    assert demo["crs"] == "local-metres"  # not lat/lon, so it can't be mistaken for a real place


def test_buildings_have_ids_provenance_and_current_status(client):
    bs = client.get("/api/buildings").json()
    assert [b["id"] for b in bs] == [f"B-{i:02d}" for i in range(1, 17)]
    for b in bs:
        assert b["provenance"].startswith("synthetic")
        assert b["footprint"]["type"] == "Polygon"
        assert b["current"]["level_name"] in {"green", "yellow", "orange", "red"}


def test_unknown_building_404(client):
    assert client.get("/api/buildings/B-99").status_code == 404


def test_building_list_includes_thresholds_and_todays_peak(client):
    b = client.get("/api/buildings").json()[0]
    assert {"yellow", "orange", "red"} <= b["current"]["thresholds"].keys()
    assert "today_peak_wbgt_est" in b["current"]


def test_kinfra_provisional_layer_is_labelled(client):
    r = client.get("/api/geo/kinfra-provisional")
    if r.status_code == 404:  # layer not built in this checkout
        return
    g = r.json()
    assert g["metadata"]["status"] == "PROVISIONAL"
    cands = [f for f in g["features"] if f["properties"]["layer"] == "candidate_building"]
    assert cands and all(f["properties"]["park_assignment"] == "unknown" for f in cands)
