"""DATACAT-ML v2: a professional training pipeline on the existing data (no new sessions).

- Rolling-origin time-series cross-validation on the development period to choose hyper-parameters
  (target: the rule policy's evidence-based verdicts of the NEXT day; no Fingerprint, no labeled sessions).
- Monotone constraints: bot-evidence features may only raise P(bot).
- TreeSHAP explanations (XGBoost pred_contribs) aggregated per method -> per-session learned reasons.
- Final model: trained on the whole development period; evaluated on the validation period, the labeled sessions
  and the sessions the rules left undecided; 5 seeds; release gate on known humans.
Writes backups/ml_fusion/ml_v2_results.json, ml_v2_model.json, model_card.json. Aggregates only are printed.
"""
from __future__ import annotations

import itertools
import json
import pathlib

import numpy as np
import pandas as pd
import xgboost as xgb
from distill import load
from fusion import GROUPS, META, SPLIT, WIN_END, WIN_START, group_of, prf

OUT = pathlib.Path(__file__).resolve().parents[3] / "backups/ml_fusion"
BOT_EVIDENCE_PREFIXES = ("fg_", "ct_", "mk_", "det_webdriver", "det_chromeDriverGlobal", "det_headlessUa", "sh_",
                         "dr_", "pc_SYNTHETIC", "pc_CH_EMULATOR", "mr_EMULATOR", "mr_SYNTHETIC", "mr_SHARED",
                         "mr_TOUCH_FLAGS", "fam_")
BOT_EVIDENCE_EXACT = {"n_contradictions", "family_count", "cloud_vm", "tc_zero_time_taps", "tc_synthetic_contact_gestures",
                      "tc_autoclick_taps", "tc_replayed_swipes", "tc_ruler_swipes", "ip_zero_pressure_presses",
                      "jp_random_jumps"}
GRID = {"max_depth": [3, 4, 6], "learning_rate": [0.05, 0.1], "n_estimators": [150, 300], "min_child_weight": [1, 5]}
BASE = dict(subsample=0.8, colsample_bytree=0.8, reg_alpha=0.1, reg_lambda=1.0, objective="binary:logistic",
            n_jobs=4, tree_method="hist", eval_metric="logloss")
T_BOT, T_SUSPECT = 0.9, 0.5


def monotone(feats):
    return {c: 1 for c in feats if c.startswith(BOT_EVIDENCE_PREFIXES) or c in BOT_EVIDENCE_EXACT}


