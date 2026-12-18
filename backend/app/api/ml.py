"""ML pipeline API: datasets, registry, training (Admin), promotion with gates, predictions."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.db import connect
from app.services.auth import audit, check_building, get_current_user, require_admin

router = APIRouter(prefix="/ml", tags=["ML"])


class TrainBody(BaseModel):
    kind: Literal["indoor_surrogate", "outdoor_nowcast", "indoor_empirical"] = "indoor_surrogate"
    dataset: str | None = Field(None, max_length=30)
    sheds: int = Field(48, ge=12, le=120)
    config: Literal["weather", "weather_hvac"] = "weather"
    algorithms: list[Literal["rf", "hgb", "xgboost", "lightgbm"]] = ["rf", "hgb", "xgboost", "lightgbm"]


def _brief(m):
    c = m["card"]
    return {**{k: m[k] for k in ("id", "name", "version", "algorithm", "target", "status", "data_class", "created_at", "created_by", "promoted_at", "promoted_by")},
            "kind": c["kind"], "test_mae": c["metrics"]["test"]["mae_t_in"], "baseline": c["metrics"]["baseline"], "gates": c["gates"],
            "validated_for": c["validated_for"], "not_for": c["not_for"], "intended_use": c["intended_use"], "card": c}


@router.get("/datasets")
def datasets_status(user: dict = Depends(require_admin)):
    from app.ml import datasets
    return datasets.status()


@router.post("/datasets/{did}/ingest")
def ingest(did: str, user: dict = Depends(require_admin)):
    from app.ml import datasets
    try:
        man = datasets.ingest(did)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(422, str(e))
    with connect() as con:
        audit(con, user, "ml_dataset_ingest", "dataset", did, {"rows": man["rows"], "data_class": man["data_class"]})
    return man


@router.get("/models")
def models(user: dict = Depends(get_current_user)):
    from app.ml import registry
    return [_brief(m) for m in registry.list_models()]


@router.post("/train")
def train(body: TrainBody, user: dict = Depends(require_admin)):
    from app.ml import train as tr
    try:
        if body.kind == "indoor_surrogate":
            m = tr.train_surrogate(body.sheds, tuple(body.algorithms), user["email"])
        elif body.kind == "outdoor_nowcast":
            m = tr.train_outdoor(body.dataset or "nasa_power", tuple(body.algorithms), user["email"])
        else:
            if not body.dataset:
                raise ValueError("Choose an indoor dataset (ornl or bremen)")
            m = tr.train_indoor_empirical(body.dataset, tuple(body.algorithms), user["email"], body.config)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(422, str(e))
    with connect() as con:
        audit(con, user, "ml_train", "ml_model", m["id"], {"name": m["name"], "version": m["version"], "status": m["status"]})
    return _brief(m)


@router.post("/models/{mid}/{op}")
def model_op(mid: int, op: Literal["promote", "retire"], user: dict = Depends(require_admin)):
    from app.ml import registry
    try:
        m = registry.promote(mid, user["email"]) if op == "promote" else registry.retire(mid)
    except ValueError as e:
        raise HTTPException(409, str(e))
    with connect() as con:
        audit(con, user, f"ml_{op}", "ml_model", mid, {"name": m["name"], "version": m["version"]})
    return _brief(m)


@router.get("/predict/building/{building_id}")
def predict_building(building_id: str, hours: int = Query(72, ge=6, le=240), user: dict = Depends(get_current_user)):
    check_building(user, building_id)
    from app.ml import predict
    try:
        return predict.predict_building(building_id, hours)
    except LookupError as e:
        raise HTTPException(404, str(e))


@router.get("/ornl/evaluation")
def ornl_evaluation(scenario: str = Query("FF_Cooling", max_length=30), zone: str = Query("Room_104", max_length=20),
                    name: Literal["indoor_empirical_ornl", "indoor_empirical_ornl_hvac"] = "indoor_empirical_ornl",
                    user: dict = Depends(get_current_user)):
    """Measured vs predicted indoor temperature on the ORNL test period (reference experiment, office building, USA)."""
    from app.ml import ornl, registry
    m = registry.promoted(name) or next(iter(registry.list_models(name)), None)
    if m is None:
        raise HTTPException(404, "No ORNL model has been trained yet. Admin → ML models → Ingest ORNL, then Train ORNL model.")
    try:
        ev = ornl.evaluation_series(m, scenario, zone)
    except LookupError as e:
        raise HTTPException(404, str(e))
    c = m["card"]
    return {**ev, "model": f"{m['name']} v{m['version']} ({m['algorithm']})", "status": m["status"], "feature_config": c.get("feature_config"),
            "test_mae": c["metrics"]["test"]["mae_t_in"], "zone_holdout_mae": c["metrics"].get("zone_holdout", {}).get("mae"),
            "statements": c.get("statements", []), "citation": c.get("dataset", {}).get("citation"),
            "label": "ORNL REFERENCE EXPERIMENT: measured office-building data (USA) vs model; not KINFRA, not a factory"}
