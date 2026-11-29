"""Policy 18: a phone or tablet with real finger input and a clean environment is HUMAN.

The mouse models cannot judge touch input, so before policy 18 every phone
session stayed "insufficient evidence". Commercial scorers (Cloudflare bot
score, reCAPTCHA v3, DataDome) rate a standard mobile browser with a clean
fingerprint and network as likely human; behaviour only adds to that. This
rule does the same, and additionally requires trusted touch gestures, so a
page loaded by a script that never touches the screen is not called human.

It is a conclusion from the absence of bot evidence, not from a validated
touch-behaviour model: the confidence is lower than for a desktop mouse
verdict and the reason says so. Any automation rule still wins first.

Policy 19 (``mobile_risk_v1``): once a phone has enough gestures to be judged,
concrete evidence against it (emulator, desktop hardware, injected or replayed
touches, contradictory environment, cloud address) makes it SUSPECT as a final
verdict instead of "insufficient evidence". Too few gestures stay insufficient.

Policy 33, from 4,598 undecided sessions of 12-13 Nov 2026 checked against Fingerprint:

* ``mobile_light_touch_v1``: one or two trusted touches with real finger contact (no
  CDP contact, no 0 ms tap, not within 120 ms of the page appearing) on a clean phone
  are a HUMAN of lower confidence. 1,974 sessions qualified; Fingerprint flagged 4 of
  200 sampled (2%), against 0.7% of the phones already HUMAN and 68% of the BOTs.
* Evidence against a phone no longer waits for three gestures: 59 undecided phones
  carried some (Fingerprint flagged 38%) and are now a final SUSPECT. An unverified page
  load alone still waits while websites adopt page tokens.
* A phone whose page was never shown (prerender, background tab) is never HUMAN.

Policy 35: emulated motion sensors (``SYNTHETIC_MOTION``), a flagship model reporting too
little memory (``MODEL_MEMORY_MISMATCH``) and a sensor calibration shared by several claimed
models (``SHARED_SENSOR_SIGNATURE``) count against a phone, with or without touches.
Policy 36: so does an Android Chrome audio fingerprint no other phone reported (``AUDIO_NOVEL``).
Policy 37: and, for a phone that did not interact itself, a device configuration seen 30+ times in a day
without a single interaction (``INERT_COHORT``).
Policy 47: an Android phone whose Chrome asks for desktop sites ("android_desktop_site") is a phone too.
"""

import re

from core_ml.features.client_forgery import forgery_codes
from core_ml.features.presence import MOBILE_HELD_RULE
from core_ml.features.server_context import server_context_codes

MOBILE_HUMAN_RULE = "mobile_clean_environment_v1"
MOBILE_RISK_RULE = "mobile_risk_v1"
MOBILE_LIGHT_RULE = "mobile_light_touch_v1"
# Missing conditions that are evidence against the session, not just absence of data.
RISK_CODES = ("TOUCH_FLAGS", "EMULATOR", "PLATFORM_CONTRADICTION", "HARDWARE", "CLOUD_IP",
              "ENVIRONMENT_EVIDENCE", "CLIENT_AUTOMATION_SIGNAL", "UNVERIFIED_PAGE_LOAD", "DEVICE_VELOCITY",
              "WEBDRIVER_TAMPERED", "UA_POINTER_MISMATCH", "UA_API_MISMATCH",
              "PLATFORM_SPOOFED", "TIMEZONE_MISMATCH", "INSTANT_TOUCH", "DESKTOP_FONTS",
              "SYNTHETIC_MOTION", "MODEL_MEMORY_MISMATCH", "SHARED_SENSOR_SIGNATURE",
              "AUDIO_NOVEL", "INERT_COHORT", "SENSORS_UNAVAILABLE", "TLS_STACK_MISMATCH")
# With fewer than three gestures, these still wait (page tokens are not everywhere yet).
_FEW_GESTURE_EXEMPT = {"UNVERIFIED_PAGE_LOAD"}
_PLATFORM_CODES = {"platform_mismatch", "spoofed_platform", "chromium_api_on_ios", "no_touch",
                   "ios_touch_without_contact"}
