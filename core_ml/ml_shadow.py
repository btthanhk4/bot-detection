"""DATACAT-ML shadow scorer (research model, does NOT change any verdict).

A gradient-boosted model (XGBoost) over ~220 measurements of the four detection methods: automation traces,
specification contradictions, liveness of the device and input, and the mouse models. It was distilled offline
from the rule policy's evidence-based verdicts (research/ml_fusion, model card in core_ml/shadow/). In production
it only records, next to the rule verdict, a probability, a three-verdict reading and the measurements that moved
the probability most (TreeSHAP), so its behaviour on live traffic can be compared with the rules.

The feature view is built from the same document shape that save_detection_result stores (breakdown, fingerprint,
botd, mouse_stats, mouse_trajectory), which is the shape the model was trained on.
"""
from __future__ import annotations

import logging
import math
import os
import re
import threading

import numpy as np

from core_ml.features.env_features import extract_env_vector
from core_ml.features.mouse_features import (
    MAX_MOUSE_RECORDS,
    compute_statistical_features,
    extract_mouse_stat_vector,
    extract_sequential_chunks,
    records_to_chunks,
    sanitize_mouse_records,
)

logger = logging.getLogger(__name__)

SHADOW_VERSION = "datacat-ml-2.0"
MODEL_PATH = os.path.join(os.path.dirname(__file__), "shadow", "datacat_ml_v2.json")
T_BOT, T_SUSPECT = 0.9, 0.5

FORGERY = ["WEBDRIVER_TAMPERED", "SERVER_CPU", "UA_POINTER_MISMATCH", "PLATFORM_SPOOFED", "UA_API_MISMATCH",
           "DESKTOP_FONTS", "ANACHRONISTIC_UA", "MODEL_MEMORY_MISMATCH", "TLS_STACK_MISMATCH"]
CONTRA_EXTRA = ["ENVIRONMENT_EVIDENCE", "ZERO_TIME_TAPS", "CLIENT_HINTS", "GPU", "HEADLESS_ENV"]
FAMILIES = ["GPU", "NATIVE_PATCH", "HTTP", "CONTEXT", "HEADLESS_ENV", "CDP", "CLIENT_HINTS", "PERMISSION", "NETWORK"]
DESKTOP = ["PLUGINS_EMPTY", "RANDOM_POINTER_JUMPS", "UNVERIFIED_PAGE_LOAD", "CDP_ATTACHED", "TIMEZONE_MISMATCH",
           "NON_BROWSER_REQUEST", "FRAME_LOCKED_POINTER", "POINTER_API_TAMPERED", "CLOUD_SOFTWARE_GPU", "SUBFRAME_POINTER_BURST"]
MOBILE_RISK = ["AUDIO_NOVEL", "TOUCH_FLAGS", "SYNTHETIC_MOTION", "PLATFORM_CONTRADICTION", "HARDWARE",
               "SENSORS_UNAVAILABLE", "EMULATOR", "SHARED_SENSOR_SIGNATURE", "CLOUD_IP", "INSTANT_TOUCH"]
MARKERS = ["detectors.webdriver", "server.declared_bot_ua", "detectors.chromeDriverGlobal",
           "server.declared_headless_ua", "signals.playwrightGlobals", "server.signature_agent"]
SHADOW_SIGNALS = ["PAGE_UA_HINTS_OS_MISMATCH", "WORKER_UA_HINTS_OS_MISMATCH", "PAGE_HEADLESS_CLIENT_HINTS",
                  "WORKER_HEADLESS_CLIENT_HINTS", "WORKER_HEADLESS_UA", "PAGE_HEADLESS_UA", "PAGE_WORKER_OS_MISMATCH"]
PRESENCE = ["NOT_VIEWED", "SYNTHETIC_MOTION", "CH_EMULATOR", "INSTANT_TOUCH"]
MOBILE_UA = re.compile(r"Mobi|Android|iPhone|iPad|iPod", re.I)

