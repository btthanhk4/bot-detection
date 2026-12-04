"""Build a de-identified per-session feature table from the mongodump archive.

Output (outside the repo): backups/ml_fusion/sessions.pkl
No IP, session id, visitor id, device token, click id or hash is written.
"""
from __future__ import annotations

import pathlib
import re
import sys

import pandas as pd
from archive_reader import iter_docs

ROOT = pathlib.Path(__file__).resolve().parents[3]
ARCHIVE = ROOT / "backups/datacat-2026-11-29/bot_detection-20261129-1126.archive.gz"
OUT = ROOT / "backups/ml_fusion"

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
SHADOW = ["PAGE_UA_HINTS_OS_MISMATCH", "WORKER_UA_HINTS_OS_MISMATCH", "PAGE_HEADLESS_CLIENT_HINTS",
          "WORKER_HEADLESS_CLIENT_HINTS", "WORKER_HEADLESS_UA", "PAGE_HEADLESS_UA", "PAGE_WORKER_OS_MISMATCH"]
PRESENCE = ["NOT_VIEWED", "SYNTHETIC_MOTION", "CH_EMULATOR", "INSTANT_TOUCH"]
MOBILE_UA = re.compile(r"Mobi|Android|iPhone|iPad|iPod", re.I)


def g(d, path, default=None):
    for k in path.split("."):
        if not isinstance(d, dict):
            return default
        d = d.get(k)
    return default if d is None else d


def num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else float("nan")


