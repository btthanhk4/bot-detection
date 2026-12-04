"""Final DATACAT-ML: the variant chosen by train_ml.py (best validation F1 among variants passing the release gate:
no known human at >= 0.5 in any seed) = unconstrained XGBoost with the CV-selected hyper-parameters.
Re-saves the model, its TreeSHAP explanation shares and the model card."""
import json
import pathlib

import numpy as np
import pandas as pd
import xgboost as xgb
from distill import load
from fusion import GROUPS, META, SPLIT, WIN_END, WIN_START, group_of
from train_ml import BASE, T_BOT, T_SUSPECT

OUT = pathlib.Path(__file__).resolve().parents[3] / "backups/ml_fusion"
res = json.loads((OUT / "ml_v2_results.json").read_text(encoding="utf-8"))
best = {k: res["cv_best"][k] for k in ("max_depth", "learning_rate", "n_estimators", "min_child_weight")}
ms = {v: res[v]["mean_sd"] for v in ("monotone", "unconstrained")}
passing = [v for v in ms if ms[v]["known_humans>=0.5"][0] == 0]
chosen = max(passing, key=lambda v: ms[v]["val_F1"][0])
assert chosen == "unconstrained", chosen

df = load()
feats = [c for c in df.columns if c not in META and group_of(c)]
labeled = df["label"].notna().to_numpy()
tr = (df["t"] < SPLIT).to_numpy() & ~labeled & (df["verdict"].isin(["BOT", "HUMAN"]) & (df["verdict_mapped"] == 0)).to_numpy()
y = (df["verdict"] == "BOT").to_numpy().astype(int)
X = df[feats].astype(float)
m = xgb.XGBClassifier(**BASE, **best, random_state=42)
m.fit(X[tr], y[tr])
p = m.predict_proba(X)[:, 1]
contrib = m.get_booster().predict(xgb.DMatrix(X, feature_names=feats), pred_contribs=True)[:, :-1]
groups = np.array([group_of(c) for c in feats])
win = ((df["t"] >= WIN_START) & (df["t"] < WIN_END)).to_numpy() & ~labeled
shares, top_method = {}, {}
for name, mk in (("BOT_verdicts", win & (p >= T_BOT)), ("HUMAN_verdicts", win & (p < T_SUSPECT))):
    a = np.abs(contrib[mk])
    per = {g: float(a[:, groups == g].sum()) for g in GROUPS}
    shares[name] = {g: round(100 * v / sum(per.values()), 1) for g, v in per.items()}
counts = dict.fromkeys(GROUPS, 0)
for row in contrib[win & (p >= T_BOT)]:
    s = {g: row[groups == g].sum() for g in GROUPS}
    counts[max(s, key=s.get)] += 1
nb = max(sum(counts.values()), 1)
top_method = {g: round(100 * n / nb, 1) for g, n in counts.items()}
top = pd.Series(np.abs(contrib[win & (p >= T_BOT)]).mean(0), index=feats).sort_values(ascending=False).head(10)
m.save_model(str(OUT / "datacat_ml_final.json"))
card = {"name": "DATACAT-ML", "version": "2.0-research", "variant": chosen,
        "type": "XGBoost (gradient-boosted trees), distilled from the rule policy's evidence-based verdicts",
        "features": len(feats), "feature_groups": {g: int((groups == g).sum()) for g in GROUPS},
        "hyperparameters_cv_selected": best, "cv": "rolling-origin by day on the development period, 24 configurations",
        "thresholds_a_priori": {"BOT": T_BOT, "SUSPECT": T_SUSPECT},
        "not_used_for_training": ["Fingerprint reference", "62 known humans", "33 labeled bots", "validation period"],
        "results_5_seeds": ms[chosen], "rules_reference": res["rules_reference"],
        "release_gate": "pass: no known human >= 0.5 in any of 5 seeds",
        "explanations_TreeSHAP_share_%": shares, "top_method_of_BOT_verdicts_%": top_method,
        "top_features_BOT": [(c, group_of(c), round(float(v), 3)) for c, v in top.items()],
        "rejected_variant": {"monotone": ms["monotone"], "reason": "lower precision and known humans >= 0.5 (mean 3.8 of 62)"},
        "limitations": ["teacher = rule policy: cannot fix the rules' own mistakes",
                        "Fingerprint is a reference, not ground truth", "validation period mostly phones",
                        "mouse model contributes little (few sessions with >= 25 moves)"]}
(OUT / "model_card.json").write_text(json.dumps(card, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({k: card[k] for k in ("variant", "hyperparameters_cv_selected", "results_5_seeds", "explanations_TreeSHAP_share_%",
                                       "top_method_of_BOT_verdicts_%", "top_features_BOT")}, ensure_ascii=False, indent=1))
