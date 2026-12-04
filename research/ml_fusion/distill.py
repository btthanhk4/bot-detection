"""DATACAT-ML (distillation): an XGBoost model over the raw features of all four methods, trained on the
evidence-based verdicts of the rule policy (teacher) from the period before the rule set was finalised.

Two feature sets:
  full  - every feature, including stored rule-code indicators;
  raw   - raw measurements only (rule-code indicators removed), to see whether the model learns from raw signals.
Evaluation (never used in training): validation period after finalisation, sessions the rules left undecided
(NGHI VẤN or three-verdict mapped), and the labeled sessions (62 humans, 33 bots). Fingerprint is only a reference.
"""
from __future__ import annotations

import json
import pathlib

import numpy as np
import pandas as pd
import xgboost as xgb
from fusion import GROUPS, META, SEED, SPLIT, TZ, WIN_END, WIN_START, group_of, prf

ROOT = pathlib.Path(__file__).resolve().parents[3]
DATA = ROOT / "backups/ml_fusion/sessions.pkl"
OUT = ROOT / "backups/ml_fusion"
RULE_CODE_PREFIXES = ("fg_", "ct_", "n_contradictions", "dr_", "mr_", "pc_", "mk_", "sh_", "held_", "light_",
                      "jp_random_jumps", "botd_")

PARAMS = dict(n_estimators=300, max_depth=6, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
              reg_alpha=0.1, reg_lambda=1.0, objective="binary:logistic", random_state=SEED, n_jobs=4,
              tree_method="hist", eval_metric="logloss")


def load():
    df = pd.read_pickle(DATA)
    t = pd.to_datetime(df["created_at"])
    t = t.dt.tz_localize("UTC") if t.dt.tz is None else t
    df["t"] = t.dt.tz_convert(TZ)
    # pipeline-dependent mouse outputs are scored only when the rules have not decided: replace them with
    # scores re-computed on every session from the stored trajectory (rescore_mouse.py)
    rs = pd.read_pickle(ROOT / "backups/ml_fusion/mouse_rescored.pkl")
    assert len(rs) == len(df)
    df = df.drop(columns=["mm_lstm", "mm_lstm_tail", "mm_tabular", "mm_enough", "mm_disagree"])
    return pd.concat([df.reset_index(drop=True), rs.reset_index(drop=True)], axis=1)


def fp_refs(d):
    ref = (d["fp_has_ref"] == 1).to_numpy()
    allf = ((d["fp_bot"] + d["fp_tampering"] + d["fp_anti_detect"]) > 0).to_numpy()
    boto = (d["fp_bot"] > 0).to_numpy()
    return ref, allf, boto


