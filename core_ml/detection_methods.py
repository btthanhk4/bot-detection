"""Which of DATACAT's two methods produced a verdict (presentation only: no verdict, rule or threshold changes).

1. ``browser_signals``  - browser and device signals: automation traces, self-declared contradictions checked against
   the specifications, touch and motion-sensor physics, keystroke rhythm.
2. ``mouse_behaviour``  - mouse behaviour: rules on how pointer events are produced (random pointer jumps, frame-locked
   or burst pointer, tampered pointer API, zero pressure, synthetic clicks, replayed trajectories) and the two
   mouse models (XGBoost, BiLSTM).
The decision policy that combines them (two contradictions from two sources, rule order, and the layer that classifies
sessions without enough evidence) is the ``combination`` framework.

The dashboard holds the same table (api_service/dashboard.html, METHOD_OF_BASIS); a test keeps the two equal.
"""
from __future__ import annotations

BROWSER = "browser_signals"
MOUSE = "mouse_behaviour"
COMBINATION = "combination"

METHOD_LABELS = {
    BROWSER: "Dấu hiệu trình duyệt",
    MOUSE: "Hành vi chuột",
    COMBINATION: "Khung kết hợp",
}

METHOD_OF_BASIS = {
    # 1. browser and device signals
    "explicit_automation": BROWSER, "automation_marker": BROWSER, "environment_tampering": BROWSER,
    "idle_cloud_browser": BROWSER, "mobile_emulation": BROWSER, "touch_automation": BROWSER,
    "non_browser_client": BROWSER, "declared_crawler": BROWSER, "no_telemetry": BROWSER,
    "forged_browser": BROWSER, "client_forgery": BROWSER, "webview_automation": BROWSER,
    "synthetic_touch": BROWSER, "emulated_phone": BROWSER, "sensorless_phone": BROWSER,
    "mobile_held_device": BROWSER, "mobile_clean_environment": BROWSER, "mobile_light_touch": BROWSER,
    "mobile_risk": BROWSER,
    # 2. mouse behaviour
    "ensemble": MOUSE, "replayed_trajectory": MOUSE, "synthetic_input": MOUSE,
    # the combination framework: sessions classified without enough evidence
    "no_bot_evidence": COMBINATION, "input_anomaly": COMBINATION,
}

# Basis whose method depends on the rule or codes behind it.
KEYBOARD_RULES = {"synthetic_typing_v1"}
MOUSE_DESKTOP_CODES = {"FRAME_LOCKED_POINTER", "SUBFRAME_POINTER_BURST", "POINTER_API_TAMPERED", "RANDOM_POINTER_JUMPS"}


def detection_method(breakdown: dict | None) -> str | None:
    """The method behind a stored verdict, from its breakdown; None when the basis is unknown."""
    bd = breakdown if isinstance(breakdown, dict) else {}
    basis = bd.get("decision_basis")
    if basis == "synthetic_input" and bd.get("automation_rule") in KEYBOARD_RULES:
        return BROWSER  # keystroke rhythm belongs to the browser and device signals
    if basis == "desktop_risk":
        codes = set(((bd.get("desktop_risk") or {}).get("codes")) or [])
        return MOUSE if codes & MOUSE_DESKTOP_CODES else BROWSER
    return METHOD_OF_BASIS.get(basis)
