"""Latency of the production shadow path (document_view-shaped doc -> features -> score + TreeSHAP), on 3,000 stored
documents with the production mouse models, single-threaded."""
import pathlib
import sys
import time

import numpy as np

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
import torch  # noqa: E402
from archive_reader import iter_docs  # noqa: E402

from core_ml.features.env_features import FEATURE_NAMES as ENV  # noqa: E402
from core_ml.features.mouse_features import STATISTICAL_FEATURE_NAMES  # noqa: E402
from core_ml.ml_shadow import ShadowScorer  # noqa: E402
from core_ml.models.behavioral_lstm import MouseTrajectoryLSTM  # noqa: E402
from core_ml.models.tabular_classifier import TabularBotClassifier  # noqa: E402

torch.set_num_threads(1)
w = REPO / "core_ml/weights"
lstm = MouseTrajectoryLSTM()
lstm.load_weights(str(w / "behavioral_lstm.pt"))
tab = TabularBotClassifier()
tab.load(str(w / "tabular_model.joblib"), expected_feature_names=list(ENV) + list(STATISTICAL_FEATURE_NAMES))
t0 = time.perf_counter()
scorer = ShadowScorer()
load_ms = 1000 * (time.perf_counter() - t0)
times, with_mouse = [], []
for i, (_, d) in enumerate(iter_docs(str(REPO.parent / "backups/datacat-2026-11-29/bot_detection-20261129-1126.archive.gz"), {"detection_results"})):
    if i % 21:
        continue
    t0 = time.perf_counter()
    scorer.score(d, lstm, tab)
    ms = 1000 * (time.perf_counter() - t0)
    (with_mouse if (d.get("mouse_stats") or {}).get("has_enough_data") else times).append(ms)
    if len(times) + len(with_mouse) >= 3000:
        break
a = np.array(times)
b = np.array(with_mouse) if with_mouse else np.array([np.nan])
print(f"model load {load_ms:.0f} ms | no mouse data: n={len(a)} median {np.median(a):.2f} ms p95 {np.percentile(a, 95):.2f}"
      f" | with mouse data: n={len(with_mouse)} median {np.nanmedian(b):.2f} ms p95 {np.nanpercentile(b, 95):.2f}")