MOBILE_HUMAN_MIN_GESTURES = 3
MOBILE_LIGHT_MIN_GESTURES = 1
# Policy 50: zero-time taps tolerated when at least three other taps were pressed and they are at most half.
ZERO_TAP_MIN_PRESSES = 3
ZERO_TAP_MAX_SHARE = 0.5
# Families an ordinary phone can trip on its own (header quirks of in-app
# browsers, Client Hints gaps). One is tolerated; anchors never are.
_TOLERATED_FAMILIES = {"HTTP", "CLIENT_HINTS", "CONTEXT", "NATIVE_PATCH"}
_EMULATOR_RENDERER = re.compile(r"swiftshader|llvmpipe|softpipe|android emulator|virtualbox|vmware|bluestacks", re.I)
_X86_PLATFORM = re.compile(r"x86|i686|i386|amd64", re.I)
# Policy 47: Chrome on Android asking for desktop sites sends an X11 Linux x86_64 user agent, while
# navigator.platform keeps Android's ARM value (Chrome freezes it at "Linux armv81", in workers too), the
# screen stays a touch screen and the GPU a phone's. Measured on a Samsung (Mali-G57) in a controlled test
# on 18 Nov 2026: only the user agent changed; Client Hints then say x86, Linux, not mobile, no model.
# On production (14 days) 3 sessions arrived this way, all a final SUSPECT as desktops without a mouse.
_DESKTOP_SITE_UA = re.compile(r"\(X11; Linux x86_64\) AppleWebKit/[\d.]+ \(KHTML, like Gecko\) (?:.* )?Chrome/\d+")
_ANDROID_ARM_PLATFORM = re.compile(r"^Linux (armv81|armv8l|armv7l|aarch64)$")
_PHONE_GPU = re.compile(r"\b(Mali|Adreno|Xclipse|PowerVR|Immortalis|Maleoon)\b", re.I)


def android_desktop_site(fingerprint: dict) -> bool:
    """Policy 47: an Android phone whose Chromium browser asks for desktop sites."""
    fingerprint = fingerprint if isinstance(fingerprint, dict) else {}
    ua = str(fingerprint.get("userAgent") or "")
    touch = fingerprint.get("maxTouchPoints")
    return bool(
        _DESKTOP_SITE_UA.search(ua) and "Android" not in ua and "Mobile" not in ua
        and _ANDROID_ARM_PLATFORM.match(str(fingerprint.get("platform") or ""))
        and isinstance(touch, (int, float)) and not isinstance(touch, bool) and touch > 1
        and _PHONE_GPU.search(str(fingerprint.get("webglRenderer") or ""))
    )


def _mobile_kind(fingerprint: dict) -> str:
    ua = str(fingerprint.get("userAgent") or "")
    lower = ua.lower()
    if any(token in lower for token in ("iphone", "ipad", "ipod")):
        return "ios"
    if "android" in lower:
        return "android"
    touch = fingerprint.get("maxTouchPoints")
    # iPadOS Safari asks for desktop sites with a Mac user agent.
    # A desktop browser with emulated touch keeps a Chromium UA or a non-Apple GPU.
    if ("Macintosh" in ua and "Chrome/" not in ua and str(fingerprint.get("platform") or "") == "MacIntel"
            and "Apple" in str(fingerprint.get("webglRenderer") or "")
            and isinstance(touch, (int, float)) and not isinstance(touch, bool) and touch > 1):
        return "ipad_desktop_mode"
    if android_desktop_site(fingerprint):
        return "android_desktop_site"
    if "mobile" in lower:
        return "other_mobile"
    return ""


def zero_time_taps_among_presses(touch_report: dict) -> bool:
    """Policy 50: a few taps released the moment they landed, among real presses of the same session.

    On production (10-19 Nov 2026) 172 phones with three or more gestures were a SUSPECT for this flag alone;
    Fingerprint flagged 1 of the 102 it saw. Their zero-time taps were a minority (2 of 5-19 taps, the other
    presses lasting 30-150 ms like a finger's): a touch screen that now and then reports both ends of a tap
    at one time. The farms of policy 29 tap at 0 ms every time, as does ``adb input tap``."""
    taps = int((touch_report or {}).get("taps") or 0)
    zero = int((touch_report or {}).get("zero_time_taps") or 0)
    return bool(zero and taps - zero >= ZERO_TAP_MIN_PRESSES and zero <= taps * ZERO_TAP_MAX_SHARE)


def touch_flags_against(touch_report: dict) -> list:
    """The touch research flags that withhold a phone's HUMAN verdict (policy 50: not a few zero-time taps
    among real presses). The flags themselves, and ZERO_TIME_TAPS as a contradiction (policy 29), are unchanged."""
    flags = list((touch_report or {}).get("research_flags") or [])
    if "ZERO_TIME_TAPS" in flags and zero_time_taps_among_presses(touch_report):
        flags.remove("ZERO_TIME_TAPS")
    return flags


