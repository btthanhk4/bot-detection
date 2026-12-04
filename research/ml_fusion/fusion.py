"""DATACAT-ML: turn the evidence rules into a trained probabilistic model.

1. Labeling functions (one per observation source) vote BOT / HUMAN / abstain.
2. A generative label model (Dawid-Skene EM) learns each source's accuracy without ground truth
   and gives every session a probabilistic label.
3. An XGBoost end model learns P(bot) from ~200 raw features of all four methods, using the
   probabilistic labels as soft targets.
Fingerprint is never used for training; it is only an external reference for evaluation.
Train: sessions before the rule set was finalised. Test: the validation period after it, plus labeled sessions.
"""
from __future__ import annotations

import json
import pathlib

import numpy as np
import pandas as pd
import xgboost as xgb

ROOT = pathlib.Path(__file__).resolve().parents[3]
DATA = ROOT / "backups/ml_fusion/sessions.pkl"
OUT = ROOT / "backups/ml_fusion"
TZ = "Asia/Ho_Chi_Minh"
WIN_START = pd.Timestamp("2026-11-13", tz=TZ)
SPLIT = pd.Timestamp("2026-11-20 01:30", tz=TZ)
WIN_END = pd.Timestamp("2026-11-26", tz=TZ)
SEED = 42

GROUPS = {
    "1_signature": ("det_", "sig_", "mk_", "sh_", "botd_"),
    "2_specification": ("fg_", "ct_", "n_contradictions", "fam_", "family_count", "cloud_vm", "wk_", "dr_PLUGINS",
                        "dr_TIMEZONE", "dr_CDP", "dr_NON_BROWSER", "dr_CLOUD", "dr_UNVERIFIED", "mr_AUDIO", "mr_PLATFORM",
                        "mr_HARDWARE", "mr_CLOUD", "fpr_", "is_mobile", "is_ios"),
    "3_liveness": ("tc_", "pc_", "mo_", "mos_", "pr_", "held_", "light_", "mh_", "ip_", "ps_", "ty_", "jp_",
                   "move_interval", "subframe", "ic_", "if_", "dr_RANDOM", "dr_FRAME", "dr_POINTER", "dr_SUBFRAME",
                   "mr_TOUCH", "mr_SYNTHETIC", "mr_SENSORS", "mr_EMULATOR", "mr_SHARED", "mr_INSTANT"),
    "4_mouse_model": ("mm_", "mst_", "rs_"),
}
META = {"created_at", "site", "verdict", "decision_basis", "verdict_mapped", "fp_has_ref", "fp_status", "fp_bot",
        "fp_bot_raw", "fp_tampering", "fp_anti_detect", "label", "t"}


def group_of(col: str) -> str | None:
    for gname, prefixes in GROUPS.items():
        if any(col.startswith(p) for p in prefixes):
            return gname
    return None


# ---------------------------------------------------------------- labeling functions
def labeling_functions(df: pd.DataFrame) -> pd.DataFrame:
    A = -1
    f = lambda c: df[c].fillna(0) if c in df else pd.Series(0, index=df.index)  # noqa: E731
    any_of = lambda cols: np.logical_or.reduce([f(c) > 0 for c in cols])  # noqa: E731
    L = pd.DataFrame(index=df.index)
    sig = any_of(["mk_webdriver", "mk_declared_bot_ua", "mk_chromeDriverGlobal", "mk_declared_headless_ua",
                  "mk_playwrightGlobals", "mk_signature_agent", "det_webdriver", "det_chromeDriverGlobal",
                  "det_headlessUa", "sh_PAGE_HEADLESS_UA"])
    L["lf_signature"] = np.where(sig, 1, A)
    L["lf_self_identity"] = np.where(any_of(["fg_UA_API_MISMATCH", "fg_ANACHRONISTIC_UA", "fg_UA_POINTER_MISMATCH",
                                             "fg_MODEL_MEMORY_MISMATCH", "fg_DESKTOP_FONTS"]), 1, A)
    L["lf_exec_context"] = np.where(any_of(["fg_WEBDRIVER_TAMPERED", "fg_PLATFORM_SPOOFED", "fg_SERVER_CPU"]), 1, A)
    L["lf_environment"] = np.where(f("family_count") >= 3, 1, A)
    L["lf_network"] = np.where(any_of(["fg_TLS_STACK_MISMATCH", "dr_NON_BROWSER_REQUEST", "cloud_vm"]), 1, A)
    touch_fake = (f("tc_zero_time_taps") >= 2) | (f("tc_synthetic_contact_gestures") > 0) | (f("tc_autoclick_taps") > 0)
    L["lf_touch_fake"] = np.where(touch_fake, 1, A)
    L["lf_touch_real"] = np.where((f("is_mobile") > 0) & (f("tc_gestures") >= 1) & ~touch_fake, 0, A)
    L["lf_sensor_fake"] = np.where(any_of(["pc_SYNTHETIC_MOTION", "mr_SENSORS_UNAVAILABLE", "mr_EMULATOR",
                                           "mr_SHARED_SENSOR_SIGNATURE"]), 1, A)
    L["lf_held"] = np.where(f("held_eligible") > 0, 0, A)
    L["lf_pointer_mech"] = np.where(any_of(["dr_RANDOM_POINTER_JUMPS", "dr_FRAME_LOCKED_POINTER", "dr_POINTER_API_TAMPERED",
                                            "dr_SUBFRAME_POINTER_BURST", "ip_zero_pressure_presses"]), 1, A)
    mm = (df["mm_lstm"].astype(float) + df["mm_tabular"].astype(float)) / 2
    enough = f("mm_enough") > 0
    L["lf_mouse_model"] = np.where(enough & (mm >= 0.9), 1, np.where(enough & (mm <= 0.2), 0, A))
    return L.astype(int)


