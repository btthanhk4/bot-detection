# ruff: noqa: E402
"""Re-score the mouse models on EVERY session from its stored trajectory, so the scores no longer depend on
whether the rules decided first (removes the pipeline leak). Uses the production weights in core_ml/weights.
Writes backups/ml_fusion/mouse_rescored.pkl aligned with sessions.pkl row order.
"""
from __future__ import annotations

import pathlib
import sys

import numpy as np
import pandas as pd

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from archive_reader import iter_docs  # noqa: E402

from core_ml.features.env_features import (
    FEATURE_NAMES as ENV_FEATURE_NAMES,  # noqa: E402
)
from core_ml.features.env_features import extract_env_vector  # noqa: E402
from core_ml.features.mouse_features import (  # noqa: E402
    STATISTICAL_FEATURE_NAMES,
    compute_statistical_features,
    extract_mouse_stat_vector,
    extract_sequential_chunks,
    records_to_chunks,
    sanitize_mouse_records,
)
from core_ml.models.behavioral_lstm import MouseTrajectoryLSTM  # noqa: E402
from core_ml.models.tabular_classifier import TabularBotClassifier  # noqa: E402

ROOT = REPO.parent
ARCHIVE = ROOT / "backups/datacat-2026-11-29/bot_detection-20261129-1126.archive.gz"
OUT = ROOT / "backups/ml_fusion/mouse_rescored.pkl"


def main():
    w = REPO / "core_ml/weights"
    lstm = MouseTrajectoryLSTM()
    assert lstm.load_weights(str(w / "behavioral_lstm.pt")), "lstm weights"
    tab = TabularBotClassifier()
    assert tab.load(str(w / "tabular_model.joblib"), expected_feature_names=list(ENV_FEATURE_NAMES) + list(STATISTICAL_FEATURE_NAMES)), "tabular"
    rows = []
    for _, d in iter_docs(str(ARCHIVE), {"detection_results"}):
        recs = [r for r in (d.get("mouse_trajectory") or []) if isinstance(r, dict) and r.get("source") != "touch"]
        valid = sanitize_mouse_records(recs)
        chunks = records_to_chunks(valid, chunk_size=24, stride=12)
        r = {"rs_enough": int(bool(chunks)), "rs_lstm": np.nan, "rs_lstm_tail": np.nan, "rs_tabular": np.nan}
        if chunks:
            mean, tail = lstm.predict_session_scores(extract_sequential_chunks(chunks))
            r["rs_lstm"], r["rs_lstm_tail"] = float(mean), float(tail)
            env = extract_env_vector(d.get("fingerprint") or {}, d.get("botd") or {})
            stats = compute_statistical_features(valid)
            r["rs_tabular"] = float(tab.predict_proba(np.concatenate([env, extract_mouse_stat_vector(stats)])))
        rows.append(r)
    df = pd.DataFrame(rows)
    df.to_pickle(OUT)
    print("rows", len(df), "scored", int(df.rs_enough.sum()))


if __name__ == "__main__":
    main()