def row(d: dict, site_names: dict, labels: dict) -> dict:
    b = d.get("breakdown", {}) or {}
    r: dict = {}
    r["created_at"] = d["created_at"]
    r["site"] = site_names.get(d.get("site_id"), "other")
    ua = g(d, "fingerprint.userAgent", "") or ""
    r["is_mobile"] = int(bool(MOBILE_UA.search(ua)))
    r["is_ios"] = int(bool(re.search(r"iPhone|iPad|iPod", ua)))
    r["verdict"] = d.get("verdict")
    r["decision_basis"] = g(b, "decision_basis", "")
    r["verdict_mapped"] = int(bool(d.get("verdict_mapped")))
    fp = g(d, "reference.fingerprint")
    r["fp_has_ref"] = int(isinstance(fp, dict) and fp.get("status") in ("ok", "complete", "done", "fetched") or (isinstance(fp, dict) and fp.get("bot") is not None))
    r["fp_status"] = fp.get("status") if isinstance(fp, dict) else None
    r["fp_bot"] = int(isinstance(fp, dict) and fp.get("bot") not in (None, "notDetected", "not_detected", "none", "false"))
    r["fp_bot_raw"] = fp.get("bot") if isinstance(fp, dict) else None
    r["fp_tampering"] = int(bool(isinstance(fp, dict) and fp.get("tampering")))
    r["fp_anti_detect"] = int(bool(isinstance(fp, dict) and fp.get("anti_detect")))
    r["label"] = labels.get(d.get("sessionId"))  # known_human / controlled_bot / provider_claim

    # --- method 1: signature / automation traces
    for k, v in (g(d, "botd.detectors", {}) or {}).items():
        r[f"det_{k}"] = int(bool(v))
    for k, v in (g(d, "botd.automation.signals", {}) or {}).items():
        if isinstance(v, bool):
            r[f"sig_{k}"] = int(v)
    markers = set(g(b, "automation_evidence.markers", []) or [])
    for m in MARKERS:
        r[f"mk_{m.split('.')[-1]}"] = int(m in markers)
    shadow = {s.get("code") for s in (g(b, "profile_shadow.signals", []) or []) if isinstance(s, dict)}
    for s in SHADOW:
        r[f"sh_{s}"] = int(s in shadow)
    r["botd_heuristic"] = num(g(d, "botd.heuristicScore"))
    r["botd_flagged"] = num(g(d, "botd.flaggedCount"))

    # --- method 2: specification contradictions + environment
    codes = set(g(b, "client_forgery.codes", []) or [])
    contra = set(g(b, "client_forgery.contradictions", []) or [])
    for c in FORGERY:
        r[f"fg_{c}"] = int(c in codes)
    for c in CONTRA_EXTRA:
        r[f"ct_{c}"] = int(c in contra)
    r["n_contradictions"] = len(contra)
    fams = g(b, "automation_evidence.families", {}) or {}
    for f in FAMILIES:
        r[f"fam_{f}"] = int(f in fams)
    r["family_count"] = num(g(b, "automation_evidence.family_count"))
    r["cloud_vm"] = int(bool(g(b, "automation_evidence.cloud_vm")))
    for k, v in (g(d, "botd.automation.worker", {}) or {}).items():
        r[f"wk_{k}"] = int(bool(v))
    dr = set(g(b, "desktop_risk.codes", []) or [])
    for c in DESKTOP:
        r[f"dr_{c}"] = int(c in dr)
    mr = set(g(b, "mobile_human.risk", []) or [])
    for c in MOBILE_RISK:
        r[f"mr_{c}"] = int(c in mr)
    for k in ["fontsCount", "hardwareConcurrency", "deviceMemory", "maxTouchPoints", "pluginsLength", "pixelRatio", "colorDepth"]:
        r[f"fpr_{k}"] = num(g(d, f"fingerprint.{k}"))

    # --- method 3: liveness (touch, sensors, pointer mechanics, presence)
    for k in ["taps", "gestures", "gestures_total", "swipes", "zero_time_taps", "synthetic_contact_gestures",
              "autoclick_taps", "same_point_taps", "replayed_swipes", "ruler_swipes"]:
        r[f"tc_{k}"] = num(g(b, f"touch.{k}"))
    pres = set(g(b, "presence.codes", []) or [])
    for c in PRESENCE:
        r[f"pc_{c}"] = int(c in pres)
    for k in ["events", "gravity", "gravity_sd", "interval_ms", "linear_sd", "rotation_mean", "rotation_sd", "tilt_deg"]:
        r[f"mo_{k}"] = num(g(b, f"presence.motion.{k}"))
    ms = g(b, "presence.motion.status")
    for s in ["ok", "permission_gated", "no_events", "unsupported"]:
        r[f"mos_{s}"] = int(ms == s)
    for k in ["visible_ms", "first_touch_ms", "first_visible_ms", "scrolls", "max_scroll_ratio", "hidden_count"]:
        r[f"pr_{k}"] = num(g(b, f"presence.{k}"))
    r["held_eligible"] = int(bool(g(b, "mobile_human.held_eligible")))
    r["light_eligible"] = int(bool(g(b, "mobile_human.light_eligible")))
    r["mh_gestures"] = num(g(b, "mobile_human.gestures"))
    ip = g(b, "input_provenance", {}) or {}
    for k in ["clicks_centred", "clicks_measured", "clicks_timed", "instant_releases", "zero_pressure_presses", "median_hold_ms"]:
        r[f"ip_{k}"] = num(ip.get(k))
    for k in ["coalesced_max", "coalesced_mean", "coalesced_multi_share", "frame_ms", "pointer_moves", "raw_updates"]:
        r[f"ps_{k}"] = num(g(ip, f"pointer_stats.{k}"))
    r["ty_keystrokes"] = num(g(ip, "typing.keystrokes"))
    for k in ["jump_pairs", "jump_share", "steps", "turn_share"]:
        r[f"jp_{k}"] = num(g(b, f"desktop_risk.jump_profile.{k}"))
    r["jp_random_jumps"] = int(bool(g(b, "desktop_risk.jump_profile.random_jumps")))
    r["move_interval_ms"] = num(g(b, "desktop_risk.move_interval_ms"))
    r["subframe_moves"] = num(g(b, "desktop_risk.subframe_moves"))
    for k, v in (g(b, "interaction_shadow.counts", {}) or {}).items():
        r[f"ic_{k}"] = num(v)
    for k, v in (g(b, "interaction_shadow.features", {}) or {}).items():
        r[f"if_{k}"] = num(v)

    # --- method 4: mouse model
    r["mm_lstm"] = num(b.get("behavioral_lstm_score"))
    r["mm_lstm_tail"] = num(b.get("behavioral_lstm_tail_score"))
    r["mm_tabular"] = num(b.get("tabular_score"))
    r["mm_enough"] = int(bool(b.get("has_enough_mouse_data")))
    r["mm_points"] = num(b.get("mouse_points"))
    r["mm_disagree"] = int(bool(b.get("behavioral_disagreement")))
    for k, v in (d.get("mouse_stats", {}) or {}).items():
        if not isinstance(v, bool):
            r[f"mst_{k}"] = num(v)
    return r


def main():
    archive = sys.argv[1] if len(sys.argv) > 1 else str(ARCHIVE)
    site_names = {}
    for _, s in iter_docs(archive, {"sites"}):
        name = (s.get("name") or s.get("label") or "").lower()
        key = "downloader" if "down" in name else "spin" if "spin" in name else "silkmoon" if "silk" in name else "other"
        site_names[s.get("_id")] = key
        site_names[s.get("site_id")] = key
    labels = {}
    for _, s in iter_docs(archive, {"research_sessions"}):
        m = s.get("manual_label")
        if m:
            labels[s.get("sessionId")] = m.get("source")
    rows = [row(d, site_names, labels) for _, d in iter_docs(archive, {"detection_results"})]
    df = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_pickle(OUT / "sessions.pkl")
    print("rows", len(df), "cols", df.shape[1])
    print("site counts", df["site"].value_counts().to_dict())
    print("labels", df["label"].value_counts().to_dict())
    print("fp_status", df["fp_status"].value_counts(dropna=False).to_dict())
    print("fp_bot_raw", df["fp_bot_raw"].value_counts(dropna=False).to_dict())


if __name__ == "__main__":
    main()
