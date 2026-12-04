"""Print a compact summary of backups/ml_fusion/results.json."""
import json
import pathlib

R = pathlib.Path(__file__).resolve().parents[3] / "backups/ml_fusion/results.json"
r = json.loads(R.read_text(encoding="utf-8"))
print("prior", r["label_model_prior_bot"], "| covered", r["train_covered"], "| gain share", r["gain_share_%"])
for k, v in r["labeling_functions"].items():
    print(f"  {k:18s} cov {v['coverage_%']:5}%  acc {v['learned_accuracy']}  w {v['log_odds_weight']}")
for w in ["validation_20_25", "window_13_25"]:
    for m in ["ML_p>=0.5", "ML_p>=0.9", "DATACAT_rules"]:
        x = r[w][m]
        a, b = x["all_flags"], x["bot_only"]
        print(f"{w:16s} {m:14s} all P/R/F1 {a['P']}/{a['R']}/{a['F1']} k={a['kappa']} | bot P/R/F1 {b['P']}/{b['R']}/{b['F1']} | BOT rate {x['bot_rate_%']}%")
print("ML vs DATACAT (window):", r["agreement_ML_vs_DATACAT_window"])
for k, v in r["labeled"].items():
    print("labeled", k, v)
for k, v in r["ablation"].items():
    print(k, v)
