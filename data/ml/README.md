# data/ml

Created by the ML pipeline (`python -m app.ml.cli datasets` prints the exact folders).

- `raw/<dataset>/` holds files you download yourself (NASA POWER, ERA5-Land, ORNL, Bremen, ASHRAE TCDB II).
- `processed/` holds standard CSVs plus a manifest per dataset (rows, time range, SHA-256 of the raw files, sample or real).
- `models/<name>/v<N>/` holds `model.joblib` and `card.json` (data, metrics, gates, intended use, limits).

Everything here is ignored by Git (see `.gitignore`).
