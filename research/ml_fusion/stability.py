"""Seed stability (5 seeds) and the three-verdict mapping of DATACAT-ML (thresholds fixed a priori: BOT >= 0.9,
NGHI VAN 0.5-0.9, HUMAN < 0.5). Aggregates only."""
import json
import pathlib

import numpy as np
import xgboost as xgb
from distill import PARAMS, load
from fusion import META, SPLIT, WIN_END, WIN_START, group_of, prf

OUT = pathlib.Path(__file__).resolve().parents[3] / "backups/ml_fusion"
df = load()
feats = [c for c in df.columns if c not in META and group_of(c)]
labeled = df["label"].notna()
tr = (df["t"] < SPLIT) & ~labeled & df["verdict"].isin(["BOT", "HUMAN"]) & (df["verdict_mapped"] == 0)
y = (df.loc[tr, "verdict"] == "BOT").astype(int)
val = ((df["t"] >= SPLIT) & (df["t"] < WIN_END) & ~labeled).to_numpy()
win = ((df["t"] >= WIN_START) & (df["t"] < WIN_END) & ~labeled).to_numpy()
ref = (df["fp_has_ref"] == 1).to_numpy()
allf = ((df["fp_bot"] + df["fp_tampering"] + df["fp_anti_detect"]) > 0).to_numpy()
kh = (df["label"] == "known_human").to_numpy()
bt = df["label"].isin(["controlled_bot", "provider_claim"]).to_numpy()

runs, probs = [], []
for seed in (42, 7, 13, 21, 99):
    m = xgb.XGBClassifier(**{**PARAMS, "random_state": seed})
    m.fit(df.loc[tr, feats].astype(float), y)
    p = m.predict_proba(df[feats].astype(float))[:, 1]
    probs.append(p)
    v = prf((p >= 0.5)[val & ref], allf[val & ref])
    w = prf((p >= 0.5)[win & ref], allf[win & ref])
    runs.append({"seed": seed, "val_P": v["P"], "val_R": v["R"], "val_F1": v["F1"], "val_kappa": v["kappa"],
                 "win_F1": w["F1"], "humans>=0.5": int((p[kh] >= 0.5).sum()), "human_max": round(float(p[kh].max()), 3),
                 "bots>=0.5": int((p[bt] >= 0.5).sum())})
summary = {k: (round(float(np.mean([r[k] for r in runs])), 2), round(float(np.std([r[k] for r in runs])), 2))
           for k in runs[0] if k != "seed"}

p = probs[0]
verdict = np.where(p >= 0.9, "BOT", np.where(p >= 0.5, "SUSPECT", "HUMAN"))
three = {}
for name, m in (("window_13_25", win), ("validation_20_25", val)):
    d = {}
    for v in ("HUMAN", "SUSPECT", "BOT"):
        mk = m & (verdict == v)
        d[v] = {"share_%": round(100 * mk.sum() / m.sum(), 1),
                "FP_flag_rate_%": round(100 * allf[mk & ref].mean(), 1) if (mk & ref).sum() else None}
    dc = df["verdict"].to_numpy()
    d["DATACAT_rules"] = {v: {"share_%": round(100 * (m & (dc == v)).sum() / m.sum(), 1),
                              "FP_flag_rate_%": round(100 * allf[m & (dc == v) & ref].mean(), 1)} for v in ("HUMAN", "SUSPECT", "BOT")}
    three[name] = d
site_rates = {}
for s in ("downloader", "spin"):
    m = win & (df["site"] == s).to_numpy()
    site_rates[s] = {"ML_BOT_%": round(100 * (m & (verdict == "BOT")).sum() / m.sum(), 1),
                     "ML_SUSPECT_%": round(100 * (m & (verdict == "SUSPECT")).sum() / m.sum(), 1),
                     "rules_BOT_%": round(100 * (m & (df["verdict"] == "BOT").to_numpy()).sum() / m.sum(), 1)}
res = {"seeds": runs, "mean_sd": summary, "three_verdicts": three, "by_site": site_rates}
(OUT / "stability_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(res, ensure_ascii=False, indent=1))
