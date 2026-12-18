"""Model registry: every trained model gets a version, a model card (data, metrics, gates,
intended use, limits) and a status: candidate → promoted (one per name) → retired; or rejected."""
import json
from datetime import datetime, timezone

import joblib

from app.db import connect

from . import ml_dir

_cache = {}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save(name, model, card, user_email):
    with connect() as con:
        v = (con.execute("SELECT MAX(version) FROM ml_models WHERE name=?", (name,)).fetchone()[0] or 0) + 1
        d = ml_dir() / "models" / name / f"v{v}"
        d.mkdir(parents=True, exist_ok=True)
        joblib.dump(model, d / "model.joblib")
        card = {**card, "name": name, "version": v}
        (d / "card.json").write_text(json.dumps(card, indent=2, default=str))
        status = "candidate" if card["gates"]["passed"] else "rejected"
        mid = con.execute("INSERT INTO ml_models (name, version, algorithm, target, status, data_class, path, card, created_at, created_by) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?)", (name, v, card["algorithm"], ",".join(card["targets"]), status, card["data"]["data_class"],
                                                           str(d), json.dumps(card, default=str), _now(), user_email)).lastrowid
    return get(mid)


def _row(r):
    d = dict(r)
    d["card"] = json.loads(d["card"])
    return d


def get(mid):
    with connect() as con:
        r = con.execute("SELECT * FROM ml_models WHERE id=?", (mid,)).fetchone()
    return _row(r) if r else None


def list_models(name=None):
    with connect() as con:
        sql, a = "SELECT * FROM ml_models", []
        if name:
            sql, a = sql + " WHERE name=?", [name]
        return [_row(r) for r in con.execute(sql + " ORDER BY name, version DESC", a)]


def promoted(name):
    with connect() as con:
        r = con.execute("SELECT * FROM ml_models WHERE name=? AND status='promoted'", (name,)).fetchone()
    return _row(r) if r else None


def promote(mid, user_email):
    m = get(mid)
    if m is None:
        raise ValueError("Model not found")
    if not m["card"]["gates"]["passed"]:
        raise ValueError("This model failed its validation gates and cannot be promoted: " +
                         "; ".join(g["name"] for g in m["card"]["gates"]["checks"] if not g["passed"]))
    with connect() as con:
        con.execute("UPDATE ml_models SET status='retired' WHERE name=? AND status='promoted'", (m["name"],))
        con.execute("UPDATE ml_models SET status='promoted', promoted_at=?, promoted_by=? WHERE id=?", (_now(), user_email, mid))
    _cache.clear()
    return get(mid)


def retire(mid):
    with connect() as con:
        if not con.execute("UPDATE ml_models SET status='retired' WHERE id=? AND status IN ('promoted','candidate')", (mid,)).rowcount:
            raise ValueError("Only candidate or promoted models can be retired")
    _cache.clear()
    return get(mid)


def load(m):
    if m["id"] not in _cache:
        from pathlib import Path
        _cache[m["id"]] = joblib.load(Path(m["path"]) / "model.joblib")
    return _cache[m["id"]]
