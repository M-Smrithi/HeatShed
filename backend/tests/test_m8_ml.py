"""Milestone 8: ML pipeline, registry, gates, predictions."""
import json
import shutil

from app.config import BACKEND_DIR
from app.ml import datasets, ml_dir


def test_surrogate_training_gates_and_promotion(client, manager):
    assert manager.post("/api/ml/train", json={"kind": "indoor_surrogate"}).status_code == 403
    m = client.post("/api/ml/train", json={"kind": "indoor_surrogate", "sheds": 18, "algorithms": ["rf", "hgb"]}).json()
    assert m["name"] == "indoor_surrogate" and m["status"] == "candidate" and m["gates"]["passed"]
    assert "SURROGATE" in m["kind"] and m["validated_for"] == [] and any("Kerala" in x for x in m["not_for"])
    assert m["test_mae"] < m["baseline"]["test_mae_t_in"]
    c = m["card"]
    assert c["data"]["train_period"][1] < c["data"]["test_period"][0]
    assert client.get("/api/ml/predict/building/B-12").status_code == 404           # nothing promoted yet
    p = client.post(f"/api/ml/models/{m['id']}/promote").json()
    assert p["status"] == "promoted"
    pr = client.get("/api/ml/predict/building/B-12", params={"hours": 48}).json()
    assert "ML ESTIMATE" in pr["label"] and len(pr["series"]) == 48 and pr["mae_vs_physics_window"] < 2
    s = {x["id"]: x for x in client.get("/api/heatsense/sources/B-12").json()["sources"]}
    assert s["ml"]["available"]
    k = client.get("/api/heatsense/kinfra", params={"source": "sample"}).json()
    assert k["ml"]["available"] and "t_in_ml" in k["series"][0]
    m2 = client.post("/api/ml/train", json={"kind": "indoor_surrogate", "sheds": 18, "algorithms": ["rf", "hgb"]}).json()
    assert m2["version"] == m["version"] + 1 and m2["gates"]["passed"]
    assert client.post(f"/api/ml/models/{m2['id']}/promote").status_code == 200
    st = {x["id"]: x["status"] for x in client.get("/api/ml/models").json()}
    assert st[m["id"]] == "retired" and st[m2["id"]] == "promoted"                    # one promoted per name


def test_sample_data_can_never_be_promoted(client):
    raw = ml_dir() / "raw" / "nasa_power"
    raw.mkdir(parents=True, exist_ok=True)
    shutil.copy(BACKEND_DIR.parent / "data" / "sample" / "weather" / "nasa_power_hourly_sample.json", raw / "nasa_power_hourly_sample.json")
    man = client.post("/api/ml/datasets/nasa_power/ingest").json()
    assert man["is_sample"] and "SAMPLE" in man["data_class"] and man["raw_files"][0]["sha256"]
    m = client.post("/api/ml/train", json={"kind": "outdoor_nowcast", "dataset": "nasa_power", "algorithms": ["rf"]}).json()
    assert m["status"] == "rejected"
    assert next(g for g in m["gates"]["checks"] if "non-sample" in g["name"])["passed"] is False
    r = client.post(f"/api/ml/models/{m['id']}/promote")
    assert r.status_code == 409 and "gates" in r.text


def test_generic_indoor_adapter_reports_missing_columns(client, tmp_path):
    raw = ml_dir() / "raw" / "bremen"            # ORNL has its own adapter now; the generic one serves Bremen
    raw.mkdir(parents=True, exist_ok=True)
    for f in raw.iterdir():
        f.unlink()
    (raw / "bad.csv").write_text("when,inside\n2024-01-01 00:00,21\n")
    r = client.post("/api/ml/datasets/bremen/ingest")
    assert r.status_code == 422 and "missing" in r.text and "columns.json" in r.text
    (raw / "columns.json").write_text(json.dumps({"ts": "when", "t_in": "inside", "t_out": "outside"}))
    (raw / "bad.csv").write_text("when,inside,outside\n" + "\n".join(f"2024-01-{1 + h // 24:02d} {h % 24:02d}:00,{21 + (h % 24) / 10},{15 + (h % 24) / 3}" for h in range(24 * 20)))
    man = client.post("/api/ml/datasets/bremen/ingest").json()
    assert man["rows"] == 480 and man["columns_used"]["t_in"] == "inside" and not man["is_sample"]
    m = client.post("/api/ml/train", json={"kind": "indoor_empirical", "dataset": "bremen", "algorithms": ["rf"]}).json()
    assert "Not validated for Kerala" in m["card"]["domain_warning"] and m["validated_for"] == []
    for f in raw.iterdir():
        f.unlink()


def test_ornl_adapter_refuses_folder_without_pairs(client):
    raw = ml_dir() / "raw" / "ornl"
    raw.mkdir(parents=True, exist_ok=True)
    for f in raw.iterdir():
        f.unlink()
    (raw / "bad.csv").write_text("when,inside\n2024-01-01 00:00,21\n")
    r = client.post("/api/ml/datasets/ornl/ingest")
    assert r.status_code == 422 and "Building_" in r.text
    (raw / "bad.csv").unlink()


def test_dataset_status_lists_all(client, manager):
    ids = {d["id"] for d in client.get("/api/ml/datasets").json()}
    assert ids == set(datasets.DATASETS)
    assert manager.get("/api/ml/datasets").status_code == 403


def test_cli_on_fresh_database_survives_first_app_start(tmp_path, monkeypatch):
    """Regression: the CLI used to create empty tables; the app's first start then rebuilt the file and lost the registry."""
    from app.db import connect, ensure_seeded
    from app.ml import cli
    monkeypatch.setenv("HEATSHED_DB", str(tmp_path / "fresh.db"))
    assert cli.main(["models"]) == 0
    with connect() as con:
        con.execute("INSERT INTO ml_models (name, version, algorithm, target, status, data_class, path, card, created_at, created_by) "
                    "VALUES ('x', 1, 'rf', 't', 'rejected', 'd', '/nowhere', '{}', 'now', 'test')")
    ensure_seeded()                                                   # what the app runs on start
    with connect() as con:
        assert con.execute("SELECT COUNT(*) FROM ml_models").fetchone()[0] == 1
        assert con.execute("SELECT COUNT(*) FROM buildings").fetchone()[0] > 0