# Method of each feature, for the explanation (same grouping as the research code).
GROUPS = {
    "signature": ("det_", "sig_", "mk_", "sh_", "botd_"),
    "specification": ("fg_", "ct_", "n_contradictions", "fam_", "family_count", "cloud_vm", "wk_", "dr_PLUGINS",
                      "dr_TIMEZONE", "dr_CDP", "dr_NON_BROWSER", "dr_CLOUD", "dr_UNVERIFIED", "mr_AUDIO", "mr_PLATFORM",
                      "mr_HARDWARE", "mr_CLOUD", "fpr_", "is_mobile", "is_ios"),
    "liveness": ("tc_", "pc_", "mo_", "mos_", "pr_", "held_", "light_", "mh_", "ip_", "ps_", "ty_", "jp_",
                 "move_interval", "subframe", "ic_", "if_", "dr_RANDOM", "dr_FRAME", "dr_POINTER", "dr_SUBFRAME",
                 "mr_TOUCH", "mr_SYNTHETIC", "mr_SENSORS", "mr_EMULATOR", "mr_SHARED", "mr_INSTANT"),
    "mouse_model": ("mm_", "mst_", "rs_"),
}


def method_of(feature: str) -> str:
    for name, prefixes in GROUPS.items():
        if feature.startswith(prefixes):
            return name
    return "other"


def _g(d, path, default=None):
    for k in path.split("."):
        if not isinstance(d, dict):
            return default
        d = d.get(k)
    return default if d is None else d


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else math.nan


def document_view(telemetry: dict, analysis: dict) -> dict:
    """The fields save_detection_result stores, computed the same way, for one snapshot."""
    telemetry = telemetry if isinstance(telemetry, dict) else {}
    analysis = analysis if isinstance(analysis, dict) else {}
    mouse = telemetry.get("mouse") if isinstance(telemetry.get("mouse"), dict) else {}
    records = mouse.get("records") or mouse.get("trajectory") or []
    records = records if isinstance(records, list) else []
    sanitized = sanitize_mouse_records(records, max_records=MAX_MOUSE_RECORDS)
    inference = sanitize_mouse_records([r for r in records if isinstance(r, dict) and r.get("source") != "touch"],
                                       max_records=MAX_MOUSE_RECORDS)
    stats = compute_statistical_features(inference)
    stats["chunks_count"] = len(records_to_chunks(inference))
    stats["has_enough_data"] = stats["chunks_count"] > 0
    return {"breakdown": analysis.get("breakdown") or {}, "fingerprint": telemetry.get("fingerprint") or {},
            "botd": telemetry.get("botd") or {}, "mouse_stats": stats, "mouse_trajectory": sanitized[-200:]}


def mouse_rescore(doc: dict, lstm_model, tabular_model) -> dict:
    """Mouse-model scores computed on every session (not only when the rules have not decided)."""
    out = {"rs_enough": 0.0, "rs_lstm": math.nan, "rs_lstm_tail": math.nan, "rs_tabular": math.nan}
    recs = [r for r in (doc.get("mouse_trajectory") or []) if isinstance(r, dict) and r.get("source") != "touch"]
    valid = sanitize_mouse_records(recs)
    chunks = records_to_chunks(valid, chunk_size=24, stride=12)
    if not chunks:
        return out
    out["rs_enough"] = 1.0
    if lstm_model is not None:
        mean, tail = lstm_model.predict_session_scores(extract_sequential_chunks(chunks))
        out["rs_lstm"], out["rs_lstm_tail"] = float(mean), float(tail)
    if tabular_model is not None:
        env = extract_env_vector(doc.get("fingerprint") or {}, doc.get("botd") or {})
        stats = compute_statistical_features(valid)
        out["rs_tabular"] = float(tabular_model.predict_proba(np.concatenate([env, extract_mouse_stat_vector(stats)])))
    return out


