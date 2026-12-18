"""Command line for the ML pipeline (run inside backend/ with the venv active).

  python -m app.ml.cli datasets                 show datasets, raw files found and what to download
  python -m app.ml.cli ingest nasa_power        convert raw files into data/ml/processed
  python -m app.ml.cli train-surrogate          train the indoor surrogate (about a minute)
  python -m app.ml.cli train-outdoor nasa_power train the next-hour outdoor model
  python -m app.ml.cli train-indoor ornl        ORNL empirical model, weather-only features
  python -m app.ml.cli train-indoor ornl hvac   ORNL empirical model, weather + measured HVAC features
  python -m app.ml.cli train-indoor ornl all    both configurations
  python -m app.ml.cli models                   list the registry
  python -m app.ml.cli promote 3                promote model id 3 (only if its gates passed)
"""
import json
import sys

from app.db import ensure_seeded


def _print_model(m):
    c = m["card"]
    print(f"{m['name']} v{m['version']} (id {m['id']}, {m['algorithm']}): status {m['status']}")
    for algo, r in (c["metrics"].get("algorithm_comparison") or {}).items():
        print(f"  {algo:9} validation MAE {r['validation']['mae']:.3f}  test MAE {r['test']['mae']:.3f}  RMSE {r['test']['rmse']:.3f}")
    t = c["metrics"]["test"]
    print(f"  chosen model, test: MAE {t['mae_t_in']} RMSE {t.get('rmse', t.get('t_in_rmse'))} bias {t.get('bias', t.get('t_in_bias'))} "
          f"P95 {t.get('p95_abs_error', t.get('t_in_p95_abs_error'))} n {t.get('n', t.get('t_in_n'))}")
    for k, b in (c["metrics"].get("baselines") or {"baseline": c["metrics"]["baseline"]}).items():
        print(f"  baseline {k}: {json.dumps({x: y for x, y in b.items() if x != 'name'})}")
    if "zone_holdout" in c["metrics"]:
        print(f"  zone hold-out MAE {c['metrics']['zone_holdout']['mae']}")
    for g in c["gates"]["checks"]:
        print(f"  [{'PASS' if g['passed'] else 'FAIL'}] {g['name']} {g.get('detail', '')}")
    if c["metrics"].get("skipped_algorithms"):
        print(f"  skipped: {c['metrics']['skipped_algorithms']}")


def main(argv):
    ensure_seeded()   # build the demo estate first, as the app does; otherwise the app's first start rebuilds the file and loses the registry
    from . import datasets, registry, train
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]
    if cmd == "datasets":
        for d in datasets.status():
            print(f"- {d['id']:14} {d['title']}\n    raw files: {d['raw_files'] or 'none'} in {d['raw_folder']}\n    "
                  f"processed: {(d['processed'] or {}).get('rows', 'no')} rows · {d['how']}")
    elif cmd == "ingest":
        print(json.dumps(datasets.ingest(args[0]), indent=2))
    elif cmd in ("train-surrogate", "train-outdoor", "train-indoor"):
        if cmd == "train-surrogate":
            m = train.train_surrogate(n_sheds=int(args[0]) if args else 48)
        elif cmd == "train-outdoor":
            m = train.train_outdoor(args[0] if args else "nasa_power")
        else:
            if not args:
                print("Usage: train-indoor <dataset> [weather|hvac|all]")
                return 2
            cfgs = {"weather": ["weather"], "hvac": ["weather_hvac"], "all": ["weather", "weather_hvac"]}.get(args[1] if len(args) > 1 else "weather")
            if cfgs is None:
                print("Configuration must be weather, hvac or all")
                return 2
            for cfg in cfgs[:-1]:
                _print_model(train.train_indoor_empirical(args[0], config=cfg))
            m = train.train_indoor_empirical(args[0], config=cfgs[-1])
        _print_model(m)
    elif cmd == "models":

        for m in registry.list_models():
            print(f"#{m['id']:3} {m['name']:28} v{m['version']} {m['algorithm']:8} {m['status']:9} test MAE {m['card']['metrics']['test']['mae_t_in']} · {m['data_class'][:70]}")
    elif cmd == "promote":
        print(registry.promote(int(args[0]), "cli")["status"])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, RuntimeError, FileNotFoundError) as e:   # user-facing problems: no traceback
        print(f"Error: {e}")
        sys.exit(1)
