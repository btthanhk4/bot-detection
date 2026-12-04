"""Train/serve parity: the production feature builder (core_ml.ml_shadow) on all 64,171 stored documents must give
the same probability as the research pipeline (extract.py + rescore_mouse.py + final model)."""
import pathlib
import sys

import numpy as np
import xgboost as xgb

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from archive_reader import iter_docs  # noqa: E402
from distill import load  # noqa: E402
from fusion import META, group_of  # noqa: E402

from core_ml.features.env_features import FEATURE_NAMES as ENV  # noqa: E402
from core_ml.features.mouse_features import STATISTICAL_FEATURE_NAMES  # noqa: E402
from core_ml.ml_shadow import ShadowScorer, features  # noqa: E402
from core_ml.models.behavioral_lstm import MouseTrajectoryLSTM  # noqa: E402
from core_ml.models.tabular_classifier import TabularBotClassifier  # noqa: E402

ROOT = REPO.parent
w = REPO / "core_ml/weights"
lstm = MouseTrajectoryLSTM()
assert lstm.load_weights(str(w / "behavioral_lstm.pt"))
tab = TabularBotClassifier()
assert tab.load(str(w / "tabular_model.joblib"), expected_feature_names=list(ENV) + list(STATISTICAL_FEATURE_NAMES))
scorer = ShadowScorer()

rows = []
for _, d in iter_docs(str(ROOT / "backups/datacat-2026-11-29/bot_detection-20261129-1126.archive.gz"), {"detection_results"}):
    rows.append(scorer.vector(features(d, lstm, tab))[0])
Xrt = np.vstack(rows)
p_rt = scorer.booster.predict(xgb.DMatrix(Xrt, feature_names=scorer.feature_names, missing=np.nan))

df = load()
feats = [c for c in df.columns if c not in META and group_of(c)]
assert feats == scorer.feature_names, "feature order differs"
m = xgb.XGBClassifier()
m.load_model(str(ROOT / "backups/ml_fusion/datacat_ml_final.json"))
p_rs = m.predict_proba(df[feats].astype(float))[:, 1]

diff = np.abs(p_rt - p_rs)
feat_diff = np.nanmax(np.abs(np.where(np.isnan(Xrt), 0, Xrt) - np.where(np.isnan(df[feats].to_numpy(float)), 0, df[feats].to_numpy(float))), axis=0)
nan_mismatch = (np.isnan(Xrt) != np.isnan(df[feats].to_numpy(float))).sum(0)
bad = [(f, float(fd), int(nm)) for f, fd, nm in zip(feats, feat_diff, nan_mismatch) if fd > 1e-4 or nm > 0]
print("docs", len(p_rt), "max |p diff|", float(diff.max()), "mean", float(diff.mean()))
print("verdict flips at 0.5:", int(((p_rt >= 0.5) != (p_rs >= 0.5)).sum()), "at 0.9:", int(((p_rt >= 0.9) != (p_rs >= 0.9)).sum()))
print("features differing:", bad[:20])