def features(doc: dict, lstm_model=None, tabular_model=None) -> dict:
    """Feature dictionary of one stored-shape document (identical to research/ml_fusion/extract.py)."""
    b = doc.get("breakdown") or {}
    r: dict = {}
    ua = _g(doc, "fingerprint.userAgent", "") or ""
    r["is_mobile"] = float(bool(MOBILE_UA.search(ua)))
    r["is_ios"] = float(bool(re.search(r"iPhone|iPad|iPod", ua)))
    for k, v in (_g(doc, "botd.detectors", {}) or {}).items():
        r[f"det_{k}"] = float(bool(v))
    for k, v in (_g(doc, "botd.automation.signals", {}) or {}).items():
        if isinstance(v, bool):
            r[f"sig_{k}"] = float(v)
    markers = set(_g(b, "automation_evidence.markers", []) or [])
    for m in MARKERS:
        r[f"mk_{m.split('.')[-1]}"] = float(m in markers)
    shadow = {s.get("code") for s in (_g(b, "profile_shadow.signals", []) or []) if isinstance(s, dict)}
    for s in SHADOW_SIGNALS:
        r[f"sh_{s}"] = float(s in shadow)
    r["botd_heuristic"] = _num(_g(doc, "botd.heuristicScore"))
    r["botd_flagged"] = _num(_g(doc, "botd.flaggedCount"))
    codes = set(_g(b, "client_forgery.codes", []) or [])
    contra = set(_g(b, "client_forgery.contradictions", []) or [])
    for c in FORGERY:
        r[f"fg_{c}"] = float(c in codes)
    for c in CONTRA_EXTRA:
        r[f"ct_{c}"] = float(c in contra)
    r["n_contradictions"] = float(len(contra))
    fams = _g(b, "automation_evidence.families", {}) or {}
    for f in FAMILIES:
        r[f"fam_{f}"] = float(f in fams)
    r["family_count"] = _num(_g(b, "automation_evidence.family_count"))
    r["cloud_vm"] = float(bool(_g(b, "automation_evidence.cloud_vm")))
    for k, v in (_g(doc, "botd.automation.worker", {}) or {}).items():
        r[f"wk_{k}"] = float(bool(v))
    dr = set(_g(b, "desktop_risk.codes", []) or [])
    for c in DESKTOP:
        r[f"dr_{c}"] = float(c in dr)
    mr = set(_g(b, "mobile_human.risk", []) or [])
    for c in MOBILE_RISK:
        r[f"mr_{c}"] = float(c in mr)
    for k in ["fontsCount", "hardwareConcurrency", "deviceMemory", "maxTouchPoints", "pluginsLength", "pixelRatio", "colorDepth"]:
        r[f"fpr_{k}"] = _num(_g(doc, f"fingerprint.{k}"))
    for k in ["taps", "gestures", "gestures_total", "swipes", "zero_time_taps", "synthetic_contact_gestures",
              "autoclick_taps", "same_point_taps", "replayed_swipes", "ruler_swipes"]:
        r[f"tc_{k}"] = _num(_g(b, f"touch.{k}"))
    pres = set(_g(b, "presence.codes", []) or [])
    for c in PRESENCE:
        r[f"pc_{c}"] = float(c in pres)
    for k in ["events", "gravity", "gravity_sd", "interval_ms", "linear_sd", "rotation_mean", "rotation_sd", "tilt_deg"]:
        r[f"mo_{k}"] = _num(_g(b, f"presence.motion.{k}"))
    ms = _g(b, "presence.motion.status")
    for s in ["ok", "permission_gated", "no_events", "unsupported"]:
        r[f"mos_{s}"] = float(ms == s)
    for k in ["visible_ms", "first_touch_ms", "first_visible_ms", "scrolls", "max_scroll_ratio", "hidden_count"]:
        r[f"pr_{k}"] = _num(_g(b, f"presence.{k}"))
    r["held_eligible"] = float(bool(_g(b, "mobile_human.held_eligible")))
    r["light_eligible"] = float(bool(_g(b, "mobile_human.light_eligible")))
    r["mh_gestures"] = _num(_g(b, "mobile_human.gestures"))
    ip = _g(b, "input_provenance", {}) or {}
    for k in ["clicks_centred", "clicks_measured", "clicks_timed", "instant_releases", "zero_pressure_presses", "median_hold_ms"]:
        r[f"ip_{k}"] = _num(ip.get(k))
    for k in ["coalesced_max", "coalesced_mean", "coalesced_multi_share", "frame_ms", "pointer_moves", "raw_updates"]:
        r[f"ps_{k}"] = _num(_g(ip, f"pointer_stats.{k}"))
    r["ty_keystrokes"] = _num(_g(ip, "typing.keystrokes"))
    for k in ["jump_pairs", "jump_share", "steps", "turn_share"]:
        r[f"jp_{k}"] = _num(_g(b, f"desktop_risk.jump_profile.{k}"))
    r["jp_random_jumps"] = float(bool(_g(b, "desktop_risk.jump_profile.random_jumps")))
    r["move_interval_ms"] = _num(_g(b, "desktop_risk.move_interval_ms"))
    r["subframe_moves"] = _num(_g(b, "desktop_risk.subframe_moves"))
    for k, v in (_g(b, "interaction_shadow.counts", {}) or {}).items():
        r[f"ic_{k}"] = _num(v)
    for k, v in (_g(b, "interaction_shadow.features", {}) or {}).items():
        r[f"if_{k}"] = _num(v)
    r["mm_points"] = _num(b.get("mouse_points"))
    for k, v in (doc.get("mouse_stats", {}) or {}).items():
        if not isinstance(v, bool):
            r[f"mst_{k}"] = _num(v)
    r.update(mouse_rescore(doc, lstm_model, tabular_model))
    return r