# ---------------------------------------------------------------- generative label model
def dawid_skene(L: np.ndarray, iters: int = 200, tol: float = 1e-7):
    """Binary Dawid-Skene with abstains. L: n x m in {-1, 0, 1}. Returns P(y=1), class prior, per-LF confusion."""
    n, m = L.shape
    votes = (L == 1).sum(1) - (L == 0).sum(1)
    p = np.where(votes > 0, 0.9, np.where(votes < 0, 0.1, 0.5))  # init: majority vote
    eps = 1e-6
    for _ in range(iters):
        prior = p.mean()
        theta = np.zeros((m, 2, 3))  # [lf, y, outcome(abstain,0,1)]
        for j in range(m):
            for y, w in ((1, p), (0, 1 - p)):
                for k, o in enumerate((-1, 0, 1)):
                    theta[j, y, k] = (w * (L[:, j] == o)).sum() + eps
                theta[j, y] /= theta[j, y].sum()
        log1 = np.log(prior) + sum(np.log(theta[j, 1, L[:, j] + 1]) for j in range(m))
        log0 = np.log(1 - prior) + sum(np.log(theta[j, 0, L[:, j] + 1]) for j in range(m))
        p_new = 1 / (1 + np.exp(log0 - log1))
        if np.abs(p_new - p).max() < tol:
            p = p_new
            break
        p = p_new
    return p, prior, theta


def accuracy_label_model(L: np.ndarray, iters: int = 500, tol: float = 1e-8, lo: float = 0.55, hi: float = 0.995,
                         prior: float = 0.5):
    """Snorkel-style label model: LF j, when it votes, is correct with probability alpha_j (class-independent);
    abstaining carries no information. alpha_j is constrained to (lo, hi), i.e. better than random.
    Posterior log-odds = logit(prior) + sum over voting LFs of +/- log(alpha_j / (1 - alpha_j))."""
    n, m = L.shape
    voted = L != -1
    sign = np.where(L == 1, 1.0, np.where(L == 0, -1.0, 0.0))
    alpha = np.full(m, 0.8)
    p = np.full(n, 0.5)
    for _ in range(iters):
        w = np.log(alpha / (1 - alpha))
        z = np.log(prior / (1 - prior)) + sign @ w
        p_new = 1 / (1 + np.exp(-z))
        # M-step
        agree = np.where(L == 1, p_new[:, None], np.where(L == 0, 1 - p_new[:, None], 0.0))
        alpha_new = np.clip(agree.sum(0) / np.maximum(voted.sum(0), 1), lo, hi)
        delta = max(np.abs(p_new - p).max(), np.abs(alpha_new - alpha).max())
        p, alpha = p_new, alpha_new
        if delta < tol:
            break
    return p, prior, alpha


# ---------------------------------------------------------------- metrics
def prf(pred: np.ndarray, ref: np.ndarray):
    tp = int((pred & ref).sum())
    fp = int((pred & ~ref).sum())
    fn = int((~pred & ref).sum())
    tn = int((~pred & ~ref).sum())
    P = tp / (tp + fp) if tp + fp else float("nan")
    R = tp / (tp + fn) if tp + fn else float("nan")
    F = 2 * P * R / (P + R) if P + R else float("nan")
    n = tp + fp + fn + tn
    po = (tp + tn) / n
    pe = ((tp + fp) * (tp + fn) + (fn + tn) * (fp + tn)) / n**2
    kappa = (po - pe) / (1 - pe) if pe < 1 else float("nan")
    return {"P": round(100 * P, 1), "R": round(100 * R, 1), "F1": round(100 * F, 1), "agree": round(100 * po, 1),
            "kappa": round(kappa, 3), "n": n}