def analyze_mobile_human(payload: dict, automation_evidence: dict, touch_report: dict,
                         client_flags: list, presence_codes=(), held_device: bool = False,
                         sensors_unavailable: bool = False) -> dict:
    """Whether the phone-human rule applies, and what is missing when it does not."""
    payload = payload if isinstance(payload, dict) else {}
    fingerprint = payload.get("fingerprint") if isinstance(payload.get("fingerprint"), dict) else {}
    kind = _mobile_kind(fingerprint)
    families = automation_evidence.get("families") or {}
    renderer = str(fingerprint.get("webglRenderer") or "")
    platform = str(fingerprint.get("platform") or "")
    gestures = int(touch_report.get("gestures_total") or 0)
    missing = []
    if not kind:
        missing.append("NOT_MOBILE")
    if gestures < MOBILE_HUMAN_MIN_GESTURES:
        missing.append("FEW_GESTURES")
    if touch_flags_against(touch_report):
        missing.append("TOUCH_FLAGS")
    emulation = set(automation_evidence.get("mobile_emulation") or ())
    presence_codes = set(presence_codes or ())
    if (_EMULATOR_RENDERER.search(renderer) or (kind == "android" and _X86_PLATFORM.search(platform))
            or "desktop_gpu" in emulation or "CH_EMULATOR" in presence_codes):
        missing.append("EMULATOR")
    if emulation & _PLATFORM_CODES:
        missing.append("PLATFORM_CONTRADICTION")
    if "server_cpu" in emulation:
        missing.append("HARDWARE")
    if "NETWORK" in families:
        missing.append("CLOUD_IP")
    if automation_evidence.get("markers") or len(families) > 1 or set(families) - _TOLERATED_FAMILIES:
        missing.append("ENVIRONMENT_EVIDENCE")
    if client_flags:
        missing.append("CLIENT_AUTOMATION_SIGNAL")
    # Policy 24: telemetry without a page the gateway served, a device starting sessions non-stop.
    # Policy 37: an inert cohort says nothing about a phone that touched the screen itself.
    missing += [code for code in server_context_codes(payload) if not (gestures and code == "INERT_COHORT")]
    # Policy 26: a hidden webdriver flag, a user agent without the Pointer Events it delivered.
    missing += forgery_codes(payload, automation_evidence, desktop=False)
    # Policy 33: a page nobody saw, a first touch faster than anyone can react.
    missing += [code for code in ("NOT_VIEWED", "INSTANT_TOUCH") if code in presence_codes]
    # Policy 35: sensors that only an emulator produces.
    missing += [code for code in ("SYNTHETIC_MOTION",) if code in presence_codes]
    # Policy 51: a phone that touched the page while its motion sensor stayed silent for 10 s or more (policy 43's
    # SENSORS_UNAVAILABLE; without a touch it is the three-verdict layer's anomaly). On production (10-19 Nov
    # 2026) 13 such phones were let through as HUMAN on 1-3 touches, Fingerprint flagged 7 of the 8 it saw, and
    # none of the 52 known people's sessions shows it (in-app browsers that block the sensor report no event).
    if sensors_unavailable and gestures:
        missing.append("SENSORS_UNAVAILABLE")
    few = "FEW_GESTURES" in missing
    light_eligible = (
        bool(kind) and few and MOBILE_LIGHT_MIN_GESTURES <= gestures < MOBILE_HUMAN_MIN_GESTURES
        and missing == ["FEW_GESTURES"]
        and not touch_report.get("zero_time_taps") and not touch_report.get("synthetic_contact_gestures")
    )
    # Policy 43: no touch at all, but the motion sensor shows a hand holding the phone, and nothing
    # else against it: a HUMAN of the lowest confidence. Fingerprint flagged 1 of 88 such phones on the
    # replay of 17 Nov 2026 (phones judged HUMAN on their touches: 14 of 840).
    held_eligible = (
        bool(kind) and gestures == 0 and missing == ["FEW_GESTURES"] and bool(held_device)
        and not touch_report.get("research_flags")
    )
    if not kind:
        risk = []
    elif few:
        risk = [code for code in missing if code in RISK_CODES and code not in _FEW_GESTURE_EXEMPT]
    else:
        risk = [code for code in missing if code in RISK_CODES]
    return {
        "rule": MOBILE_HUMAN_RULE,
        "device": kind or None,
        "gestures": gestures,
        "minimum_gestures": MOBILE_HUMAN_MIN_GESTURES,
        "eligible": not missing,
        "light_rule": MOBILE_LIGHT_RULE,
        "light_eligible": light_eligible,
        "held_rule": MOBILE_HELD_RULE,
        "held_eligible": held_eligible,
        "missing": missing,
        # Something speaks against the phone (policy 33: however few its gestures).
        "risk": risk,
    }