def logloss(y, p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def main():
    df = load()
    feats = [c for c in df.columns if c not in META and group_of(c)]
    mono = monotone(feats)
    labeled = df["label"].notna().to_numpy()
    evidence = (df["verdict"].isin(["BOT", "HUMAN"]) & (df["verdict_mapped"] == 0)).to_numpy()
    y_all = (df["verdict"] == "BOT").to_numpy().astype(int)
    X = df[feats].astype(float)
    day = df["t"].dt.strftime("%m-%d").to_numpy()
    dev = (df["t"] < SPLIT).to_numpy() & ~labeled

    # ---------------- rolling-origin CV on the development period
    dev_days = sorted(set(day[dev]))
    folds = [(dev_days[:k], dev_days[k]) for k in range(3, len(dev_days))]
    cv = []
    for combo in itertools.product(*GRID.values()):
        hp = dict(zip(GRID.keys(), combo))
        losses, weights = [], []
        for train_days, test_day in folds:
            tr = dev & evidence & np.isin(day, train_days)
            te = dev & evidence & (day == test_day)
            if te.sum() < 50 or len(set(y_all[te])) < 2:
                continue
            m = xgb.XGBClassifier(**BASE, **hp, random_state=42, monotone_constraints=mono)
            m.fit(X[tr], y_all[tr])
            losses.append(logloss(y_all[te], m.predict_proba(X[te])[:, 1]))
            weights.append(te.sum())
        cv.append({**hp, "cv_logloss": round(float(np.average(losses, weights=weights)), 5), "folds": len(losses)})
    cv.sort(key=lambda r: r["cv_logloss"])
    best = {k: cv[0][k] for k in GRID}

    # ---------------- final models (5 seeds), with and without monotone constraints
    tr = dev & evidence
    val = ((df["t"] >= SPLIT) & (df["t"] < WIN_END)).to_numpy() & ~labeled
    win = ((df["t"] >= WIN_START) & (df["t"] < WIN_END)).to_numpy() & ~labeled
    ref = (df["fp_has_ref"] == 1).to_numpy()
    allf = ((df["fp_bot"] + df["fp_tampering"] + df["fp_anti_detect"]) > 0).to_numpy()
    boto = (df["fp_bot"] > 0).to_numpy()
    kh = (df["label"] == "known_human").to_numpy()
    bt = df["label"].isin(["controlled_bot", "provider_claim"]).to_numpy()
    undecided = win & ((df["verdict"] == "SUSPECT") | (df["verdict_mapped"] == 1)).to_numpy()

    def evaluate(p):
        out = {}
        for name, m in (("validation", val), ("window", win)):
            out[name] = {"all_flags": prf((p >= 0.5)[m & ref], allf[m & ref]),
                         "bot_only": prf((p >= 0.5)[m & ref], boto[m & ref])}
            v = np.where(p >= T_BOT, "BOT", np.where(p >= T_SUSPECT, "SUSPECT", "HUMAN"))
            out[name]["three_verdicts"] = {k: {"share_%": round(100 * (m & (v == k)).sum() / m.sum(), 1),
                                               "FP_flag_%": round(100 * allf[m & (v == k) & ref].mean(), 1) if (m & (v == k) & ref).sum() else None}
                                           for k in ("HUMAN", "SUSPECT", "BOT")}
        out["known_humans"] = {"n": int(kh.sum()), ">=0.5": int((p[kh] >= 0.5).sum()), ">=0.9": int((p[kh] >= 0.9).sum()),
                               "max": round(float(p[kh].max()), 3)}
        out["labeled_bots"] = {"n": int(bt.sum()), ">=0.5": int((p[bt] >= 0.5).sum()), ">=0.9": int((p[bt] >= 0.9).sum())}
        ub = {}
        for lo, hi in ((0, 0.1), (0.1, 0.5), (0.5, 0.9), (0.9, 1.01)):
            b = undecided & (p >= lo) & (p < hi)
            ub[f"[{lo},{hi})"] = {"n": int(b.sum()), "FP_flag_%": round(100 * allf[b & ref].mean(), 1) if (b & ref).sum() else None}
        out["undecided_by_rules"] = ub
        return out

    variants = {}
    for vname, constraints in (("monotone", mono), ("unconstrained", None)):
        runs, models = [], []
        for seed in (42, 7, 13, 21, 99):
            kw = dict(BASE, **best, random_state=seed)
            if constraints:
                kw["monotone_constraints"] = constraints
            m = xgb.XGBClassifier(**kw)
            m.fit(X[tr], y_all[tr])
            models.append(m)
            runs.append(evaluate(m.predict_proba(X)[:, 1]))
        keyvals = {
            "val_F1": [r["validation"]["all_flags"]["F1"] for r in runs],
            "val_P": [r["validation"]["all_flags"]["P"] for r in runs],
            "val_R": [r["validation"]["all_flags"]["R"] for r in runs],
            "val_kappa": [r["validation"]["all_flags"]["kappa"] for r in runs],
            "known_humans>=0.5": [r["known_humans"][">=0.5"] for r in runs],
            "known_humans>=0.9": [r["known_humans"][">=0.9"] for r in runs],
            "known_humans_max": [r["known_humans"]["max"] for r in runs],
            "labeled_bots>=0.5": [r["labeled_bots"][">=0.5"] for r in runs],
        }
        variants[vname] = {"mean_sd": {k: (round(float(np.mean(v)), 3), round(float(np.std(v)), 3)) for k, v in keyvals.items()},
                           "seed42": runs[0], "_model": models[0]}

    # rules for reference
    rules_p = (df["verdict"] == "BOT").to_numpy().astype(float)
    rules = {"validation": {"all_flags": prf(rules_p[val & ref] >= 0.5, allf[val & ref])},
             "window": {"all_flags": prf(rules_p[win & ref] >= 0.5, allf[win & ref])}}

    # ---------------- TreeSHAP explanations per method (monotone model, seed 42)
    model = variants["monotone"]["_model"]
    booster = model.get_booster()
    contrib = booster.predict(xgb.DMatrix(X, feature_names=feats), pred_contribs=True)[:, :-1]
    groups = np.array([group_of(c) for c in feats])
    p42 = model.predict_proba(X)[:, 1]
    vbot = win & (p42 >= T_BOT)
    vhum = win & (p42 < T_SUSPECT)
    shap_share = {}
    for name, m in (("BOT_verdicts", vbot), ("HUMAN_verdicts", vhum)):
        a = np.abs(contrib[m])
        per = {g: float(a[:, groups == g].sum()) for g in GROUPS}
        tot = sum(per.values())
        shap_share[name] = {g: round(100 * v / tot, 1) for g, v in per.items()}
    # how often each method is the top contributor of a BOT verdict
    top_group = {}
    for g in GROUPS:
        top_group[g] = 0
    for row in contrib[vbot]:
        sums = {g: row[groups == g].sum() for g in GROUPS}
        top_group[max(sums, key=sums.get)] += 1
    top_feats = pd.Series(np.abs(contrib[vbot]).mean(0), index=feats).sort_values(ascending=False).head(10)

    res = {"cv_best": cv[0], "cv_top5": cv[:5], "n_folds": len(folds), "n_features": len(feats),
           "n_monotone": len(mono), "train_n": int(tr.sum()),
           "rules_reference": rules,
           "monotone": {k: v for k, v in variants["monotone"].items() if k != "_model"},
           "unconstrained": {k: v for k, v in variants["unconstrained"].items() if k != "_model"},
           "shap_share_by_method_%": shap_share,
           "top_method_of_BOT_verdicts": {g: round(100 * n / max(vbot.sum(), 1), 1) for g, n in top_group.items()},
           "top_features_BOT": [(c, group_of(c), round(float(v), 3)) for c, v in top_feats.items()]}
    gate_ok = variants["monotone"]["mean_sd"]["known_humans>=0.9"][0] == 0
    card = {"name": "DATACAT-ML", "version": "2.0-research", "type": "XGBoost, monotone-constrained, distilled from the rule policy",
            "features": len(feats), "feature_groups": {g: int((groups == g).sum()) for g in GROUPS},
            "training_data": "evidence-based verdicts of the rule policy, development period (before the rule set was finalised)",
            "not_used_for_training": ["Fingerprint reference", "62 known humans", "33 labeled bots", "validation period"],
            "hyperparameters": best, "thresholds": {"BOT": T_BOT, "SUSPECT": T_SUSPECT},
            "release_gate_known_humans_bot_at_0.9": "pass" if gate_ok else "fail",
            "limitations": ["teacher = rule policy: cannot fix the rules' own mistakes",
                            "Fingerprint is a reference, not ground truth", "validation period mostly phones",
                            "mouse model contributes little (few sessions with >= 25 moves)"]}
    model.save_model(str(OUT / "ml_v2_model.json"))
    (OUT / "ml_v2_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "model_card.json").write_text(json.dumps(card, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("cv_best", "n_folds", "n_monotone", "train_n", "rules_reference",
                                          "shap_share_by_method_%", "top_method_of_BOT_verdicts", "top_features_BOT")},
                     ensure_ascii=False, indent=1))
    for vname in ("monotone", "unconstrained"):
        print(vname, json.dumps(res[vname]["mean_sd"], ensure_ascii=False))
        s = res[vname]["seed42"]
        print("  three verdicts window:", s["window"]["three_verdicts"])
        print("  undecided:", s["undecided_by_rules"])
    print("gate:", card["release_gate_known_humans_bot_at_0.9"])


if __name__ == "__main__":
    main()