def main():
    df = pd.read_pickle(DATA)
    t = pd.to_datetime(df["created_at"])
    t = t.dt.tz_localize("UTC") if t.dt.tz is None else t
    df["t"] = t.dt.tz_convert(TZ)
    feats = [c for c in df.columns if c not in META and group_of(c)]
    unassigned = [c for c in df.columns if c not in META and not group_of(c)]
    X = df[feats].astype(float)

    L = labeling_functions(df)
    labeled = df["label"].notna()
    train_m = (df["t"] < SPLIT) & ~labeled
    test_m = (df["t"] >= SPLIT) & (df["t"] < WIN_END) & ~labeled
    window_m = (df["t"] >= WIN_START) & (df["t"] < WIN_END) & ~labeled

    # label model fitted on training sessions only
    Ltr = L[train_m].to_numpy()
    PRIOR = float(__import__("os").environ.get("LM_PRIOR", "0.5"))
    p_tr, prior, alpha = accuracy_label_model(Ltr, prior=PRIOR)
    lf_report = {}
    for j, name in enumerate(L.columns):
        cov = float((Ltr[:, j] != -1).mean())
        lf_report[name] = {"coverage_%": round(100 * cov, 1), "learned_accuracy": round(float(alpha[j]), 3),
                           "log_odds_weight": round(float(np.log(alpha[j] / (1 - alpha[j]))), 2)}

    covered = (Ltr != -1).any(1)
    Xtr, ytr = X[train_m][covered], p_tr[covered]

    params = dict(n_estimators=300, max_depth=6, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
                  reg_alpha=0.1, reg_lambda=1.0, objective="binary:logistic", random_state=SEED, n_jobs=4,
                  tree_method="hist")

    def fit(cols):
        m = xgb.XGBRegressor(**params)
        m.fit(Xtr[cols], ytr)
        return m

    model = fit(feats)
    df["p_ml"] = model.predict(X[feats])

    # contribution per method: total gain share
    booster = model.get_booster()
    gain = booster.get_score(importance_type="total_gain")
    gsum = {}
    for c, v in gain.items():
        gsum[group_of(c)] = gsum.get(group_of(c), 0) + v
    tot = sum(gsum.values())
    gain_share = {k: round(100 * v / tot, 1) for k, v in sorted(gsum.items())}

    def evaluate(mask, p, thr=0.5):
        d = df[mask]
        pred = (p[mask] >= thr)
        ref = d["fp_has_ref"] == 1
        all_flags = ((d["fp_bot"] + d["fp_tampering"] + d["fp_anti_detect"]) > 0).to_numpy()
        bot_only = (d["fp_bot"] > 0).to_numpy()
        return {"all_flags": prf(pred[ref.to_numpy()], all_flags[ref.to_numpy()]),
                "bot_only": prf(pred[ref.to_numpy()], bot_only[ref.to_numpy()]),
                "bot_rate_%": round(100 * pred.mean(), 1)}

    datacat_bot = (df["verdict"] == "BOT").to_numpy().astype(float)
    res = {"train_sessions": int(train_m.sum()), "train_covered": int(covered.sum()), "label_model_prior_bot": round(float(prior), 3),
           "labeling_functions": lf_report, "gain_share_%": gain_share, "n_features": len(feats),
           "features_per_group": {g: sum(group_of(c) == g for c in feats) for g in GROUPS}, "unassigned": unassigned}
    for name, mask in (("validation_20_25", test_m), ("window_13_25", window_m)):
        res[name] = {"ML_p>=0.5": evaluate(mask, df["p_ml"].to_numpy()),
                     "ML_p>=0.9": evaluate(mask, df["p_ml"].to_numpy(), 0.9),
                     "DATACAT_rules": evaluate(mask, datacat_bot)}
    # agreement ML vs DATACAT
    w = window_m.to_numpy()
    res["agreement_ML_vs_DATACAT_window"] = prf((df["p_ml"].to_numpy() >= 0.5)[w], datacat_bot[w].astype(bool))

    # labeled sessions (never used in training)
    lab = {}
    for src in ["known_human", "controlled_bot", "provider_claim"]:
        m = (df["label"] == src).to_numpy()
        pv = df.loc[m, "p_ml"].to_numpy()
        lab[src] = {"n": int(m.sum()), ">=0.5": int((pv >= 0.5).sum()), ">=0.9": int((pv >= 0.9).sum()),
                    "max_p": round(float(pv.max()), 3), "median_p": round(float(np.median(pv)), 3),
                    "DATACAT_BOT": int((df.loc[m, "verdict"] == "BOT").sum())}
    res["labeled"] = lab

    # ablation: drop one method's features
    abl = {}
    for gname in GROUPS:
        cols = [c for c in feats if group_of(c) != gname]
        mdl = fit(cols)
        p = mdl.predict(X[cols])
        e = evaluate(window_m, p)
        kh = (df["label"] == "known_human").to_numpy()
        bt = df["label"].isin(["controlled_bot", "provider_claim"]).to_numpy()
        abl[f"without_{gname}"] = {"all_flags_F1": e["all_flags"]["F1"], "all_flags_R": e["all_flags"]["R"],
                                   "bot_only_P": e["bot_only"]["P"], "bot_rate_%": e["bot_rate_%"],
                                   "known_human_>=0.5": int((p[kh] >= 0.5).sum()), "labeled_bots_>=0.5": int((p[bt] >= 0.5).sum())}
    res["ablation"] = abl

    (OUT / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    model.save_model(str(OUT / "datacat_ml_xgb.json"))
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
