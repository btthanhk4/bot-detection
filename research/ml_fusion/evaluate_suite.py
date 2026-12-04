"""DATACAT-ML evaluation suite (aggregates only):
1. model comparison (logistic regression, random forest, sklearn HistGradientBoosting, MLP, XGBoost);
2. three-verdict thresholds by class-conditional split conformal prediction (calibration = last development days);
3. robustness: an attacker hides one method's evidence;
4. drift between development and validation periods (PSI);
5. surrogate decision tree (global explanation) and its fidelity.
Writes backups/ml_fusion/suite_results.json.
"""
from __future__ import annotations

import json
import pathlib
import time

import numpy as np
import pandas as pd
import xgboost as xgb
from distill import load
from fusion import META, SPLIT, TZ, WIN_END, WIN_START, group_of, prf
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier, export_text
from train_ml import BASE

OUT = pathlib.Path(__file__).resolve().parents[3] / "backups/ml_fusion"
BEST = json.loads((OUT / "model_card.json").read_text(encoding="utf-8"))["hyperparameters_cv_selected"]
ALPHA = 0.01
CAL_START = pd.Timestamp("2026-11-18", tz=TZ)


def main():
    df = load()
    feats = [c for c in df.columns if c not in META and group_of(c)]
    X = df[feats].astype(float)
    labeled = df["label"].notna().to_numpy()
    evidence = (df["verdict"].isin(["BOT", "HUMAN"]) & (df["verdict_mapped"] == 0)).to_numpy()
    y = (df["verdict"] == "BOT").to_numpy().astype(int)
    t = df["t"]
    dev = (t < SPLIT).to_numpy() & ~labeled
    tr = dev & evidence
    val = ((t >= SPLIT) & (t < WIN_END)).to_numpy() & ~labeled
    win = ((t >= WIN_START) & (t < WIN_END)).to_numpy() & ~labeled
    ref = (df["fp_has_ref"] == 1).to_numpy()
    allf = ((df["fp_bot"] + df["fp_tampering"] + df["fp_anti_detect"]) > 0).to_numpy()
    kh = (df["label"] == "known_human").to_numpy()
    bt = df["label"].isin(["controlled_bot", "provider_claim"]).to_numpy()
    res = {}

    # ---------------- 1. model comparison
    imp = lambda: SimpleImputer(strategy="median", add_indicator=True)  # noqa: E731
    models = {
        "logistic_regression": make_pipeline(imp(), StandardScaler(), LogisticRegression(max_iter=2000, C=1.0)),
        "random_forest": make_pipeline(imp(), RandomForestClassifier(n_estimators=300, min_samples_leaf=2, n_jobs=4, random_state=42)),
        "hist_gradient_boosting": HistGradientBoostingClassifier(max_iter=300, learning_rate=0.1, random_state=42),
        "mlp": make_pipeline(imp(), StandardScaler(), MLPClassifier(hidden_layer_sizes=(128, 64), max_iter=200, early_stopping=True, random_state=42)),
        "xgboost_datacat_ml": xgb.XGBClassifier(**BASE, **BEST, random_state=42),
    }
    comp = {}
    for name, m in models.items():
        t0 = time.perf_counter()
        m.fit(X[tr], y[tr])
        fit_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        p = m.predict_proba(X)[:, 1]
        pred_ms = 1000 * (time.perf_counter() - t0) / len(X)
        one = X.iloc[[0]]
        t0 = time.perf_counter()
        for _ in range(200):
            m.predict_proba(one)
        single_ms = 1000 * (time.perf_counter() - t0) / 200
        v = prf((p >= 0.5)[val & ref], allf[val & ref])
        w = prf((p >= 0.5)[win & ref], allf[win & ref])
        comp[name] = {"val_P": v["P"], "val_R": v["R"], "val_F1": v["F1"], "val_kappa": v["kappa"], "win_F1": w["F1"],
                      "known_humans>=0.5": int((p[kh] >= 0.5).sum()), "human_max": round(float(p[kh].max()), 3),
                      "bots>=0.5": int((p[bt] >= 0.5).sum()), "fit_s": round(fit_s, 1),
                      "batch_ms_per_session": round(pred_ms, 4), "single_session_ms": round(single_ms, 2)}
        if name == "xgboost_datacat_ml":
            xgb_model, p_xgb = m, p
    rules = (df["verdict"] == "BOT").to_numpy()
    comp["rules_reference"] = {"val_F1": prf(rules[val & ref], allf[val & ref])["F1"], "win_F1": prf(rules[win & ref], allf[win & ref])["F1"],
                               "known_humans_BOT": int((rules & kh).sum()), "bots_BOT": int((rules & bt).sum())}
    res["model_comparison"] = comp

    # ---------------- 2. conformal three-verdict thresholds
    cal = dev & evidence & (t >= CAL_START).to_numpy()
    tr_c = dev & evidence & (t < CAL_START).to_numpy()
    mc = xgb.XGBClassifier(**BASE, **BEST, random_state=42)
    mc.fit(X[tr_c], y[tr_c])
    pc = mc.predict_proba(X)[:, 1]
    hum_cal = pc[cal & (y == 0)]
    bot_cal = pc[cal & (y == 1)]
    # BOT only if p exceeds the (1-alpha) conformal quantile of teacher-HUMAN scores; HUMAN only if p is below the
    # alpha quantile of teacher-BOT scores; otherwise NGHI VAN.
    n_h, n_b = len(hum_cal), len(bot_cal)
    t_bot = float(np.quantile(hum_cal, min(1.0, np.ceil((n_h + 1) * (1 - ALPHA)) / n_h), method="higher"))
    t_hum = float(np.quantile(bot_cal, max(0.0, np.floor((n_b + 1) * ALPHA) / n_b - 1e-12), method="lower"))
    verdict = np.where(pc >= t_bot, "BOT", np.where(pc < t_hum, "HUMAN", "SUSPECT"))
    dc = df["verdict"].to_numpy()

    def dist(mask, v):
        return {k: {"share_%": round(100 * (mask & (v == k)).sum() / mask.sum(), 1),
                    "FP_flag_%": round(100 * allf[mask & (v == k) & ref].mean(), 1) if (mask & (v == k) & ref).sum() else None}
                for k in ("HUMAN", "SUSPECT", "BOT")}

    teacher_val = val & evidence
    res["conformal"] = {
        "alpha": ALPHA, "calibration_n": {"teacher_HUMAN": n_h, "teacher_BOT": n_b},
        "threshold_BOT": round(t_bot, 4), "threshold_HUMAN_below": round(t_hum, 4),
        "validation_error_vs_teacher": {
            "teacher_HUMAN_called_BOT_%": round(100 * ((verdict == "BOT") & teacher_val & (y == 0)).sum() / max((teacher_val & (y == 0)).sum(), 1), 2),
            "teacher_BOT_called_HUMAN_%": round(100 * ((verdict == "HUMAN") & teacher_val & (y == 1)).sum() / max((teacher_val & (y == 1)).sum(), 1), 2)},
        "window_ML": dist(win, verdict), "window_rules": dist(win, dc),
        "validation_ML": dist(val, verdict), "validation_rules": dist(val, dc),
        "known_humans": {v: int((kh & (verdict == v)).sum()) for v in ("HUMAN", "SUSPECT", "BOT")},
        "labeled_bots": {v: int((bt & (verdict == v)).sum()) for v in ("HUMAN", "SUSPECT", "BOT")},
    }

    # ---------------- 3. robustness: attacker hides one method's evidence (teacher-BOT sessions of the window)
    target = win & (y == 1) & evidence
    base_rec = float((p_xgb[target] >= 0.5).mean())
    rob = {"teacher_BOT_sessions": int(target.sum()), "recall_no_attack_%": round(100 * base_rec, 1)}
    neutral = X[tr & (y == 0)].median()
    for gname in ("1_signature", "2_specification", "3_liveness", "4_mouse_model"):
        cols = [c for c in feats if group_of(c) == gname]
        Xa = X[target].copy()
        Xa[cols] = np.tile(neutral[cols].to_numpy(), (len(Xa), 1))  # looks like a typical human on that method
        pa = xgb_model.predict_proba(Xa)[:, 1]
        rob[f"hide_{gname}"] = {"recall_%": round(100 * float((pa >= 0.5).mean()), 1)}
    for pair in (("1_signature", "2_specification"), ("2_specification", "3_liveness")):
        cols = [c for c in feats if group_of(c) in pair]
        Xa = X[target].copy()
        Xa[cols] = np.tile(neutral[cols].to_numpy(), (len(Xa), 1))
        pa = xgb_model.predict_proba(Xa)[:, 1]
        rob["hide_" + "+".join(pair)] = {"recall_%": round(100 * float((pa >= 0.5).mean()), 1)}
    res["robustness"] = rob

    # ---------------- 4. drift (PSI) between development and validation periods
    def psi(a, b, bins=10):
        a, b = a[~np.isnan(a)], b[~np.isnan(b)]
        if len(a) < 50 or len(b) < 50:
            return None
        qs = np.unique(np.quantile(a, np.linspace(0, 1, bins + 1)))
        if len(qs) < 3:
            return None
        ea = np.histogram(a, qs)[0] / len(a) + 1e-4
        eb = np.histogram(b, qs)[0] / len(b) + 1e-4
        return float(np.sum((eb - ea) * np.log(eb / ea)))

    drift = {}
    for c in feats:
        v = psi(X.loc[dev, c].to_numpy(), X.loc[val, c].to_numpy())
        if v is not None:
            drift[c] = round(v, 3)
    top = sorted(drift.items(), key=lambda kv: -kv[1])[:10]
    res["drift"] = {"n_features_tested": len(drift), "PSI>0.25": sum(v > 0.25 for v in drift.values()),
                    "PSI_0.1_0.25": sum(0.1 < v <= 0.25 for v in drift.values()), "top10": top,
                    "score_PSI": round(psi(p_xgb[dev], p_xgb[val]) or 0, 3),
                    "mobile_share_dev_%": round(100 * df.loc[dev, "is_mobile"].mean(), 1),
                    "mobile_share_val_%": round(100 * df.loc[val, "is_mobile"].mean(), 1)}

    # ---------------- 5. surrogate tree
    sur = DecisionTreeClassifier(max_depth=4, min_samples_leaf=200, random_state=42)
    Xs = X.fillna(-1)
    sur.fit(Xs[tr], (p_xgb[tr] >= 0.5).astype(int))
    fid = float((sur.predict(Xs[win]) == (p_xgb[win] >= 0.5)).mean())
    res["surrogate_tree"] = {"depth": 4, "fidelity_on_window_%": round(100 * fid, 1),
                             "rules": export_text(sur, feature_names=feats, decimals=2)}

    (OUT / "suite_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "surrogate_tree"}, ensure_ascii=False, indent=1))
    print("surrogate fidelity", res["surrogate_tree"]["fidelity_on_window_%"])
    print(res["surrogate_tree"]["rules"])


if __name__ == "__main__":
    main()