def run(df, feats, tag):
    labeled = df["label"].notna()
    before = (df["t"] < SPLIT) & ~labeled
    evidence = df["verdict"].isin(["BOT", "HUMAN"]) & (df["verdict_mapped"] == 0)
    tr = before & evidence
    y = (df.loc[tr, "verdict"] == "BOT").astype(int)
    model = xgb.XGBClassifier(**PARAMS)
    model.fit(df.loc[tr, feats].astype(float), y)
    p = model.predict_proba(df[feats].astype(float))[:, 1]
    out = {"tag": tag, "n_features": len(feats), "train_n": int(tr.sum()), "train_bot_share_%": round(100 * y.mean(), 1)}

    gain = model.get_booster().get_score(importance_type="total_gain")
    gs = {}
    for c, v in gain.items():
        gs[group_of(c)] = gs.get(group_of(c), 0) + v
    tot = sum(gs.values())
    out["gain_share_%"] = {k: round(100 * v / tot, 1) for k, v in sorted(gs.items())}
    top = sorted(gain.items(), key=lambda kv: -kv[1])[:12]
    out["top_features"] = [(c, group_of(c), round(100 * v / sum(gain.values()), 1)) for c, v in top]

    val = (df["t"] >= SPLIT) & (df["t"] < WIN_END) & ~labeled
    win = (df["t"] >= WIN_START) & (df["t"] < WIN_END) & ~labeled
    for name, m in (("validation_20_25", val), ("window_13_25", win)):
        d = df[m]
        pm = p[m.to_numpy()]
        ref, allf, boto = fp_refs(d)
        dc = (d["verdict"] == "BOT").to_numpy()
        ml = pm >= 0.5
        out[name] = {
            "ML": {"all": prf(ml[ref], allf[ref]), "bot_only": prf(ml[ref], boto[ref]), "BOT_rate_%": round(100 * ml.mean(), 1)},
            "DATACAT": {"all": prf(dc[ref], allf[ref]), "bot_only": prf(dc[ref], boto[ref]), "BOT_rate_%": round(100 * dc.mean(), 1)},
            "ML_vs_DATACAT_evidence": prf(ml[(d["verdict_mapped"] == 0).to_numpy() & (d["verdict"] != "SUSPECT").to_numpy()],
                                          dc[(d["verdict_mapped"] == 0).to_numpy() & (d["verdict"] != "SUSPECT").to_numpy()]),
        }
    # where the rules did not decide: does the model's score separate Fingerprint-flagged sessions?
    und = win & ((df["verdict"] == "SUSPECT") | (df["verdict_mapped"] == 1))
    d = df[und]
    pm = p[und.to_numpy()]
    ref, allf, boto = fp_refs(d)
    rows = {}
    for lo, hi in ((0, 0.1), (0.1, 0.5), (0.5, 0.9), (0.9, 1.01)):
        b = (pm >= lo) & (pm < hi)
        rows[f"p[{lo},{hi})"] = {"n": int(b.sum()), "with_ref": int((b & ref).sum()),
                                  "FP_flag_rate_%": round(100 * allf[b & ref].mean(), 1) if (b & ref).sum() else None}
    out["undecided_by_rules"] = {"n": int(und.sum()), "by_ML_score": rows}
    lab = {}
    for src in ["known_human", "controlled_bot", "provider_claim"]:
        mk = (df["label"] == src).to_numpy()
        pv = p[mk]
        lab[src] = {"n": int(mk.sum()), "ML>=0.5": int((pv >= 0.5).sum()), "max": round(float(pv.max()), 3),
                    "median": round(float(np.median(pv)), 3), "DATACAT_BOT": int((df.loc[mk, "verdict"] == "BOT").sum())}
    out["labeled"] = lab
    return out, model, p


def main():
    df = load()
    all_feats = [c for c in df.columns if c not in META and group_of(c)]
    raw_feats = [c for c in all_feats if not c.startswith(RULE_CODE_PREFIXES)]
    results = {}
    for tag, feats in (("full", all_feats), ("raw", raw_feats)):
        res, model, p = run(df, feats, tag)
        abl = {}
        for gname in GROUPS:
            cols = [c for c in feats if group_of(c) != gname]
            r2, _, _ = run(df, cols, f"{tag}-without-{gname}")
            v = r2["window_13_25"]
            abl[gname] = {"F1_all": v["ML"]["all"]["F1"], "R_all": v["ML"]["all"]["R"], "P_bot_only": v["ML"]["bot_only"]["P"],
                          "BOT_rate_%": v["ML"]["BOT_rate_%"], "agree_with_DATACAT_%": v["ML_vs_DATACAT_evidence"]["agree"],
                          "humans>=0.5": r2["labeled"]["known_human"]["ML>=0.5"],
                          "bots>=0.5": r2["labeled"]["controlled_bot"]["ML>=0.5"] + r2["labeled"]["provider_claim"]["ML>=0.5"]}
        res["ablation_without"] = abl
        results[tag] = res
        model.save_model(str(OUT / f"datacat_ml_{tag}.json"))
    (OUT / "distill_results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    for tag, r in results.items():
        print(f"######## {tag}: {r['n_features']} features, train {r['train_n']} ({r['train_bot_share_%']}% BOT)")
        print("gain share", r["gain_share_%"])
        print("top", r["top_features"][:8])
        for w in ("validation_20_25", "window_13_25"):
            x = r[w]
            for k in ("ML", "DATACAT"):
                a, b = x[k]["all"], x[k]["bot_only"]
                print(f"  {w} {k:8s} all P/R/F1 {a['P']}/{a['R']}/{a['F1']} k={a['kappa']} | bot P/R/F1 {b['P']}/{b['R']}/{b['F1']} | BOT {x[k]['BOT_rate_%']}%")
            print(f"  {w} ML vs DATACAT evidence verdicts: agree {x['ML_vs_DATACAT_evidence']['agree']}% k={x['ML_vs_DATACAT_evidence']['kappa']}")
        print("  undecided:", r["undecided_by_rules"])
        print("  labeled:", r["labeled"])
        for g, v in r["ablation_without"].items():
            print("  without", g, v)


if __name__ == "__main__":
    main()