class ShadowScorer:
    def __init__(self, path: str = MODEL_PATH):
        import xgboost as xgb  # imported lazily: the API must start even if the shadow model is missing

        self._xgb = xgb
        self.booster = xgb.Booster()
        self.booster.load_model(path)
        self.feature_names = list(self.booster.feature_names or [])
        if not self.feature_names:
            raise ValueError("shadow model has no feature names")
        self.methods = [method_of(f) for f in self.feature_names]

    def vector(self, feats: dict) -> np.ndarray:
        return np.array([[feats.get(f, math.nan) for f in self.feature_names]], dtype=np.float32)

    def score(self, doc: dict, lstm_model=None, tabular_model=None, top: int = 3) -> dict:
        x = self.vector(features(doc, lstm_model, tabular_model))
        dm = self._xgb.DMatrix(x, feature_names=self.feature_names, missing=math.nan)
        p = float(self.booster.predict(dm)[0])
        contrib = self.booster.predict(dm, pred_contribs=True)[0][:-1]
        order = np.argsort(-np.abs(contrib))[:top]
        per_method: dict = {}
        for m, c in zip(self.methods, contrib):
            per_method[m] = per_method.get(m, 0.0) + float(c)
        verdict = "BOT" if p >= T_BOT else "SUSPECT" if p >= T_SUSPECT else "HUMAN"
        return {
            "version": SHADOW_VERSION,
            "bot_probability": round(p, 4),
            "verdict": verdict,
            "top_features": [{"feature": self.feature_names[i], "method": self.methods[i],
                              "contribution": round(float(contrib[i]), 3)} for i in order],
            "method_contribution": {k: round(v, 3) for k, v in sorted(per_method.items())},
        }


_scorer: ShadowScorer | None = None
_scorer_failed = False
_lock = threading.Lock()


def get_scorer() -> ShadowScorer | None:
    global _scorer, _scorer_failed
    if _scorer is not None or _scorer_failed:
        return _scorer
    with _lock:
        if _scorer is None and not _scorer_failed:
            try:
                _scorer = ShadowScorer()
            except Exception:
                _scorer_failed = True
                logger.exception("DATACAT-ML shadow model unavailable")
    return _scorer


def shadow_score(telemetry: dict, analysis: dict, lstm_model=None, tabular_model=None) -> dict | None:
    """Never raises and never changes the analysis: returns the shadow record, or None when disabled/unavailable."""
    if os.environ.get("ML_SHADOW_ENABLED", "1") != "1":
        return None
    scorer = get_scorer()
    if scorer is None:
        return None
    try:
        return scorer.score(document_view(telemetry, analysis), lstm_model, tabular_model)
    except Exception as exc:
        logger.warning("DATACAT-ML shadow scoring failed: %s", type(exc).__name__)
        return {"version": SHADOW_VERSION, "error": type(exc).__name__}
