"""Previously observed classification failures kept as release regressions."""

import hashlib
import json
import os

# Relative event times from the frozen policy-v8 full-trajectory test replay.
# These are regression cases, not an independent holdout for model selection.
KNOWN_FAILURE_WINDOWS = {
    "0oa2dua3mli7mrr32c0gd4o0i2": (0, (36818,)),
    "7jbhkuigmbeo5m7ei6h4eefrmk": (0, (38589,)),
    "jfmilo33fin84baeh3k6bcnh3v": (1, (23112,)),
    "777aid4b8r0bh5do5ujttgh7me": (1, (191433, 194466, 227598)),
    "av66aadi59rs6j2njfq9ka2ab9": (
        1, (74109, 90861, 90959, 91075, 94675, 94791, 94906, 98675, 98792, 98926),
    ),
    "094i85crhkpkhqpi3rl4athrn4": (1, (606,)),
}

REGRESSION_CASE_FINGERPRINT = hashlib.sha256(
    json.dumps(KNOWN_FAILURE_WINDOWS, sort_keys=True).encode("utf-8")
).hexdigest()


def _clicks(*specs):
    return [{"ox": ox, "oy": oy, "w": w, "h": h, "hold": hold} for ox, oy, w, h, hold in specs]


# Zero-mouse fixtures for the synthetic-click rule (policy 11). Positives mirror
# Playwright/Puppeteer default clicks; negatives are the human look-alikes the
# rule must not convict: slow centred clicks, instant touchpad taps off-centre,
# too few clicks, tiny targets, one human click in the set, and malformed data.
SYNTHETIC_INPUT_CASES = (
    ("BOT", _clicks((0, 0, 83, 20, 0.3), (-0.4, 0, 29, 20, 0.1), (0.5, -0.5, 81, 36, 0.2))),
    ("BOT", _clicks((0.2, 0, 120, 40, 0.0), (0, 0.6, 60, 30, 0.2), (-0.6, 0, 90, 24, 41.0),
                    (0, 0, 200, 48, 0.1), (0.1, -0.2, 44, 44, 2.5))),
    ("SUSPECT", _clicks((0, 0, 83, 20, 96.0), (0.3, 0, 29, 20, 120.0), (0, 0.4, 81, 36, 74.0))),
    ("SUSPECT", _clicks((6.0, 2.0, 83, 20, 0.2), (-11.0, 3.0, 81, 36, 0.4), (3.0, -4.0, 120, 40, 0.1))),
    ("SUSPECT", _clicks((0, 0, 83, 20, 0.2), (0, 0, 81, 36, 0.1))),
    ("SUSPECT", _clicks((0, 0, 10, 10, 0.2), (0, 0, 12, 12, 0.1), (0, 0, 14, 14, 0.3))),
    ("SUSPECT", _clicks((0, 0, 83, 20, 0.2), (0, 0, 81, 36, 0.1), (0, 0, 120, 40, 0.2), (9.0, 4.0, 90, 30, 0.2))),
    ("SUSPECT", []),
    ("SUSPECT", [{"ox": "0", "oy": None, "w": 80, "h": 20, "hold": 0}, {"ox": True, "oy": 0, "w": 80, "h": 20},
                 {"ox": float("nan"), "oy": 0, "w": 80, "h": 20, "hold": 0}]),
)

SYNTHETIC_INPUT_RULE_GATE = {
    "rule": "synthetic_click_v1",
    "positive_cases": sum(expected == "BOT" for expected, _ in SYNTHETIC_INPUT_CASES),
    "negative_cases": sum(expected != "BOT" for expected, _ in SYNTHETIC_INPUT_CASES),
    "passed": len(SYNTHETIC_INPUT_CASES),
    "fixture_fingerprint": hashlib.sha256(
        json.dumps(SYNTHETIC_INPUT_CASES, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest(),
}


def _automation(signals=None, worker=None, permission=None, detectors=None, http_ua=None, browser_ua=None,
                accept_language=True, renderer=None, datacenter=None, page_ms=None, active=False,
                fingerprint=None, headers=None):
    ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36"
    return {
        "_server_user_agent": http_ua or ua,
        "_server_headers": {"observed": True, "accept_language": accept_language, "sec_ch_ua": "",
                            **({"datacenter": datacenter} if datacenter else {}), **(headers or {})},
        "fingerprint": {"userAgent": browser_ua or ua, **({"webglRenderer": renderer} if renderer else {}),
                        **(fingerprint or {})},
        "botd": {
            "detectors": detectors or {},
            "automation": {"schema": "automation-v1", "signals": signals or {}, "worker": worker,
                           "notificationPermissionMismatch": permission},
        },
        "mouse": {"records": [], **({
            "pageAgeMs": page_ms,
            "counters": {"mousemove": 40 if active else 0, "mousedown": 0, "click": 0, "wheel": 0},
        } if page_ms is not None else {})},
    }


_IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 15_0 like Mac OS X) AppleWebKit/605.1.15 "
           "(KHTML, like Gecko) Version/26.6 Mobile/15E148 Safari/604.1")
_PIXEL = ("Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/153.0.8010.12 Mobile Safari/537.36")
_CUBOT = "Mozilla/5.0 (Linux; Android 10; Cubot X30) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"
_GOOGLEBOT = ("Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Googlebot/2.1; "
              "+http://www.google.com/bot.html) Chrome/155.0.0.0 Safari/537.36")
_D3D = "ANGLE (Intel, Intel(R) Iris(R) Xe Graphics (0x00009A49) Direct3D11 vs_5_0 ps_5_0, D3D11)"
_HEADLESS_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                "HeadlessChrome/154.0.0.0 Safari/537.36")
_SWIFTSHADER = "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)"


with open(os.path.join(os.path.dirname(__file__), "fixtures", "m4d_human_60hz.json"), encoding="utf-8") as _fixture:
    _M4D_60HZ = json.load(_fixture)["points_t_x_y"]


def _path(scale=1.0, burst=0):
    """A human path (M4D, 60 Hz frames); ``scale`` stretches time, ``burst`` adds moves within 1 ms."""
    records = []
    for t, x, y in _M4D_60HZ:
        records.append({"time": round(t * scale), "x": x, "y": y, "type": "move", "source": "mouse"})
        records += [{"time": round(t * scale) + k % 2, "x": round(x + 0.4 * (k + 1), 1), "y": y, "type": "move",
                     "source": "mouse"} for k in range(burst)]
    return records[-100:]


def _desktop(coalesced=1.9, multi=0.8, secure=True, frame_ms=16.7, path=None, ua=None, renderer=_D3D,
             stats=None, **kwargs):
    payload = _automation(browser_ua=ua, http_ua=ua, renderer=renderer, **kwargs)
    payload["mouse"]["records"] = path or _path()
    payload["mouse"]["pointerStats"] = {
        "pointermove": 600, "coalescedTotal": round(600 * coalesced), "coalescedMax": 4,
        "coalescedMulti": round(600 * multi), "rawUpdates": round(600 * coalesced), "secureContext": secure,
        "frameMs": frame_ms, "frames": 60, **(stats or {})}
    return payload


_LINUX_CHROME = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                 "Chrome/155.0.0.0 Safari/537.36")
_WINDOWS_FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:158.0) Gecko/20100101 Firefox/158.0"
_APPLE_M2 = "ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)"
_MESA = "ANGLE (Intel, Mesa Intel(R) Iris(R) Xe Graphics (ADL GT2), OpenGL 4.6)"
_APPLE_M4 = "ANGLE (Apple, ANGLE Metal Renderer: Apple M4, Unspecified Version)"
# Chrome with hardware acceleration off on Windows (measured 2026-10-29).
_WARP = "ANGLE (Microsoft, Microsoft Basic Render Driver (0x0000008C) Direct3D11 vs_5_0 ps_5_0, D3D11)"
_COCCOC = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
           "coc_coc_browser/150.0.0 Chrome/144.0.0.0 Safari/537.36")
_SAFARI9 = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_13_6) AppleWebKit/601.1.56 (KHTML, like Gecko) "
            "Version/9.0 Safari/601.1.56")
_SAFARI17 = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
             "Version/17.6 Safari/605.1.15")


def _jumps(n=40, dt=80, seed=11):
    """Policy 26: a pointer landing on random points every ``dt`` ms, as on the ad lander."""
    out, state = [], seed
    for i in range(n):
        state = (state * 1103515245 + 12345) % 2 ** 31
        x = 0.05 + 0.9 * (state % 1000) / 1000
        state = (state * 1103515245 + 12345) % 2 ** 31
        y = 0.05 + 0.9 * (state % 1000) / 1000
        out.append({"time": 1000 + i * dt, "x": round(x, 3), "y": round(y, 3), "type": "move", "source": "mouse"})
    return out


def _sparse_hand(dt=100):
    """A hand moving fast between targets, sampled at ~10 Hz (Balabit-like): long steps
    that keep their direction within a stroke."""
    out, t, x, y = [], 1000, 0.1, 0.2
    strokes = [(0.19, 0.05), (-0.04, 0.18), (-0.18, -0.06), (0.17, 0.02), (0.03, -0.17), (0.18, 0.08)]
    for dx, dy in strokes * 2:
        for f in (1.0, 1.1, 0.9, 0.35):
            x = min(0.98, max(0.02, x + dx * f))
            y = min(0.98, max(0.02, y + dy * f))
            t += dt
            out.append({"time": t, "x": round(x, 3), "y": round(y, 3), "type": "move", "source": "mouse"})
    return out


# Zero-mouse fixtures for policy 12. Positives: framework artefacts and the
# Puppeteer-stealth profile measured on 2026-10-26. Negatives: a clean browser,
# a UA-switcher extension (client hints + worker UA + patched getter), two
# families only, and malformed values that must not count as evidence.
AUTOMATION_EVIDENCE_CASES = (
    ("BOT", "automation_marker", _automation(detectors={"webdriver": True})),
    ("BOT", "automation_marker", _automation(signals={"playwrightGlobals": True})),
    ("BOT", "automation_marker", _automation(worker={"webdriver": True})),
    ("BOT", "environment_tampering", _automation(
        signals={"headlessScreen": True, "gpuOsMismatch": True},
        worker={"cpuMismatch": True, "rendererMismatch": True}, permission=True)),
    ("SUSPECT", None, _automation()),
    ("SUSPECT", None, _automation(
        signals={"uaHintsMismatch": True, "navigatorGetterPatched": True}, worker={"uaMismatch": True},
        http_ua="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/155.0.0.0 Safari/537.36")),
    # Policy 34: an environment family alone makes a desktop without input a final SUSPECT.
    ("SUSPECT", "client_forgery", _automation(signals={"gpuOsMismatch": True}, permission=True)),
    ("SUSPECT", None, _automation(signals={"webdriverDeleted": "true", "headlessScreen": 1},
                                  detectors={"webdriver": "false"}, permission="yes")),
    # Policy 13 additions from the first real traffic (2026-10-26): a Linux host
    # posing as Windows Chrome, and genuine Firefox on plain HTTP.
    ("BOT", "environment_tampering", _automation(
        renderer="ANGLE (Intel(R) HD Graphics Direct3D11 vs_5_0 ps_5_0)",
        worker={"cpuMismatch": True, "platformMismatch": True, "rendererMismatch": True}, permission=True)),
    ("SUSPECT", None, _automation(
        browser_ua="Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:158.0) Gecko/20100101 Firefox/158.0",
        http_ua="Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:158.0) Gecko/20100101 Firefox/158.0",
        permission=True, worker={"cpuMismatch": False})),
    ("SUSPECT", None, _automation(
        renderer="ANGLE (Intel, Intel(R) Iris(R) Xe Graphics (0x00009A49) Direct3D11 vs_5_0 ps_5_0, D3D11)")),
    # Policy 14/16: the zero-mouse crawler seen from Google Cloud on 2026-10-26
    # (SwiftShader WebGL, rtt 0, europe-west4 address, 14 s without input). Cloud
    # addresses alone are VPN-compatible and hypervisor GPUs are ordinary VM use,
    # so neither may decide; a cloud desktop with a person at it must not either.
    ("BOT", "idle_cloud_browser", _automation(
        renderer="ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (LLVM 10.0.0) (0x0000C0DE)), SwiftShader driver)",
        signals={"rttZero": True}, datacenter="gcp", page_ms=14000)),
    ("SUSPECT", None, _automation(
        renderer="ANGLE (Microsoft, Microsoft Basic Render Driver Direct3D11 vs_5_0 ps_5_0, D3D11)",
        signals={"rttZero": True}, datacenter="aws", page_ms=60000, active=True)),
    ("SUSPECT", None, _automation(
        renderer="ANGLE (Microsoft, Microsoft Basic Render Driver Direct3D11 vs_5_0 ps_5_0, D3D11)",
        signals={"rttZero": True}, datacenter="aws", page_ms=3000)),
    ("SUSPECT", None, _automation(renderer="SwiftShader", signals={"rttZero": True}, datacenter="gcp")),
    # Policy 17: phone emulation by Playwright/Puppeteer (measured 2026-10-26) and
    # self-declared automation. Negatives: real iPhone/Android values, DevTools
    # device mode (sets the platform), an Android Studio emulator, a phone brand
    # whose name contains "bot".
    ("BOT", "mobile_emulation", _automation(
        browser_ua=_IPHONE, http_ua=_IPHONE, renderer=_D3D,
        fingerprint={"platform": "Win32", "deviceMemory": 16, "maxTouchPoints": 1})),
    ("BOT", "mobile_emulation", _automation(
        browser_ua=_PIXEL, http_ua=_PIXEL, renderer=_D3D,
        fingerprint={"platform": "Win32", "deviceMemory": 16, "maxTouchPoints": 1})),
    ("BOT", "automation_marker", _automation(browser_ua=_GOOGLEBOT, http_ua=_GOOGLEBOT)),
    ("BOT", "automation_marker", _automation(headers={"signature_agent": True})),
    ("SUSPECT", None, _automation(browser_ua=_IPHONE, http_ua=_IPHONE, renderer="Apple GPU",
                                  fingerprint={"platform": "iPhone", "deviceMemory": 0, "maxTouchPoints": 5})),
    ("SUSPECT", None, _automation(browser_ua=_PIXEL, http_ua=_PIXEL, renderer="Mali-G710",
                                  fingerprint={"platform": "Linux aarch64", "deviceMemory": 8, "maxTouchPoints": 5})),
    # Policy 33: evidence against a phone no longer waits for touches: a final SUSPECT.
    ("SUSPECT", "mobile_risk", _automation(browser_ua=_IPHONE, http_ua=_IPHONE, renderer=_D3D,
                                           fingerprint={"platform": "iPhone", "deviceMemory": 16, "maxTouchPoints": 1})),
    ("SUSPECT", "mobile_risk", _automation(
        browser_ua=_PIXEL, http_ua=_PIXEL, renderer="Android Emulator OpenGL ES Translator (Google SwiftShader)",
        fingerprint={"platform": "Linux x86_64", "deviceMemory": 2, "maxTouchPoints": 10})),
    ("SUSPECT", None, _automation(browser_ua=_CUBOT, http_ua=_CUBOT)),
    # Policy 20: stealth headless Chrome seen on the live site (2026-10-27): HeadlessChrome UA,
    # SwiftShader, headless screen, webdriver hidden; and a forged HeadlessChrome header only.
    ("BOT", "automation_marker", _automation(
        browser_ua=_HEADLESS_UA, http_ua=_HEADLESS_UA, renderer=_SWIFTSHADER,
        detectors={"headlessUa": True}, signals={"headlessScreen": True, "appVersionAutomation": True})),
    ("SUSPECT", None, _automation(http_ua=_HEADLESS_UA)),
    ("SUSPECT", None, _automation(datacenter="aws")),
    ("SUSPECT", None, _automation(renderer="VirtualBox Graphics Adapter", signals={"rttZero": True},
                                  datacenter="digitalocean")),
    ("SUSPECT", None, _automation(renderer="llvmpipe (LLVM 15.0.7, 256 bits)", datacenter="aws")),
    # Policy 24, measured through the HTTPS gateway (2026-10-28): Puppeteer-stealth has no
    # permission contradiction in a secure context, so GPU and CONTEXT alone did not convict
    # it; an enabled CDP Runtime is its third family. DevTools open on its own is not enough.
    ("BOT", "environment_tampering", _automation(
        renderer="Intel Iris OpenGL Engine", signals={"gpuOsMismatch": True, "cdpRuntime": True},
        worker={"rendererMismatch": True, "cpuMismatch": True})),
    ("SUSPECT", "client_forgery", _automation(signals={"cdpRuntime": True})),
)

# Frozen gate of policy 12 so its bundles stay verifiable after the fixtures grew.
AUTOMATION_EVIDENCE_RULE_GATE_V12 = {
    "rules": ["automation_marker_v1", "environment_tampering_v1"],
    "positive_cases": 4, "negative_cases": 4, "passed": 8,
    "fixture_fingerprint": "56d36a577f32a6d9788c66cd1cc5d08db7a137bc5d9e0ce2b94c9b08cd504d46",
}

# Frozen gate of policy 13.
AUTOMATION_EVIDENCE_RULE_GATE_V13 = {
    "rules": ["automation_marker_v1", "environment_tampering_v1"],
    "positive_cases": 5, "negative_cases": 6, "passed": 11,
    "fixture_fingerprint": "2543f760aaf58a22773b2b5c79cae5718be6b31888256c37d399a80d386bc7ac",
}

# Frozen gate of policies 14-15.
AUTOMATION_EVIDENCE_RULE_GATE_V14 = {
    "rules": ["automation_marker_v1", "environment_tampering_v1"],
    "positive_cases": 6, "negative_cases": 9, "passed": 15,
    "fixture_fingerprint": "27b8fa2ec1a09e7037b050a1203931ea97a35ea4f55ca16eadaa91a8b19773a2",
}

# Frozen gate of policy 16.
AUTOMATION_EVIDENCE_RULE_GATE_V16 = {
    "rules": ["automation_marker_v1", "environment_tampering_v1", "idle_cloud_browser_v1"],
    "positive_cases": 6, "negative_cases": 12, "passed": 18,
    "fixture_fingerprint": "d8a9be4f1e11f12e582f799fb567fc962bb608eb56f3fa44a7b544a2ff56c225",
}

# Frozen gate of policies 17-19.
AUTOMATION_EVIDENCE_RULE_GATE_V17 = {
    "rules": ["automation_marker_v1", "environment_tampering_v1", "idle_cloud_browser_v1", "mobile_emulation_v1"],
    "positive_cases": 10, "negative_cases": 17, "passed": 27,
    "fixture_fingerprint": "738487d2e00bbe4a8df1900db1f9443910b3ecbac8bd13b6170180784f190f74",
}

# The HeadlessChrome UA checks of train.validate_explicit_automation_rule: policy 10-19
# convicted only with a framework artefact; policy 20 also when both UAs declare it.
EXPLICIT_AUTOMATION_RULE_GATE_V10 = {
    "rule": "headless_ua_and_framework_v1", "positive_cases": 2, "negative_cases": 5, "passed": 7,
}
EXPLICIT_AUTOMATION_RULE_GATE = {
    "rule": "headless_ua_and_framework_v1", "positive_cases": 3, "negative_cases": 4, "passed": 7,
}

# Frozen gate of policies 20-23.
AUTOMATION_EVIDENCE_RULE_GATE_V20 = {
    "rules": ["automation_marker_v1", "environment_tampering_v1", "idle_cloud_browser_v1", "mobile_emulation_v1"],
    "positive_cases": 11, "negative_cases": 18, "passed": 29,
    "fixture_fingerprint": "148fa79976767a10794a32ba8a1ec267c9bf4eec0d683d72f58b63880a6622ee",
}

# Frozen gate of policy 33 (an environment family alone left a desktop without input insufficient).
AUTOMATION_EVIDENCE_RULE_GATE_V33 = {
    "rules": ["automation_marker_v1", "environment_tampering_v1", "idle_cloud_browser_v1", "mobile_emulation_v1"],
    "positive_cases": 12, "negative_cases": 19, "passed": 31,
    "fixture_fingerprint": "8a28acf18d1058f28648bc76e725e98c209269e980b8e6035e4533c94ce6de87",
}

# Frozen gate of policies 24-32 (phones with evidence against them but no touches stayed insufficient).
AUTOMATION_EVIDENCE_RULE_GATE_V24 = {
    "rules": ["automation_marker_v1", "environment_tampering_v1", "idle_cloud_browser_v1", "mobile_emulation_v1"],
    "positive_cases": 12, "negative_cases": 19, "passed": 31,
    "fixture_fingerprint": "6163f4d5aa5216c0b65da60d6a48905a25ebcf032b2a65f0ca52a570a07af0b9",
}

AUTOMATION_EVIDENCE_RULE_GATE = {
    "rules": ["automation_marker_v1", "environment_tampering_v1", "idle_cloud_browser_v1", "mobile_emulation_v1"],
    "positive_cases": sum(expected == "BOT" for expected, _, _ in AUTOMATION_EVIDENCE_CASES),
    "negative_cases": sum(expected != "BOT" for expected, _, _ in AUTOMATION_EVIDENCE_CASES),
    "passed": len(AUTOMATION_EVIDENCE_CASES),
    "fixture_fingerprint": hashlib.sha256(
        json.dumps(AUTOMATION_EVIDENCE_CASES, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest(),
}


def _device(keystrokes=None, zero_pressure=0, ua=None, coarse=False, bulk=0):
    ua = ua or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36"
    return {
        "_server_user_agent": ua,
        "fingerprint": {"userAgent": ua},
        "botd": {"detectors": {}},
        "mouse": {
            "records": [],
            "pointerStats": {"mouseDowns": max(zero_pressure, 3), "zeroPressureDowns": zero_pressure},
            "keyboard": {"keystrokes": keystrokes or [], "bulkInserts": bulk, "bulkMaxLength": 17 if bulk else 0,
                         "coarsePointer": coarse},
        },
    }


def _strokes(holds, intervals, kind="c"):
    t, out = 1000.0, []
    for hold, gap in zip(holds, intervals):
        out.append({"t": round(t, 1), "h": hold, "k": kind})
        t += gap
    return out


# Policy 15 fixtures, measured 2026-10-26 on Playwright/Patchright/Puppeteer:
# default keyboard.type (holds 1-7 ms), keyboard.type with delay (holds and
# spacing ~105 ms), and Puppeteer presses with pressure 0. Negatives: CMU-like
# human typing, an Android virtual keyboard (Unidentified keys), a phone with a
# coarse pointer, too few keys, one zero-pressure press, Firefox, bulk insert only.
_HUMAN_HOLDS = [92, 71, 104, 66, 118, 83, 97, 59, 88, 131, 74, 95, 102, 68]
_HUMAN_GAPS = [212, 148, 305, 176, 260, 131, 228, 190, 342, 158, 207, 263, 185, 240]
SYNTHETIC_DEVICE_CASES = (
    ("BOT", "synthetic_typing_v1", _device(_strokes([2.1, 2.5, 1.5, 2.0, 2.2, 2.5, 2.8, 2.4, 2.4, 2.2, 4.2, 5.9],
                                                     [1.2, 0.9, 1.4, 1.1, 0.8, 1.3, 1.0, 0.9, 1.2, 1.1, 1.0, 1.0]))),
    ("BOT", "synthetic_typing_v1", _device(_strokes([105.6, 106.1, 106.0, 105.8, 104.9, 106.3, 105.2, 105.9, 106.0, 105.4, 105.7, 105.5],
                                                     [106.0, 106.4, 106.1, 105.9, 106.6, 106.2, 105.8, 106.3, 106.0, 106.1, 106.2, 106.0]))),
    ("BOT", "synthetic_pointer_v1", _device(zero_pressure=3)),
    ("SUSPECT", None, _device(_strokes(_HUMAN_HOLDS, _HUMAN_GAPS))),
    ("SUSPECT", None, _device(_strokes([0.0] * 12, [140, 210, 180, 250, 160, 300, 190, 220, 170, 260, 200, 230], kind="u"))),
    ("SUSPECT", None, _device(_strokes([1.0] * 12, [140, 210, 180, 250, 160, 300, 190, 220, 170, 260, 200, 230]), coarse=True)),
    ("SUSPECT", None, _device(_strokes([2.0] * 7, [1.0] * 7))),
    ("SUSPECT", None, _device(zero_pressure=1)),
    ("SUSPECT", None, _device(zero_pressure=3, ua="Mozilla/5.0 (X11; Linux x86_64; rv:158.0) Gecko/20100101 Firefox/158.0")),
    ("SUSPECT", None, _device(bulk=2)),
    ("SUSPECT", None, _device([{"t": "x", "h": 1, "k": "c"}, {"t": 5, "h": -3, "k": "c"}, None, {"t": 9, "k": "zz"}])),
    # Policy 16: Vietnamese Telex through Unikey/EVKey ("Hương" + f -> "Hường"):
    # the input method injects Backspace and letters with ~0 ms holds. A script
    # typing accented text sends them as plain keys, with no Backspace.
    ("SUSPECT", None, _device(
        _strokes([92, 71, 104, 66], [212, 148, 305, 176])
        + [dict(s, t=s["t"] + 900) for s in _strokes([0.5, 0.5, 0.5], [1.2, 1.2, 1.2], kind="b")]
        + [dict(s, t=s["t"] + 904) for s in _strokes([0.5], [1.2], kind="n")]
        + [dict(s, t=s["t"] + 905) for s in _strokes([0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5], [1.2] * 8)])),
    ("BOT", "synthetic_typing_v1", _device(
        [dict(s, k="n" if i % 3 == 0 else "c") for i, s in enumerate(_strokes([1.5] * 12, [1.2] * 12))])),
    # Policy 22, from the Aalto 136M keystrokes (168,593 people): a skilled typist with
    # an even rhythm but human holds, and a keyboard that reports key-up with key-down,
    # were both convicted by policy 15-21. Selenium typing one key per fixed sleep
    # (measured 2026-10-28: holds 0.3 ms, interval CV 0.017) is the script they resemble.
    ("SUSPECT", None, _device(_strokes(_HUMAN_HOLDS[:12],
                                       [150, 160, 145, 155, 165, 150, 140, 158, 152, 147, 162, 149]))),
    ("SUSPECT", None, _device(_strokes([0.0, 1.0, 0.0, 2.0, 0.0, 1.0, 0.0, 0.0, 1.0, 0.0, 2.0, 0.0],
                                       _HUMAN_GAPS[:12]))),
    ("BOT", "synthetic_typing_v1", _device(_strokes(
        [0.3, 0.4, 0.3, 0.35, 0.3, 0.4, 0.3, 0.3, 0.35, 0.4, 0.3, 0.3],
        [110.4, 111.2, 109.8, 110.6, 110.9, 110.1, 111.4, 110.2, 110.7, 110.3, 111.0, 110.5]))),
    # Policy 26, the ad lander (2026-11-10): a pointer landing on random points, from a
    # browser that also contradicts itself (webdriver redefined, a 640-core Linux, Safari 9
    # sending Pointer Events). Random jumps alone, or with a cloud address only, stay
    # SUSPECT (DESKTOP_RISK_CASES).
    ("BOT", "synthetic_pointer_path_v1", _desktop(path=_jumps(), signals={"webdriverPatched": True})),
    ("BOT", "synthetic_pointer_path_v1", _desktop(path=_jumps(), ua=_LINUX_CHROME, renderer=_MESA, coalesced=1.02,
                                                  multi=0.007, fingerprint={"hardwareConcurrency": 640})),
    ("BOT", "synthetic_pointer_path_v1", _desktop(path=_jumps(seed=5), ua=_SAFARI9, renderer=_APPLE_M2, coalesced=0.0,
                                                  multi=0.0)),
    # Policy 27: judged from 10 moves (the lander's bots move a median of 20 times).
    ("BOT", "synthetic_pointer_path_v1", _desktop(path=_jumps(n=15), signals={"webdriverPatched": True})),
)

# Frozen gate of policy 15.
SYNTHETIC_DEVICE_RULE_GATE_V15 = {
    "rules": ["synthetic_typing_v1", "synthetic_pointer_v1"],
    "positive_cases": 3, "negative_cases": 8, "passed": 11,
    "fixture_fingerprint": "5727b7e21ed1e868cd94b1566219b6632023c45463e021c07bda389e9e867de1",
}

# Frozen gate of policies 16-21 (typing on interval CV < 0.10 or hold < 12 ms alone).
SYNTHETIC_DEVICE_RULE_GATE_V16 = {
    "rules": ["synthetic_typing_v1", "synthetic_pointer_v1"],
    "positive_cases": 4, "negative_cases": 9, "passed": 13,
    "fixture_fingerprint": "47c4086dc5817b2bf0f60d7c5e2bafe77cbc2254ff875f4291272fd3604a1442",
}

# Frozen gate of policy 26.
SYNTHETIC_DEVICE_RULE_GATE_V26 = {
    "rules": ["synthetic_typing_v1", "synthetic_pointer_v1", "synthetic_pointer_path_v1"],
    "positive_cases": 8, "negative_cases": 11, "passed": 19,
    "fixture_fingerprint": "dddec32ab87e060040e499bf7106d8b66f600ced05e62561d207ebcedc578d47",
}

# Frozen gate of policies 22-25.
SYNTHETIC_DEVICE_RULE_GATE_V22 = {
    "rules": ["synthetic_typing_v1", "synthetic_pointer_v1"],
    "positive_cases": 5, "negative_cases": 11, "passed": 16,
    "fixture_fingerprint": "de55096d15e0da6cb404b0630db77af1623ebb7978e91adecd4e52bfa873e646",
}

SYNTHETIC_DEVICE_RULE_GATE = {
    "rules": ["synthetic_typing_v1", "synthetic_pointer_v1", "synthetic_pointer_path_v1"],
    "positive_cases": sum(expected == "BOT" for expected, _, _ in SYNTHETIC_DEVICE_CASES),
    "negative_cases": sum(expected != "BOT" for expected, _, _ in SYNTHETIC_DEVICE_CASES),
    "passed": len(SYNTHETIC_DEVICE_CASES),
    "fixture_fingerprint": hashlib.sha256(
        json.dumps(SYNTHETIC_DEVICE_CASES, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest(),
}


def _finger(x, y, radius=(36.4, 36.4), force=0.0, spread=0.0, steps=(6, 14, 26, 38, 40, 30, 18, 8, 3)):
    """A thumb flick: accelerates, slows, drifts sideways; contact as the device reports it."""
    points, t = [[0.0, x, y, radius[0], radius[1], force]], 0.0
    for i, step in enumerate(steps):
        t += 16.7
        x += 0.4 * i - 0.6
        y -= step
        points.append([round(t, 1), round(x, 1), round(y, 1), round(radius[0] + spread * i, 1),
                       round(radius[1] + spread * i, 1), round(max(0.0, force - spread * i / 100), 2)])
    return points


def _tap(x, y, ms=84.0, radius=(36.4, 36.4), force=0.0):
    return [[0.0, x, y, radius[0], radius[1], force], [ms, x + 0.5, y, radius[0], radius[1], force]]


def _phone(ua, platform, renderer, gestures, touch_points=5, memory=None, cores=None, times=None,
           fingerprint_extra=None, **kwargs):
    fingerprint = {"platform": platform, "maxTouchPoints": touch_points, **(fingerprint_extra or {}),
                   **({"deviceMemory": memory} if memory is not None else {}),
                   **({"hardwareConcurrency": cores} if cores is not None else {})}
    payload = _automation(browser_ua=ua, http_ua=ua, renderer=renderer, fingerprint=fingerprint, **kwargs)
    times = times or [1000 * i for i in range(len(gestures))]
    payload["mouse"]["touch"] = {"gestures": [{"t0": t, "points": g} for t, g in zip(times, gestures)],
                                 "total": len(gestures), "viewport": [390, 763], "dpr": 3}
    return payload


_WINDOWS_CHROME_34 = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/157.0.0.0 Safari/537.36")
_IPAD_DESKTOP = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                 "Version/26.6 Safari/605.1.15")
_MAC_CHROME = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
               "Chrome/155.0.0.0 Safari/537.36")
_EMULATOR_GPU = "Android Emulator OpenGL ES Translator (Google SwiftShader)"
_IOS_HAND = [_finger(150 + 9 * i, 620) for i in range(4)] + [_tap(180, 324), _tap(210, 500, 97)]
_ANDROID_HAND = [_finger(140 + 7 * i, 640, radius=(11.5, 10.0), force=0.42, spread=0.3) for i in range(4)] + [
    _tap(180, 324, radius=(10.9, 9.8), force=0.38)]
_CDP_SWIPE = [[i * 2.0, 200.0 + i, 700.0 - i * 50.0, 1, 1, 1] for i in range(11)]
_RULER_SWIPE = [[i * 16.0, 200.0, 700.0 - i * 40.0, 11.5, 10.0, 0.4] for i in range(9)]

# Frozen gate of policy 18 (its fixtures expected every non-HUMAN, non-BOT phone
# to stay insufficient; policy 19 makes phones with evidence against them final).
MOBILE_HUMAN_RULE_GATE_V18 = {
    "rules": ["mobile_clean_environment_v1"],
    "positive_cases": 3, "negative_cases": 9, "passed": 12,
    "fixture_fingerprint": "d08211f325c91c775f97278a7135a6d2c4d5c8ad0399efeb7cde6a843ae22c17",
}

_IOS18 = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_7_8 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "GSA/443.5.99 Mobile/15E148 Safari/604.1")
_IOS16 = ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_7_10 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "Version/16.6 Mobile/15E148 Safari/604.1")
_ANDROID10 = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/156.0.0.0 Mobile Safari/537.36")
_ADRENO = "ANGLE (Qualcomm, Adreno (TM) 610, OpenGL ES 3.2)"
_HOST_GPU = "ANGLE (NVIDIA, NVIDIA GeForce GTX 1650 Direct3D11 vs_5_0 ps_5_0, D3D11)"
# A low-end Android phone on the live site (2026-10-27): no pressure or size sensor.
_LOW_END_HAND = [
    [[0.0, 114.5, 413.0, 0.3, 0.3, 1.0], [47.0, 113.5, 422.0, 0.3, 0.3, 1.0], [60.0, 115.5, 446.5, 0.3, 0.3, 1.0],
     [165.0, 111.5, 575.0, 0.3, 0.3, 1.0], [165.3, 111.5, 575.0, 0.3, 0.3, 0.0]],
    [[0.0, 110.5, 372.5, 0.3, 0.3, 1.0], [40.7, 111.5, 381.0, 0.3, 0.3, 1.0], [58.3, 113.5, 397.0, 0.3, 0.3, 1.0],
     [163.8, 121.0, 497.0, 0.3, 0.3, 1.0], [164.0, 121.0, 497.0, 0.3, 0.3, 0.0]],
    [[0.0, 96.5, 297.5, 0.3, 0.3, 1.0], [27.1, 99.5, 308.5, 0.3, 0.3, 1.0], [43.0, 106.0, 328.0, 0.3, 0.3, 1.0],
     [147.0, 130.0, 469.5, 0.3, 0.3, 1.0], [147.4, 130.0, 469.5, 0.3, 0.3, 0.0]],
]
_NO_CONTACT_HAND = [[[p[0], p[1], p[2], None, None, None] for p in g] for g in _IOS_HAND]
_SAME_BUTTON = [_tap(180 + dx, 324 + dy, ms) for dx, dy, ms in
                ((0, 0, 84), (2, -1, 61), (-1, 2, 95), (1, 1, 72), (-2, 0, 88), (0, -2, 66))]
_SAME_BUTTON_TIMES = [1000, 1650, 2480, 3010, 3920, 4410]
_AUTOCLICK = [_tap(180, 324, 40, radius=(0.3, 0.3), force=1.0) for _ in range(6)] + _ANDROID_HAND[:3]
_REPLAY = [_finger(150, 640, radius=(11.5, 10.0), force=0.42, spread=0.3)] * 3 + _ANDROID_HAND[4:]
_SPOOFED = {"platformMismatch": True}
_ANDROID_SAMSUNG = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "SamsungBrowser/28.0 Chrome/130.0.0.0 Mobile Safari/537.36")


def _seen(payload, first_touch_ms=900, shown=True, hints=None, timezone=None, country=None, motion=None,
          visible_ms=8000):
    """Policy 33 context: page presence (collector 1.16), Client Hints, time zone and IP country
    (policy 35: and the device motion summary)."""
    payload["mouse"]["presence"] = {
        "prerendered": not shown, "initialVisibility": "visible" if shown else "prerender",
        "firstVisibleMs": 0 if shown else None, "visibleMs": visible_ms if shown else 0, "hiddenCount": 0,
        "firstTouchMs": first_touch_ms if shown else None, "scrolls": 2, "maxScrollRatio": 0.6,
        "motion": motion or {"status": "unsupported"},
    }
    if hints:
        payload["botd"]["profile"] = {"schema": "browser-profile-v1", "main": {"clientHints": hints}}
    if timezone:
        payload["fingerprint"]["timezone"] = timezone
    if country:
        payload["_server_headers"]["ip_country"] = country
    return payload
_PATCHED = {"navigatorGetterPatched": True}
# Policy 35 motion summaries measured on production (13-14 Nov 2026): a phone lying on a table
# (tilted 2.3 degrees by its camera bump), one held in a hand, and the emulated sensor of an
# anti-detect fleet (perfectly level at 9.80 m/s^2, 60 Hz, constant jitter).
_TABLE_MOTION = {"status": "ok", "events": 400, "intervalMs": 16.8, "gravity": 9.71, "tiltDeg": 2.3,
                 "linearSd": 0.021, "gravitySd": 0.022, "rotationMean": 0.09, "rotationSd": 0.05}
_HAND_MOTION = {"status": "ok", "events": 400, "intervalMs": 17.8, "gravity": 9.92, "tiltDeg": 41.0,
                "linearSd": 0.21, "gravitySd": 0.36, "rotationMean": 1.6, "rotationSd": 4.3}
_EMULATED_MOTION = {"status": "ok", "events": 400, "intervalMs": 16.7, "gravity": 9.8, "tiltDeg": 0.0,
                    "linearSd": 0.072, "gravitySd": 0.072, "rotationMean": 0.112, "rotationSd": 0.049}
_S23 = {"model": "SM-S918B", "architecture": "", "platformVersion": "14.0.0", "mobile": True}
# Policy 44: a short visit to a page with a phone in a hand, as collector 1.16-1.17 often reported it
# (the first second only): 12 events, tilted, trembling and turning; 6 events of the same; 12 events
# from a phone without a gyroscope.
_GLANCE_HAND_MOTION = {"status": "ok", "events": 12, "intervalMs": 21.0, "gravity": 9.84, "tiltDeg": 38.0,
                       "linearSd": 0.09, "gravitySd": 0.2, "rotationMean": 0.9, "rotationSd": 0.6}
_GLANCE_FEW_MOTION = {**_GLANCE_HAND_MOTION, "events": 6}
_GLANCE_NO_GYRO_MOTION = {**_GLANCE_HAND_MOTION, "rotationMean": None, "rotationSd": None}
# Policy 46: a budget phone without a gyroscope held in a hand (120 events, tilted, trembling, its gravity
# vector moving); the same with 40 events; the same phone still on a stand.
_NO_GYRO_HAND_MOTION = {"status": "ok", "events": 120, "intervalMs": 20.0, "gravity": 9.8, "tiltDeg": 34.0,
                        "linearSd": 0.08, "gravitySd": 0.12, "rotationMean": None, "rotationSd": None}
_NO_GYRO_SHORT_MOTION = {**_NO_GYRO_HAND_MOTION, "events": 40}
_NO_GYRO_STAND_MOTION = {**_NO_GYRO_HAND_MOTION, "tiltDeg": 62.0, "linearSd": 0.01, "gravitySd": 0.012}
# Policy 47: a Samsung (Mali-G57) whose Chrome asks for desktop sites, as recorded in a controlled test
# (18 Nov 2026): X11 Linux x86_64 user agent, navigator.platform "Linux armv81", 5 touch points, no plugins,
# and Chrome's desktop Client Hints (x86, Linux, not mobile, no model). A touch-screen laptop has an x86
# platform and a laptop GPU.
_DESKTOP_SITE_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/157.0.0.0 Safari/537.36")
_MALI = "ANGLE (ARM, Mali-G57, OpenGL ES 3.2)"
_DESKTOP_SITE_HINTS = {"architecture": "x86", "bitness": "64", "mobile": False, "model": "", "platform": "Linux",
                       "platformVersion": ""}
_LAPTOP_GPU = "ANGLE (Intel, Mesa Intel(R) UHD Graphics 620 (KBL GT2), OpenGL 4.6)"
# Policy 49: someone drumming on the Spin page's button (a Mali-G52 phone, Nov 2026): six taps within 0.5 px at
# a steady ~5 Hz, the finger's contact changing and presses of 87-150 ms; the same drumming on a phone that
# reports no contact size or pressure, its presses spread like a person's; an iPhone pressing for 4-13 ms with
# the same contact every time, at a fixed rate.
_DRUMMING = [_tap(105.5 + dx, 408.0 + dy, ms, radius=(r, r), force=1.0) for dx, dy, ms, r in (
    (0.0, -0.5, 97.0, 2.0), (0.5, -0.5, 97.1, 1.3), (0.5, -0.5, 95.5, 1.5), (0.0, 0.0, 86.7, 2.0),
    (0.0, 0.5, 93.3, 2.3), (-0.5, 0.0, 150.3, 1.8))]
_DRUMMING_TIMES = [9384, 9618, 9822, 10034, 10237, 10451]
_DRUMMING_NO_SENSOR = [_tap(87.9, 417.9, ms, radius=(0.3, 0.3), force=1.0)
                       for ms in (94.5, 61.2, 93.2, 124.4, 117.9, 107.6)]
_IPHONE_AUTOCLICK = [_tap(302.0, 506.0, ms, radius=(26.7, 26.7), force=0.0) for ms in (8.0, 4.0, 5.0, 9.0, 7.0, 13.0)]
_IPHONE_AUTOCLICK_TIMES = [1000, 1700, 2400, 3100, 3800, 4500]
_MALI_G52 = "ANGLE (ARM, Mali-G52 MC2, OpenGL ES 3.2)"
# Policy 50: production phones (Nov 2026) with a few taps reported at 0 ms among presses of 30-150 ms.
_QUIRK_ZERO_TAPS = [_tap(x, y, ms, radius=(11.5, 10.0), force=0.42) for x, y, ms in (
    (120.0, 300.0, 84.0), (212.5, 455.0, 0.0), (180.0, 610.5, 112.0), (95.5, 402.0, 67.0), (240.0, 520.0, 0.0),
    (150.5, 350.0, 96.0))]
_MOSTLY_ZERO_TAPS = [_tap(x, y, ms, radius=(11.5, 10.0), force=0.42) for x, y, ms in (
    (120.0, 300.0, 0.0), (212.5, 455.0, 0.0), (180.0, 610.5, 112.0), (95.5, 402.0, 0.0), (240.0, 520.0, 0.0),
    (150.5, 350.0, 96.0))]
_QUIRK_TIMES = [1200, 2950, 4100, 6400, 7350, 9800]
# Policy 43: the Spin farm's sensor (one event without gravity over 30-60 s of a visible page).
_SENSORLESS_MOTION = {"status": "ok", "events": 1, "intervalMs": None, "gravity": 0.0, "tiltDeg": None,
                      "linearSd": None, "gravitySd": None, "rotationMean": None, "rotationSd": None}
# Policy 39: a Redmi (220333QAG) lying on a desk in a controlled test (16 Nov 2026): perfectly level at
# 9.80 m/s^2 like the emulator, but its gravity channel still and no gyroscope.
_LEVEL_LOW_END_MOTION = {"status": "ok", "events": 120, "intervalMs": 80.0, "gravity": 9.8, "tiltDeg": 0.0,
                         "linearSd": 0.335, "gravitySd": 0.0, "rotationMean": None, "rotationSd": None}

# Policy 19 fixtures: (verdict, decision state, decision basis, payload).
# Contact values of real phones measured on the live site (2026-10-27): iPhone
# force 0 with radius 24.3/36.4/48.6; a low-end Android radius 0.3, force 1,
# release 0. Stealth bots measured the same day: Playwright WebKit (iPhone, iPad)
# and Chromium (Pixel 7) with navigator.platform/webdriver/maxTouchPoints patched
# and CDP touches with finger-like contact.
MOBILE_RULE_CASES_V50 = (
    # People: iPhone (old and current UA), Android flagship and low-end, iPad in
    # desktop mode, iOS 16 without contact radius (not judged), and someone tapping
    # one button six times (the finger never lands twice on the same point).
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_IPHONE, "iPhone", "Apple GPU", _IOS_HAND)),
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_IOS18, "iPhone", "Apple GPU", _IOS_HAND)),
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_PIXEL, "Linux aarch64", "Mali-G710", _ANDROID_HAND, memory=8)),
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_ANDROID10, "Linux armv81", _ADRENO, _LOW_END_HAND,
                                                          memory=4, cores=8)),
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_IPAD_DESKTOP, "MacIntel", "Apple GPU", _IOS_HAND)),
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_IOS16, "iPhone", "Apple GPU", _NO_CONTACT_HAND)),
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_IOS18, "iPhone", "Apple GPU", _SAME_BUTTON,
                                                          times=_SAME_BUTTON_TIMES)),
    # Not enough to judge (policy 33: one or two real touches are a HUMAN of lower confidence).
    ("HUMAN", "FINAL", "mobile_light_touch", _phone(_IPHONE, "iPhone", "Apple GPU", _IOS_HAND[:2])),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _phone(None, "Win32", _D3D, _ANDROID_HAND, touch_points=10)),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _phone(_MAC_CHROME, "MacIntel", "Apple GPU", _IOS_HAND)),
    # Judged, with evidence against: CDP contact, ruler swipes, replayed swipes,
    # emulators (Android Studio, a host GPU as in LDPlayer/BlueStacks), a cloud
    # address, a server CPU.
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_PIXEL, "Linux aarch64", "Mali-G710", [_CDP_SWIPE] * 4, memory=8)),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_PIXEL, "Linux aarch64", "Mali-G710",
                                               [_RULER_SWIPE] * 3 + _ANDROID_HAND, memory=8)),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_PIXEL, "Linux aarch64", "Mali-G710", _REPLAY, memory=8)),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_PIXEL, "Linux x86_64", _EMULATOR_GPU, _ANDROID_HAND,
                                               touch_points=10, memory=2)),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_ANDROID10, "Linux armv81", _HOST_GPU, _ANDROID_HAND, memory=8)),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_IPHONE, "iPhone", "Apple GPU", _IOS_HAND, datacenter="gcp")),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND, cores=49)),
    # Bots: desktop emulation, stealth WebKit iPhone and Chromium Pixel (platform
    # patched; the worker keeps the real one), an autoclicker, a webdriver flag.
    ("BOT", "FINAL", "mobile_emulation", _phone(_IPHONE, "Win32", _D3D, _IOS_HAND, touch_points=1, memory=16)),
    ("BOT", "FINAL", "mobile_emulation", _phone(_IOS18, "iPhone", "Apple GPU", _NO_CONTACT_HAND, cores=8,
                                                worker=_SPOOFED, signals=_PATCHED)),
    ("BOT", "FINAL", "mobile_emulation", _phone(_PIXEL, "Linux armv81", _D3D, _ANDROID_HAND, memory=8,
                                                worker=_SPOOFED, signals=_PATCHED)),
    ("BOT", "FINAL", "touch_automation", _phone(_ANDROID10, "Linux armv81", _ADRENO, _AUTOCLICK, memory=4,
                                                times=[1000 + 500 * i for i in range(9)])),
    ("BOT", "FINAL", "automation_marker", _phone(_PIXEL, "Linux aarch64", "Mali-G710", _ANDROID_HAND, memory=8,
                                                 detectors={"webdriver": True})),
    # Policy 24: a phone page the gateway served stays human; telemetry without one, or a
    # device starting sessions non-stop, is judged with evidence against it.
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_IOS18, "iPhone", "Apple GPU", _IOS_HAND,
                                                          headers={"page_view": "verified", "device_sessions": 2})),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_IOS18, "iPhone", "Apple GPU", _IOS_HAND,
                                               headers={"page_view": "missing"})),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_ANDROID10, "Linux armv81", _ADRENO, _LOW_END_HAND, memory=4, cores=8,
                                               headers={"page_view": "verified", "device_sessions": 40})),
    # Policy 26: navigator.webdriver redefined withholds a HUMAN verdict from a phone, and
    # makes a phone with too little input to judge a final SUSPECT.
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_IOS18, "iPhone", "Apple GPU", _IOS_HAND,
                                               signals={"webdriverPatched": True})),
    ("SUSPECT", "FINAL", "client_forgery", _phone(_IOS18, "iPhone", "Apple GPU", _IOS_HAND[:2],
                                                  signals={"webdriverPatched": True})),
    # Policy 33: one real tap on a clean Android phone that was seen is a HUMAN of lower
    # confidence; a page nobody saw stays insufficient; a tap 40 ms after the page appeared,
    # an emulator (by Client Hints or renderer) and a time zone of another country count
    # against a phone however few its gestures.
    ("HUMAN", "FINAL", "mobile_light_touch", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                          memory=4, cores=8), timezone="Asia/Jakarta", country="ID")),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                            memory=4, cores=8), shown=False)),
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                     memory=4, cores=8), first_touch_ms=40)),
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_PIXEL, "Linux aarch64", "Mali-G710", _ANDROID_HAND, memory=8),
                                              hints={"model": "sdk_gphone64_x86_64", "architecture": "x86"})),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_PIXEL, "Linux x86_64", _EMULATOR_GPU, _ANDROID_HAND[4:],
                                               touch_points=10, memory=2)),
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                     memory=4, cores=8), timezone="Asia/Jakarta", country="US")),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _phone(_IPHONE, "iPhone", "Apple GPU", [])),
    # Policy 35: a real phone on a table or in a hand stays human; emulated motion counts against a
    # phone with or without touches; a Galaxy S23 reporting 4 GB contradicts itself (8 GB stays human);
    # a calibration seen on three claimed models counts against a phone, on two it does not.
    ("HUMAN", "FINAL", "mobile_light_touch", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                          memory=4, cores=8), motion=_TABLE_MOTION)),
    ("HUMAN", "FINAL", "mobile_clean_environment", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND,
                                                                memory=8, cores=8), hints=_S23, motion=_HAND_MOTION)),
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                     memory=4, cores=8), motion=_EMULATED_MOTION)),
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8),
                                              first_touch_ms=None, motion=_EMULATED_MOTION)),
    ("SUSPECT", "FINAL", "client_forgery", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8),
                                                 first_touch_ms=None, hints=_S23, motion=_TABLE_MOTION)),
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8,
                                                     headers={"sensor_signature_models": 3}),
                                              first_touch_ms=None, motion=_TABLE_MOTION)),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8,
                                                            headers={"sensor_signature_models": 2}),
                                                     first_touch_ms=None, motion=_TABLE_MOTION)),
    # Policy 36: emulated motion with a second, independent channel is a BOT: an audio fingerprint no
    # other phone reported, a time zone of another country, a browser contradiction (a Galaxy S23
    # reporting 4 GB). Emulated motion alone, or a new audio fingerprint alone, stays SUSPECT; an audio
    # fingerprint other phones share changes nothing.
    ("BOT", "FINAL", "emulated_phone", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                    memory=4, cores=8, headers={"audio_hash_sessions": 0}),
                                             motion=_EMULATED_MOTION)),
    ("BOT", "FINAL", "emulated_phone", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8),
                                             first_touch_ms=None, motion=_EMULATED_MOTION,
                                             timezone="America/New_York", country="VN")),
    ("BOT", "FINAL", "emulated_phone", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                    memory=4, cores=8), hints=_S23, motion=_EMULATED_MOTION)),
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                     memory=4, cores=8, headers={"audio_hash_sessions": 3}),
                                              motion=_EMULATED_MOTION)),
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                     memory=4, cores=8, headers={"audio_hash_sessions": 0}),
                                              motion=_HAND_MOTION)),
    ("HUMAN", "FINAL", "mobile_light_touch", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                          memory=4, cores=8, headers={"audio_hash_sessions": 4}),
                                                   motion=_HAND_MOTION)),
    # Policy 37: a phone without interaction whose configuration was seen 30+ times in a day without a
    # single interaction is a final SUSPECT; 29 such sessions, or one interactive among them, change
    # nothing; a phone that touched the screen is judged on its own touches.
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8,
                                                     headers={"cohort_sessions": 30, "cohort_interactive": 0}),
                                              first_touch_ms=None, motion=_TABLE_MOTION)),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                            cores=8, headers={"cohort_sessions": 29,
                                                                              "cohort_interactive": 0}),
                                                     first_touch_ms=None, motion=_TABLE_MOTION)),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                            cores=8, headers={"cohort_sessions": 40,
                                                                              "cohort_interactive": 8}),
                                                     first_touch_ms=None, motion=_TABLE_MOTION)),
    # Policy 38: 2 interactions in 77 sessions (the Thai cohort) are still inert.
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8,
                                                     headers={"cohort_sessions": 77, "cohort_interactive": 2}),
                                              first_touch_ms=None, motion=_TABLE_MOTION)),
    ("HUMAN", "FINAL", "mobile_light_touch", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                          memory=4, cores=8, headers={"cohort_sessions": 80,
                                                                                      "cohort_interactive": 0}),
                                                   motion=_HAND_MOTION)),
    # Policy 39: the real low-end phone lying level is not emulated motion, with a tap or without, even
    # with a time zone of another country beside it.
    ("HUMAN", "FINAL", "mobile_light_touch", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                          memory=4, cores=8), motion=_LEVEL_LOW_END_MOTION)),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                            cores=8), first_touch_ms=None,
                                                     motion=_LEVEL_LOW_END_MOTION)),
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8),
                                              first_touch_ms=None, motion=_LEVEL_LOW_END_MOTION,
                                              timezone="America/New_York", country="VN")),
    # Policy 43: an untouched phone held in a hand, nothing against it, is a HUMAN of the lowest
    # confidence; lying on a table it stays insufficient; held, but with a time zone of another country
    # or a page nobody saw, it is not a HUMAN.
    ("HUMAN", "FINAL", "mobile_held_device", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                          cores=8), first_touch_ms=None, motion=_HAND_MOTION)),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                            cores=8), first_touch_ms=None, motion=_TABLE_MOTION)),
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8),
                                              first_touch_ms=None, motion=_HAND_MOTION,
                                              timezone="America/New_York", country="VN")),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                            cores=8), shown=False, motion=_HAND_MOTION)),
    # Policy 43: motion sensors that do not stream and an audio stack nobody else reported convict, with
    # the farm's single tap or without; either alone does not.
    ("BOT", "FINAL", "sensorless_phone", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                      memory=4, cores=8, headers={"audio_hash_sessions": 0}),
                                               first_touch_ms=31000, motion=_SENSORLESS_MOTION, visible_ms=40000)),
    ("BOT", "FINAL", "sensorless_phone", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8,
                                                      headers={"audio_hash_sessions": 0}),
                                               first_touch_ms=None, motion=_SENSORLESS_MOTION, visible_ms=40000)),
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                     memory=4, cores=8, headers={"audio_hash_sessions": 0}),
                                              first_touch_ms=31000, motion=_HAND_MOTION, visible_ms=40000)),
    ("HUMAN", "FINAL", "mobile_light_touch", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                          memory=4, cores=8, headers={"audio_hash_sessions": 4}),
                                                   first_touch_ms=31000, motion=_SENSORLESS_MOTION,
                                                   visible_ms=40000)),
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND[4:],
                                                     memory=4, cores=8, headers={"audio_hash_sessions": 0}),
                                              first_touch_ms=3000, motion=_SENSORLESS_MOTION, visible_ms=6000)),
    # Policy 44: held in a hand over 8+ events is enough; 6 events, or no gyroscope, is not.
    ("HUMAN", "FINAL", "mobile_held_device", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                          cores=8), first_touch_ms=None, motion=_GLANCE_HAND_MOTION,
                                                   visible_ms=3500)),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                            cores=8), first_touch_ms=None, motion=_GLANCE_FEW_MOTION,
                                                     visible_ms=3500)),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                            cores=8), first_touch_ms=None,
                                                     motion=_GLANCE_NO_GYRO_MOTION, visible_ms=3500)),
    # Policy 46: a phone without a gyroscope held in a hand is a HUMAN of the lowest confidence from 50
    # events; with 40, or still on a stand, it stays insufficient.
    ("HUMAN", "FINAL", "mobile_held_device", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                          cores=8), first_touch_ms=None, motion=_NO_GYRO_HAND_MOTION)),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                            cores=8), first_touch_ms=None, motion=_NO_GYRO_SHORT_MOTION)),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                            cores=8), first_touch_ms=None, motion=_NO_GYRO_STAND_MOTION)),
    # Policy 47: a phone whose Chrome asks for desktop sites is judged as a phone: touched, HUMAN; held in a
    # hand, HUMAN (the x86 Client Hint is Chrome's own); an emulator's model name still counts against it.
    # Without a touch screen it is not one, and a touch-screen laptop stays a desktop without mouse input.
    ("HUMAN", "FINAL", "mobile_clean_environment", _seen(_phone(_DESKTOP_SITE_UA, "Linux armv81", _MALI, _ANDROID_HAND,
                                                                memory=2, cores=8,
                                                                fingerprint_extra={"pluginsLength": 0}),
                                                         hints=_DESKTOP_SITE_HINTS, motion=_HAND_MOTION)),
    ("HUMAN", "FINAL", "mobile_held_device", _seen(_phone(_DESKTOP_SITE_UA, "Linux armv81", _MALI, [], memory=2,
                                                          cores=8, fingerprint_extra={"pluginsLength": 0}),
                                                   first_touch_ms=None, hints=_DESKTOP_SITE_HINTS,
                                                   motion=_HAND_MOTION)),
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_DESKTOP_SITE_UA, "Linux armv81", _MALI, _ANDROID_HAND,
                                                     memory=2, cores=8, fingerprint_extra={"pluginsLength": 0}),
                                              hints={**_DESKTOP_SITE_HINTS, "model": "sdk_gphone64_arm64"},
                                              motion=_HAND_MOTION)),
    ("SUSPECT", "FINAL", "client_forgery", _seen(_phone(_DESKTOP_SITE_UA, "Linux armv81", _MALI, [], touch_points=0,
                                                        memory=2, cores=8, fingerprint_extra={"pluginsLength": 0}),
                                                 first_touch_ms=None, hints=_DESKTOP_SITE_HINTS)),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _seen(_phone(_DESKTOP_SITE_UA, "Linux x86_64", _LAPTOP_GPU,
                                                            _ANDROID_HAND, touch_points=10, memory=8, cores=8,
                                                            fingerprint_extra={"pluginsLength": 5}),
                                                     hints={**_DESKTOP_SITE_HINTS, "platformVersion": "6.8.0"})),
    # Policy 49: drumming on one button is a person's, on a phone with or without contact sensors; an iPhone
    # pressing for a few milliseconds with the same contact at a fixed rate is an autoclicker.
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_ANDROID10, "Linux armv81", _MALI_G52, _DRUMMING, memory=4,
                                                          cores=8, times=_DRUMMING_TIMES)),
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_ANDROID10, "Linux armv81", _ADRENO, _DRUMMING_NO_SENSOR,
                                                          memory=4, cores=8, times=_DRUMMING_TIMES)),
    ("BOT", "FINAL", "touch_automation", _phone(_IOS18, "iPhone", "Apple GPU", _IPHONE_AUTOCLICK,
                                                times=_IPHONE_AUTOCLICK_TIMES)),
    # Policy 50: two taps reported at 0 ms among four real presses are a touch screen's quirk (HUMAN); taps at
    # 0 ms most of the time remain evidence against a clean phone (SUSPECT).
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_ANDROID10, "Linux armv81", _ADRENO, _QUIRK_ZERO_TAPS,
                                                          memory=4, cores=8, times=_QUIRK_TIMES)),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_ANDROID10, "Linux armv81", _ADRENO, _MOSTLY_ZERO_TAPS,
                                               memory=4, cores=8, times=_QUIRK_TIMES)),
)

# Policy 51: a phone touching the page while its motion sensor stays silent for 40 s (the farm of policy 43 without
# its novel audio hash) is no longer a HUMAN. The policy 43 fixture of one late touch (index 62, HUMAN through
# policy 50) becomes a final SUSPECT; three touches too. The cases through policy 50 stay as they were in
# MOBILE_RULE_CASES_V50, which the frozen gates were computed on.
MOBILE_RULE_CASES = tuple(
    ("SUSPECT", "FINAL", "mobile_risk", case[3]) if index == 62 else case
    for index, case in enumerate(MOBILE_RULE_CASES_V50)
) + (
    ("SUSPECT", "FINAL", "mobile_risk", _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO,
                                                     [_tap(120, 300), _tap(212, 455, 96.0), _tap(180, 610, 71.0)],
                                                     memory=4, cores=8, headers={"audio_hash_sessions": 4},
                                                     times=[25000, 28000, 33000]),
                                              first_touch_ms=25000, motion=_SENSORLESS_MOTION, visible_ms=40000)),
)

# Frozen gate of policies 19-23.
MOBILE_RULE_GATE_V19 = {
    "rules": ["mobile_clean_environment_v1", "mobile_risk_v1", "autoclick_taps_v1", "mobile_emulation_v1"],
    "human_cases": 7, "suspect_cases": 10, "bot_cases": 5, "passed": 22,
    "fixture_fingerprint": "ab08fe3f334ac3dfa9b1f68431917fee4347a810d1932f4dd7fc1353ff4a8027",
}

# Frozen gate of policies 24-25.
MOBILE_RULE_GATE_V24 = {
    "rules": ["mobile_clean_environment_v1", "mobile_risk_v1", "autoclick_taps_v1", "mobile_emulation_v1"],
    "human_cases": 8, "suspect_cases": 12, "bot_cases": 5, "passed": 25,
    "fixture_fingerprint": "ba0e7289d8f4ebb10c1ef52a696599a8dc41a5de765b9ac6ca7b1115deb6031c",
}

# Frozen gate of policies 26-32.
MOBILE_RULE_GATE_V26 = {
    "rules": ["mobile_clean_environment_v1", "mobile_risk_v1", "autoclick_taps_v1", "mobile_emulation_v1"],
    "human_cases": 8, "suspect_cases": 14, "bot_cases": 5, "passed": 27,
    "fixture_fingerprint": "1b697a27897dc32b31e2a5adba9432d5c1f163ac2eeb03587435bab1c0da2a0d",
}

# Frozen gate of policies 33-34.
MOBILE_RULE_GATE_V33 = {
    "rules": ["mobile_clean_environment_v1", "mobile_light_touch_v1", "mobile_risk_v1", "autoclick_taps_v1",
              "mobile_emulation_v1"],
    "human_cases": 10, "suspect_cases": 19, "bot_cases": 5, "passed": 34,
    "fixture_fingerprint": "edb7dec1d6159bfcc841814f0855f64fe0c9296a001e54f9821debb006dc4cfe",
}

# Frozen gate of policy 35.
MOBILE_RULE_GATE_V35 = {
    "rules": ["mobile_clean_environment_v1", "mobile_light_touch_v1", "mobile_risk_v1", "autoclick_taps_v1",
              "mobile_emulation_v1", "synthetic_motion_v1", "model_memory_mismatch_v1", "shared_sensor_signature_v1"],
    "human_cases": 12, "suspect_cases": 24, "bot_cases": 5, "passed": 41,
    "fixture_fingerprint": "b19da854b7f965b451c80f4c2349edbfbad324b23a12b9f6027d220e149354b1",
}

# Frozen gate of policy 36.
MOBILE_RULE_GATE_V36 = {
    "rules": ["mobile_clean_environment_v1", "mobile_light_touch_v1", "mobile_risk_v1", "autoclick_taps_v1",
              "mobile_emulation_v1", "synthetic_motion_v1", "model_memory_mismatch_v1", "shared_sensor_signature_v1",
              "emulated_phone_v1", "audio_novel_v1"],
    "human_cases": 13, "suspect_cases": 26, "bot_cases": 8, "passed": 47,
    "fixture_fingerprint": "85a18d60aea1c7296beed35891ac6bf597c166c95321dce7db3b391f24c7d395",
}

# Frozen gate of policy 37.
MOBILE_RULE_GATE_V37 = {
    "rules": ["mobile_clean_environment_v1", "mobile_light_touch_v1", "mobile_risk_v1", "autoclick_taps_v1",
              "mobile_emulation_v1", "synthetic_motion_v1", "model_memory_mismatch_v1", "shared_sensor_signature_v1",
              "emulated_phone_v1", "audio_novel_v1", "inert_cohort_v1"],
    "human_cases": 14, "suspect_cases": 29, "bot_cases": 8, "passed": 51,
    "fixture_fingerprint": "31d5d1ffe22c168882ff21dc4b26cd3f5ade25d65aeb18f489a8b7a272fc0c3d",
}

# Frozen gate of policy 38.
MOBILE_RULE_GATE_V38 = {
    "rules": ["mobile_clean_environment_v1", "mobile_light_touch_v1", "mobile_risk_v1", "autoclick_taps_v1",
              "mobile_emulation_v1", "synthetic_motion_v1", "model_memory_mismatch_v1", "shared_sensor_signature_v1",
              "emulated_phone_v1", "audio_novel_v1", "inert_cohort_v2"],
    "human_cases": 14, "suspect_cases": 30, "bot_cases": 8, "passed": 52,
    "fixture_fingerprint": "4ea7b23cbc9300289ccdab4fda2fb79bac5379ca7d1124bd332960578f032e3e",
}

# Frozen gate of policies 39-42.
MOBILE_RULE_GATE_V42 = {
    "rules": ["mobile_clean_environment_v1", "mobile_light_touch_v1", "mobile_risk_v1", "autoclick_taps_v1",
              "mobile_emulation_v1", "synthetic_motion_v2", "model_memory_mismatch_v1", "shared_sensor_signature_v1",
              "emulated_phone_v1", "audio_novel_v1", "inert_cohort_v2"],
    "human_cases": 15, "suspect_cases": 32, "bot_cases": 8, "passed": 55,
    "fixture_fingerprint": "cf82c9c9084f954a98ac4d7921c42167fead192cd9e8ec11df641bed38b892dc",
}

# Frozen gate of policy 43.
MOBILE_RULE_GATE_V43 = {
    "rules": ["mobile_clean_environment_v1", "mobile_light_touch_v1", "mobile_risk_v1", "autoclick_taps_v1",
              "mobile_emulation_v1", "synthetic_motion_v2", "model_memory_mismatch_v1", "shared_sensor_signature_v1",
              "emulated_phone_v1", "audio_novel_v1", "inert_cohort_v2", "mobile_held_device_v1",
              "sensorless_phone_v1"],
    "human_cases": 17, "suspect_cases": 37, "bot_cases": 10, "passed": 64,
    "fixture_fingerprint": "71a3af7f16a88ef7b9f461026cc28b7add1de7a131f4a0d79e0346768166b562",
}

# Frozen gate of policies 44-45.
MOBILE_RULE_GATE_V45 = {
    "rules": ["mobile_clean_environment_v1", "mobile_light_touch_v1", "mobile_risk_v1", "autoclick_taps_v1",
              "mobile_emulation_v1", "synthetic_motion_v2", "model_memory_mismatch_v1", "shared_sensor_signature_v1",
              "emulated_phone_v1", "audio_novel_v1", "inert_cohort_v2", "mobile_held_device_v2",
              "sensorless_phone_v1"],
    "human_cases": 18, "suspect_cases": 39, "bot_cases": 10, "passed": 67,
    "fixture_fingerprint": "540b5a72bb0a80b23259c670469d5fd7288db49ee0f9e1452de6b4f7b763814e",
}

# Frozen gate of policy 46.
MOBILE_RULE_GATE_V46 = {
    "rules": ["mobile_clean_environment_v1", "mobile_light_touch_v1", "mobile_risk_v1", "autoclick_taps_v1",
              "mobile_emulation_v1", "synthetic_motion_v2", "model_memory_mismatch_v1", "shared_sensor_signature_v1",
              "emulated_phone_v1", "audio_novel_v1", "inert_cohort_v2", "mobile_held_device_v3",
              "sensorless_phone_v1"],
    "human_cases": 19, "suspect_cases": 41, "bot_cases": 10, "passed": 70,
    "fixture_fingerprint": "1bd630f697865c51bead06194bdbe58978ce831733ca7bc0950a88fc09e1f63c",
}

# Frozen gate of policies 47-48.
MOBILE_RULE_GATE_V48 = {
    "rules": ["mobile_clean_environment_v1", "mobile_light_touch_v1", "mobile_risk_v1", "autoclick_taps_v1",
              "mobile_emulation_v1", "synthetic_motion_v2", "model_memory_mismatch_v1", "shared_sensor_signature_v1",
              "emulated_phone_v1", "audio_novel_v1", "inert_cohort_v2", "mobile_held_device_v3",
              "sensorless_phone_v1", "android_desktop_site_v1"],
    "human_cases": 21, "suspect_cases": 44, "bot_cases": 10, "passed": 75,
    "fixture_fingerprint": "6dec96375cc873d2f992bcff8bb5417aa5b6ee504845a112c8c6dc11444a1db9",
}

# Frozen gate of policy 49.
MOBILE_RULE_GATE_V49 = {
    "rules": ["mobile_clean_environment_v1", "mobile_light_touch_v1", "mobile_risk_v1", "autoclick_taps_v2",
              "mobile_emulation_v1", "synthetic_motion_v2", "model_memory_mismatch_v1", "shared_sensor_signature_v1",
              "emulated_phone_v1", "audio_novel_v1", "inert_cohort_v2", "mobile_held_device_v3",
              "sensorless_phone_v1", "android_desktop_site_v1"],
    "human_cases": 23, "suspect_cases": 44, "bot_cases": 11, "passed": 78,
    "fixture_fingerprint": "515cefc045d50c31787d620619d84e0301b3b72c066260eb0fbc659c1a69a0c1",
}

# Frozen gate of policy 50.
MOBILE_RULE_GATE_V50 = {
    "rules": ["mobile_clean_environment_v1", "mobile_light_touch_v1", "mobile_risk_v1", "autoclick_taps_v2",
              "mobile_emulation_v1", "synthetic_motion_v2", "model_memory_mismatch_v1", "shared_sensor_signature_v1",
              "emulated_phone_v1", "audio_novel_v1", "inert_cohort_v2", "mobile_held_device_v3",
              "sensorless_phone_v1", "android_desktop_site_v1", "zero_time_taps_among_presses_v1"],
    "human_cases": 24, "suspect_cases": 45, "bot_cases": 11, "passed": 80,
    "fixture_fingerprint": "8f609948e473ed9cffe2de8b22e1aff07ab238f9be0e6bb24853c12d666a3da8",
}

MOBILE_RULE_GATE = {
    "rules": ["mobile_clean_environment_v1", "mobile_light_touch_v1", "mobile_risk_v1", "autoclick_taps_v2",
              "mobile_emulation_v1", "synthetic_motion_v2", "model_memory_mismatch_v1", "shared_sensor_signature_v1",
              "emulated_phone_v1", "audio_novel_v1", "inert_cohort_v2", "mobile_held_device_v3",
              "sensorless_phone_v1", "android_desktop_site_v1", "zero_time_taps_among_presses_v1",
              "sensors_unavailable_touch_v1"],
    "human_cases": sum(verdict == "HUMAN" for verdict, _, _, _ in MOBILE_RULE_CASES),
    "suspect_cases": sum(verdict == "SUSPECT" for verdict, _, _, _ in MOBILE_RULE_CASES),
    "bot_cases": sum(verdict == "BOT" for verdict, _, _, _ in MOBILE_RULE_CASES),
    "passed": len(MOBILE_RULE_CASES),
    "fixture_fingerprint": hashlib.sha256(
        json.dumps(MOBILE_RULE_CASES, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest(),
}


# Policy 21 fixtures: (verdict, risk codes, payload). One human path throughout, so the
# mouse models call every case human and only the input or environment differs.
# Measured 2026-10-27: Windows people on the live site 1.88-2.29 coalesced samples per
# move; a Linux person 1.02; patchright/Puppeteer CDP moves 1.000-1.002; CDP moves fired
# without waiting 4 ms apart (1.07); fired in parallel, 0.3 ms apart.
DESKTOP_RISK_CASES = (
    ("HUMAN", [], _desktop()),
    ("HUMAN", [], _desktop(coalesced=1.02, multi=0.007, ua=_LINUX_CHROME, renderer=_MESA)),
    ("HUMAN", [], _desktop(coalesced=1.0, multi=0.0, ua=_MAC_CHROME, renderer=_APPLE_M2)),
    ("HUMAN", [], _desktop(coalesced=1.0, multi=0.0, frame_ms=6.9)),
    ("HUMAN", [], _desktop(coalesced=0.0, multi=0.0, secure=False)),
    ("HUMAN", [], _desktop(coalesced=1.0, multi=0.0, ua=_WINDOWS_FIREFOX)),
    ("HUMAN", [], _desktop(datacenter="aws")),
    ("HUMAN", [], _desktop(signals={"uaHintsMismatch": True})),
    ("SUSPECT", ["FRAME_LOCKED_POINTER"], _desktop(coalesced=1.0, multi=0.002)),
    ("SUSPECT", ["FRAME_LOCKED_POINTER"], _desktop(coalesced=1.0, multi=0.0, ua=_MAC_CHROME)),
    # Policy 27: moves 4 ms apart with one sample each no longer withhold HUMAN. A person's
    # laptop (AMD Radeon 780M, Chrome on Windows) delivered them so, 1.33 samples per move.
    ("HUMAN", [], _desktop(coalesced=1.07, multi=0.07, path=_path(scale=0.24))),
    ("SUSPECT", ["SUBFRAME_POINTER_BURST"], _desktop(coalesced=3.4, multi=0.8, path=_path(burst=3))),
    ("SUSPECT", ["CLOUD_SOFTWARE_GPU"], _desktop(renderer=_SWIFTSHADER, datacenter="gcp")),
    ("SUSPECT", ["ENVIRONMENT_EVIDENCE"], _desktop(signals={"headlessScreen": True})),
    # Policy 23 (2026-10-28): a MacBook M4 on the live site (3.56 samples, Chrome energy
    # saver at 30 frames per second), Cốc Cốc moved by OS input (2.52); a script that
    # made getCoalescedEvents return the event itself, one that deleted it, a page that
    # reports a rewritten timing API, and a script stepping every 130 ms.
    ("HUMAN", [], _desktop(coalesced=3.56, multi=0.91, frame_ms=33.3, ua=_MAC_CHROME, renderer=_APPLE_M4)),
    ("HUMAN", [], _desktop(coalesced=2.52, multi=0.75, ua=_COCCOC)),
    ("SUSPECT", ["POINTER_API_TAMPERED"], _desktop(coalesced=0.002, multi=0.0, stats={"coalescedSelf": 968})),
    ("SUSPECT", ["POINTER_API_TAMPERED"], _desktop(coalesced=0.0, multi=0.0)),
    ("SUSPECT", ["POINTER_API_TAMPERED"], _desktop(signals={"inputApiPatched": True})),
    ("SUSPECT", ["FRAME_LOCKED_POINTER"], _desktop(coalesced=1.004, multi=0.004, path=_path(scale=7.8))),
    # A human-looking payload posted by a script (no Accept-Language), and one posted
    # over HTTPS without the Sec-Fetch headers every Chromium request carries.
    ("SUSPECT", ["NON_BROWSER_REQUEST"], _desktop(accept_language=False)),
    ("SUSPECT", ["NON_BROWSER_REQUEST"], _desktop(headers={"forwarded_proto": "https"})),
    ("HUMAN", [], _desktop(headers={"forwarded_proto": "https", "sec_fetch_site": "same-origin"})),
    # Policy 24: telemetry from the shop host without the cookie of a page the gateway served,
    # or with one cookie presented by many sessions; one device starting 45 sessions an hour
    # on one address. A served page and a person's few tabs stay human.
    ("SUSPECT", ["UNVERIFIED_PAGE_LOAD"], _desktop(headers={"page_view": "missing"})),
    ("SUSPECT", ["UNVERIFIED_PAGE_LOAD"], _desktop(headers={"page_view": "reused"})),
    ("SUSPECT", ["DEVICE_VELOCITY"], _desktop(headers={"page_view": "verified", "device_sessions": 45})),
    ("HUMAN", [], _desktop(headers={"page_view": "verified", "device_sessions": 4})),
    ("HUMAN", [], _desktop(headers={"page_view": "untracked"})),
    # A page with the CDP Runtime enabled and nothing else: a CDP client, or DevTools open.
    ("SUSPECT", ["CDP_ATTACHED"], _desktop(signals={"cdpRuntime": True})),
    # Policy 25 (2026-10-29, genuine Chrome moved by OS input): Sentry on the page patches
    # Function.prototype.toString and wraps requestAnimationFrame; Chrome with hardware
    # acceleration off renders WebGL through WARP. People, both. WARP under a Mac user agent
    # or from a cloud address still counts.
    ("HUMAN", [], _desktop(signals={"toStringPatched": True, "rafWrapped": True})),
    ("HUMAN", [], _desktop(renderer=_WARP)),
    ("SUSPECT", ["ENVIRONMENT_EVIDENCE"], _desktop(coalesced=3.5, multi=0.9, ua=_MAC_CHROME, renderer=_WARP)),
    ("SUSPECT", ["CLOUD_SOFTWARE_GPU"], _desktop(renderer=_WARP, datacenter="aws")),
    ("HUMAN", [], _desktop(coalesced=1.33, multi=0.13, path=_path(scale=0.24))),
    # Policy 26 (the ad lander, 2026-11-10): random jumps, a Safari 9 user agent sending
    # Pointer Events, navigator.webdriver redefined or deleted, a 640-core desktop. Each
    # alone withholds HUMAN. People: a fast hand recorded at ~10 Hz (long steps, one
    # direction per stroke, as in Balabit), Safari 17, a 64-thread workstation.
    ("SUSPECT", ["RANDOM_POINTER_JUMPS"], _desktop(path=_jumps())),
    ("SUSPECT", ["RANDOM_POINTER_JUMPS"], _desktop(path=_jumps(), datacenter="aws")),
    ("HUMAN", [], _desktop(path=_sparse_hand())),
    ("SUSPECT", ["UA_POINTER_MISMATCH"], _desktop(coalesced=0.0, multi=0.0, ua=_SAFARI9, renderer=_APPLE_M2)),
    ("HUMAN", [], _desktop(coalesced=0.0, multi=0.0, ua=_SAFARI17, renderer=_APPLE_M2)),
    ("SUSPECT", ["WEBDRIVER_TAMPERED"], _desktop(signals={"webdriverPatched": True})),
    ("SUSPECT", ["WEBDRIVER_TAMPERED"], _desktop(signals={"webdriverDeleted": True})),
    ("SUSPECT", ["SERVER_CPU"], _desktop(coalesced=1.02, multi=0.007, ua=_LINUX_CHROME, renderer=_MESA,
                                         fingerprint={"hardwareConcurrency": 640})),
    ("HUMAN", [], _desktop(fingerprint={"hardwareConcurrency": 64})),
)

# Frozen gate of policy 26.
DESKTOP_RISK_RULE_GATE_V26 = {
    "rules": ["desktop_risk_v1"], "human_cases": 18, "suspect_cases": 24, "passed": 42,
    "fixture_fingerprint": "07e45e92be1a6e95b00983c03e9891a7198bbdf68d591e29ef4a15ab42432333",
}

# Frozen gate of policy 25.
DESKTOP_RISK_RULE_GATE_V25 = {
    "rules": ["desktop_risk_v1"], "human_cases": 15, "suspect_cases": 18, "passed": 33,
    "fixture_fingerprint": "464c7d46390ebc61195164930dc39b0669327f545f148dea53188af4eb4186fc",
}

# Frozen gate of policy 24.
DESKTOP_RISK_RULE_GATE_V24 = {
    "rules": ["desktop_risk_v1"], "human_cases": 13, "suspect_cases": 16, "passed": 29,
    "fixture_fingerprint": "b5e1fb254d9e15acc1586a9fcf7525d33f7aab9ed54d3e7f5c42b638cf533dbd",
}

# Frozen gate of policy 23.
DESKTOP_RISK_RULE_GATE_V23 = {
    "rules": ["desktop_risk_v1"], "human_cases": 11, "suspect_cases": 12, "passed": 23,
    "fixture_fingerprint": "3c825a230812817f4db3557f5f35b04058f3ebc7529589b4ae516594436ede6c",
}

# Frozen gate of policies 21-22.
DESKTOP_RISK_RULE_GATE_V21 = {
    "rules": ["desktop_risk_v1"], "human_cases": 8, "suspect_cases": 6, "passed": 14,
    "fixture_fingerprint": "b58fc60f607a53115701225fd70f8b607b11e5722d69081d7f72bef530782a9a",
}

DESKTOP_RISK_RULE_GATE = {
    "rules": ["desktop_risk_v1"],
    "human_cases": sum(verdict == "HUMAN" for verdict, _, _ in DESKTOP_RISK_CASES),
    "suspect_cases": sum(verdict == "SUSPECT" for verdict, _, _ in DESKTOP_RISK_CASES),
    "passed": len(DESKTOP_RISK_CASES),
    "fixture_fingerprint": hashlib.sha256(
        json.dumps(DESKTOP_RISK_CASES, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest(),
}


_ZERO_TIME_TAPS = [_tap(150 + 20 * i, 324 + 10 * i, 0.0) for i in range(6)]
_WEBVIEW_TV = ("Mozilla/5.0 (Linux; Android 11; MiTV-MOOQ3 Build/RTM4.220307.164; wv) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Version/4.0 Chrome/156.0.8078.47 Mobile Safari/537.36")
_MALI = "Mali-G52"
# A 60 ms tap with CDP's Input.dispatchTouchEvent defaults: radius 1, force 1, release included.
_CDP_TAP = [[0.0, 412.0, 300.0, 1, 1, 1], [60.0, 412.5, 300.0, 1, 1, 1]]
_FIREFOX129 = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:129.0) Gecko/20100101 Firefox/129.0"
_ANGLE_MALI = "ANGLE (ARM, Mali-G68, OpenGL ES 3.2)"


def _deferred(**kwargs):
    """A desktop collector payload with no mouse move: too little input for the mouse models."""
    payload = _desktop(**kwargs)
    payload["mouse"]["records"] = []
    return payload


# Policy 45: what Downloader's US fleet reports (2026-11-18): Chrome 58-70 user agents over Windows 10,
# navigator.userAgentData present with empty brands and platform (a user agent overridden without
# client-hint metadata), no plugins, the legacy ANGLE renderer string, a worker disagreeing on GPU and cores.
_CHROME70_WIN = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                 "Chrome/70.0.3538.102 Safari/537.36")
_CHROME109_WIN7 = ("Mozilla/5.0 (Windows NT 6.1; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/109.0.0.0 Safari/537.36")
_LEGACY_ANGLE = "ANGLE (Intel(R) UHD Graphics 630 Direct3D11 vs_5_0 ps_5_0)"
_OVERRIDDEN_HINTS = {"brands": [], "platform": "", "mobile": False, "fullVersionList": [], "model": "",
                     "platformVersion": "", "architecture": "", "bitness": ""}


def _with_ua_hints(payload, hints=None):
    """The page exposed navigator.userAgentData (collector profile)."""
    payload["botd"]["profile"] = {"schema": "browser-profile-v1",
                                  "main": {"clientHints": dict(hints or _OVERRIDDEN_HINTS), "clientHintsStatus": "ok"}}
    return payload


# Policy 26 fixtures: (verdict, decision state, decision basis, payload). A session with
# too little input stays insufficient, unless the browser contradicts itself: then it is
# a final SUSPECT. A cloud address alone is not a contradiction.
# Policy 53: TLS ClientHello summaries as the gateway reports them (GREASE removed). Apple's stack offers AES-256 first
# among the TLS 1.2 suites (the author's iPhone, Safari and Chrome on iOS 18); BoringSSL offers AES-128 first.
_APPLE_TLS = {"ciphers": "TLS_AES_128_GCM_SHA256:TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256:"
                         "ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-ECDSA-CHACHA20-POLY1305",
              "curves": "X25519:prime256v1:secp384r1:secp521r1", "protocol": "TLSv1.3", "signature": "d92c647f6b066d26"}
_BORINGSSL_TLS = {"ciphers": "TLS_AES_128_GCM_SHA256:TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256:"
                             "ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384",
                  "curves": "X25519MLKEM768:X25519:prime256v1:secp384r1", "protocol": "TLSv1.3",
                  "signature": "0e964398d727fee7"}
_UNSEEN_TLS = {"ciphers": "TLS_AES_256_GCM_SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-AES256-GCM-SHA384",
               "curves": "X25519", "protocol": "TLSv1.3", "signature": "0000000000000000"}

CLIENT_FORGERY_CASES = (
    ("SUSPECT", "FINAL", "client_forgery", _deferred(signals={"webdriverPatched": True})),
    ("SUSPECT", "FINAL", "client_forgery", _deferred(signals={"webdriverDeleted": True})),
    ("SUSPECT", "FINAL", "client_forgery", _deferred(coalesced=0.0, multi=0.0, ua=_SAFARI9, renderer=_APPLE_M2)),
    ("SUSPECT", "FINAL", "client_forgery", _deferred(ua=_LINUX_CHROME, renderer=_MESA,
                                                     fingerprint={"hardwareConcurrency": 640})),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _deferred()),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _deferred(datacenter="aws")),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _deferred(coalesced=0.0, multi=0.0, ua=_SAFARI17, renderer=_APPLE_M2)),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _deferred(fingerprint={"hardwareConcurrency": 64})),
    ("BOT", "FINAL", "automation_marker", _deferred(signals={"webdriverPatched": True},
                                                    detectors={"webdriver": True})),
    # Policy 27: random jumps over 10-24 moves are evidence on a session too short for the
    # mouse models; a fast hand recorded sparsely is not. Two contradictions convict.
    ("SUSPECT", "FINAL", "client_forgery", _desktop(path=_jumps(n=15))),
    ("SUSPECT", "FINAL", "client_forgery", _desktop(path=_jumps(n=15), datacenter="aws")),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _desktop(path=_sparse_hand()[:15])),
    ("BOT", "FINAL", "forged_browser", _deferred(coalesced=0.0, multi=0.0, ua=_SAFARI9, renderer=_APPLE_M2,
                                                 signals={"webdriverPatched": True})),
    ("BOT", "FINAL", "forged_browser", _desktop(coalesced=0.0, multi=0.0, ua=_SAFARI9, renderer=_APPLE_M2,
                                                signals={"webdriverPatched": True})),
    ("BOT", "FINAL", "forged_browser", _deferred(signals={"webdriverDeleted": True},
                                                 fingerprint={"hardwareConcurrency": 640})),
    # Policy 28: a headless, GPU or permission contradiction is one more. The lander's server
    # farm: 640 cores rendering with SwiftShader behind home addresses. A Linux desktop without
    # GPU drivers (SwiftShader, 8 cores) and no input stays insufficient, as since policy 12.
    ("BOT", "FINAL", "forged_browser", _deferred(ua=_LINUX_CHROME, renderer=_SWIFTSHADER,
                                                 fingerprint={"hardwareConcurrency": 640})),
    ("BOT", "FINAL", "forged_browser", _deferred(signals={"webdriverPatched": True, "headlessScreen": True})),
    # Policy 34: SwiftShader alone on a desktop without input is a final SUSPECT (190 such
    # sessions on production, 99.5% flagged by the reference).
    ("SUSPECT", "FINAL", "client_forgery", _deferred(ua=_LINUX_CHROME, renderer=_SWIFTSHADER,
                                                     fingerprint={"hardwareConcurrency": 8})),
    # Policy 29: taps released the moment they landed are one more (the lander's WebView bots,
    # median 0 ms; the user's iPhone tapping as fast as it could, 47-80 ms). Alone, as a screen
    # reader might make them, or with a single such tap, they only withhold HUMAN.
    ("BOT", "FINAL", "forged_browser", _phone(_ANDROID10, "Linux armv81", _ADRENO, _ZERO_TIME_TAPS, memory=4,
                                              signals={"webdriverPatched": True})),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_ANDROID10, "Linux armv81", _ADRENO, _ZERO_TIME_TAPS + _ANDROID_HAND,
                                               memory=4)),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_ANDROID10, "Linux armv81", _ADRENO, _ZERO_TIME_TAPS[:1] + _ANDROID_HAND,
                                               memory=4, signals={"webdriverPatched": True})),
    # Policy 30: an Android WebView that hid navigator.webdriver (the lander's TV-box WebViews; no
    # extension runs in a WebView), with or without input. Chrome itself, where an extension may
    # run, a WebView without the flag hidden, and a desktop GPU behind a WebView UA are not judged.
    ("BOT", "FINAL", "webview_automation", _phone(_WEBVIEW_TV, "Linux armv8l", _MALI, [], memory=2,
                                                  signals={"webdriverDeleted": True, "webdriverPatched": True})),
    ("BOT", "FINAL", "webview_automation", _phone(_WEBVIEW_TV, "Linux armv8l", _MALI, _ANDROID_HAND, memory=2,
                                                  signals={"webdriverPatched": True})),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _phone(_WEBVIEW_TV, "Linux armv8l", _MALI, [], memory=2)),
    ("SUSPECT", "FINAL", "client_forgery", _phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                  signals={"webdriverPatched": True})),
    ("SUSPECT", "FINAL", "client_forgery", _phone(_WEBVIEW_TV, "Linux armv8l", _HOST_GPU, [],
                                                  signals={"webdriverPatched": True})),
    # Policy 30: CDP's contact defaults (radius 1, force 1, release included) from an iPhone or an
    # iPad in desktop mode on current WebKit, which reports the finger's contact area; also with
    # WebGL unavailable. iOS 16 is not judged; one gesture is not enough to convict (policy 33:
    # it is evidence against the phone, a final SUSPECT).
    ("BOT", "FINAL", "synthetic_touch", _phone(_IPAD_DESKTOP, "MacIntel", "Apple GPU", [_CDP_TAP] * 7)),
    ("BOT", "FINAL", "synthetic_touch", _phone(_IPAD_DESKTOP, "MacIntel", "unsupported", [_CDP_TAP] * 3)),
    ("BOT", "FINAL", "synthetic_touch", _phone(_IOS18, "iPhone", "Apple GPU", [_CDP_TAP] * 2)),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_IOS16, "iPhone", "Apple GPU", [_CDP_TAP] * 4)),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_IPAD_DESKTOP, "MacIntel", "Apple GPU", [_CDP_TAP])),
    # Policy 34: a phone with a desktop font set (more than 8 probe fonts; real Android 5-6,
    # iPhone 7-8) contradicts its user agent; with a tampered webdriver it convicts. A desktop
    # browser without plugins, and without mouse input, is a final SUSPECT; with plugins it waits.
    ("SUSPECT", "FINAL", "client_forgery", _phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                  fingerprint_extra={"fontsCount": 11})),
    ("BOT", "FINAL", "forged_browser", _phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                              fingerprint_extra={"fontsCount": 11},
                                              signals={"webdriverPatched": True})),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4,
                                                      fingerprint_extra={"fontsCount": 6})),
    ("SUSPECT", "FINAL", "client_forgery", _deferred(ua=_WINDOWS_CHROME_34, renderer=_D3D,
                                                     fingerprint={"pluginsLength": 0})),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _deferred(ua=_WINDOWS_CHROME_34, renderer=_D3D,
                                                         fingerprint={"pluginsLength": 5})),
    # Policy 31: navigator.deviceMemory (Chromium only) under a Safari or Firefox user agent; the
    # lander's Mac farm (Safari 9.1.2 on macOS 10.15, no input). With a hidden webdriver it
    # convicts; alone it withholds HUMAN. Genuine Safari and Firefox report none; Chrome may.
    # Safari 17 here, so the Pointer Events contradiction of Safari 9 does not add to it.
    ("BOT", "FINAL", "forged_browser", _deferred(ua=_SAFARI17, renderer="Apple Software Renderer",
                                                 fingerprint={"deviceMemory": 8, "platform": "MacIntel"},
                                                 signals={"webdriverPatched": True})),
    ("BOT", "FINAL", "forged_browser", _deferred(ua=_FIREFOX129, fingerprint={"deviceMemory": 16},
                                                 signals={"webdriverDeleted": True})),
    ("SUSPECT", "FINAL", "client_forgery", _deferred(ua=_SAFARI17, renderer="Apple Software Renderer",
                                                     fingerprint={"deviceMemory": 8, "platform": "MacIntel"})),
    ("SUSPECT", "FINAL", None, _desktop(ua=_FIREFOX129, fingerprint={"deviceMemory": 16})),
    ("HUMAN", "FINAL", None, _desktop(ua=_FIREFOX129, fingerprint={"deviceMemory": 0})),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _deferred(coalesced=0.0, multi=0.0, ua=_SAFARI17, renderer=_APPLE_M2,
                                                         fingerprint={"deviceMemory": 0, "platform": "MacIntel"})),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _deferred(ua=_MAC_CHROME, fingerprint={"deviceMemory": 8})),
    # Policy 32: the page's navigator.platform differs from a worker's (device spoofers patch the
    # page only). With the worker's WebGL renderer differing too, it convicts, with or without
    # touches: Spin's spoofed Android Chrome ("Linux armv8l") and fake iPhones (6 cores). Alone it
    # withholds HUMAN.
    # Policy 42: on Android the worker's platform and renderer are one observation: SUSPECT, not BOT
    # (Samsung Internet on Snapdragon reports exactly this, and Fingerprint flagged none of it).
    ("SUSPECT", "FINAL", "client_forgery", _phone(_ANDROID10, "Linux armv8l", _ANGLE_MALI, [], memory=8,
                                                  worker={"platformMismatch": True, "rendererMismatch": True})),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_ANDROID_SAMSUNG, "Linux armv8l", _ADRENO, _ANDROID_HAND, memory=8,
                                               worker={"platformMismatch": True, "rendererMismatch": True})),
    # A third, independent family still convicts (navigator.webdriver patched: environment tampering).
    ("BOT", "FINAL", "environment_tampering", _phone(_ANDROID10, "Linux armv8l", _ANGLE_MALI, [], memory=8,
                                              signals={"webdriverPatched": True},
                                              worker={"platformMismatch": True, "rendererMismatch": True})),
    ("BOT", "FINAL", "forged_browser", _phone(_IOS18, "iPhone", "Apple GPU", _IOS_HAND, cores=6,
                                              worker={"platformMismatch": True, "rendererMismatch": True,
                                                      "cpuMismatch": True})),
    ("SUSPECT", "FINAL", "client_forgery", _phone(_ANDROID10, "Linux armv8l", _ANGLE_MALI, [], memory=8,
                                                  worker={"platformMismatch": True})),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_ANDROID10, "Linux armv8l", _ANGLE_MALI, _ANDROID_HAND, memory=8,
                                               worker={"platformMismatch": True})),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _phone(_ANDROID10, "Linux armv81", _ANGLE_MALI, [], memory=8,
                                                      worker={"platformMismatch": False, "rendererMismatch": False})),
    # Policy 45: Chrome 70 with navigator.userAgentData (Chrome 84+) and a worker on another GPU convicts;
    # the API alone withholds HUMAN; Chrome 70 without the API, or Windows 7's Chrome 109 with it, is not
    # anachronistic and stays as before.
    ("BOT", "FINAL", "forged_browser", _with_ua_hints(_deferred(
        ua=_CHROME70_WIN, renderer=_LEGACY_ANGLE, fingerprint={"pluginsLength": 0},
        worker={"rendererMismatch": True, "cpuMismatch": True}))),
    ("SUSPECT", "FINAL", "client_forgery", _with_ua_hints(_deferred(ua=_CHROME70_WIN, renderer=_LEGACY_ANGLE))),
    ("SUSPECT", "FINAL", "client_forgery", _deferred(ua=_CHROME70_WIN, renderer=_LEGACY_ANGLE,
                                                     fingerprint={"pluginsLength": 0},
                                                     worker={"rendererMismatch": True, "cpuMismatch": True})),
    ("SUSPECT", "FINAL", "client_forgery", _with_ua_hints(_deferred(
        ua=_CHROME109_WIN7, fingerprint={"pluginsLength": 0}, worker={"rendererMismatch": True}))),
    # Policy 52: a user agent its own Client Hints contradict and a GPU or permission anchor convict a desktop;
    # a user-agent switcher (hints, patched getter, worker), the mismatch with a person's mouse, and the same pair
    # on a phone do not.
    ("BOT", "FINAL", "forged_browser", _automation(signals={"uaHintsMismatch": True}, worker={"rendererMismatch": True},
                                                   fingerprint={"pluginsLength": 5, "platform": "Win32"})),
    ("BOT", "FINAL", "forged_browser", _automation(signals={"uaHintsMismatch": True}, permission=True,
                                                   fingerprint={"pluginsLength": 5, "platform": "Win32"})),
    ("SUSPECT", "INSUFFICIENT_EVIDENCE", None, _automation(
        signals={"uaHintsMismatch": True, "navigatorGetterPatched": True}, worker={"uaMismatch": True},
        fingerprint={"pluginsLength": 5, "platform": "Win32"})),
    ("HUMAN", "FINAL", None, _desktop(signals={"uaHintsMismatch": True})),
    ("SUSPECT", "FINAL", None, _phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8,
                                      signals={"uaHintsMismatch": True}, worker={"rendererMismatch": True})),
    # Policy 53: an "iPhone" whose telemetry arrived over a TLS stack that is not Apple's withholds HUMAN, and convicts
    # with another contradiction. Apple's own stack, an order never seen, Android over BoringSSL and an iPad asking for
    # the desktop site (a Mac user agent) are not judged.
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_IOS18, "iPhone", "Apple GPU", _IOS_HAND,
                                                          headers={"tls_client": _APPLE_TLS})),
    ("SUSPECT", "FINAL", "mobile_risk", _phone(_IOS18, "iPhone", "Apple GPU", _IOS_HAND,
                                               headers={"tls_client": _BORINGSSL_TLS})),
    ("BOT", "FINAL", "forged_browser", _phone(_IOS18, "iPhone", "Apple GPU", _IOS_HAND, fingerprint_extra={"fontsCount": 40},
                                              headers={"tls_client": _BORINGSSL_TLS})),
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_IOS18, "iPhone", "Apple GPU", _IOS_HAND,
                                                          headers={"tls_client": _UNSEEN_TLS})),
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND, memory=4,
                                                          cores=8, headers={"tls_client": _BORINGSSL_TLS})),
    ("HUMAN", "FINAL", "mobile_clean_environment", _phone(_IPAD_DESKTOP, "MacIntel", "Apple GPU", _IOS_HAND,
                                                          headers={"tls_client": _BORINGSSL_TLS})),
)

# Frozen gate of policy 33 (an environment family alone left a desktop without input insufficient).
CLIENT_FORGERY_RULE_GATE_V33 = {
    "rules": ['client_forgery_v1', 'forged_browser_v1', 'webview_webdriver_v1', 'apple_synthetic_touch_v1',
              'ua_api_mismatch_v1', 'platform_spoofed_v1'], "final_cases": 33, "insufficient_cases": 10, "passed": 43,
    "fixture_fingerprint": "038974221de07dd095cb515eb4dd2157976e727e6b8ef5c304982f9734701592",
}

# Frozen gate of policy 32 (one CDP tap left a phone insufficient).
CLIENT_FORGERY_RULE_GATE_V32 = {
    "rules": ['client_forgery_v1', 'forged_browser_v1', 'webview_webdriver_v1', 'apple_synthetic_touch_v1',
              'ua_api_mismatch_v1', 'platform_spoofed_v1'], "final_cases": 32, "insufficient_cases": 11, "passed": 43,
    "fixture_fingerprint": "b02dacc629777eded363588ef83bb82d7d3d33817acfa82d65aff1e6a57ef58b",
}

# Frozen gate of policy 31.
CLIENT_FORGERY_RULE_GATE_V31 = {
    "rules": ['client_forgery_v1', 'forged_browser_v1', 'webview_webdriver_v1', 'apple_synthetic_touch_v1', 'ua_api_mismatch_v1'], "final_cases": 28, "insufficient_cases": 10, "passed": 38,
    "fixture_fingerprint": "e0e9706cdd4cb640d888b6454a7d9120080b93d674e20bad27217d2403094f69",
}

# Frozen gate of policy 30.
CLIENT_FORGERY_RULE_GATE_V30 = {
    "rules": ['client_forgery_v1', 'forged_browser_v1', 'webview_webdriver_v1', 'apple_synthetic_touch_v1'], "final_cases": 23, "insufficient_cases": 8, "passed": 31,
    "fixture_fingerprint": "3f8dee2769434b3e19169ff79d444254766f336e39e3a5471b28c47d83a28be2",
}

# Frozen gate of policy 29.
CLIENT_FORGERY_RULE_GATE_V29 = {
    "rules": ["client_forgery_v1", "forged_browser_v1"], "final_cases": 15, "insufficient_cases": 6, "passed": 21,
    "fixture_fingerprint": "948d7d6c05cc63992c6685dbd0e8f6bd925c981fd880d6d23c65973e037c3359",
}

# Frozen gate of policy 28.
CLIENT_FORGERY_RULE_GATE_V28 = {
    "rules": ["client_forgery_v1", "forged_browser_v1"], "final_cases": 12, "insufficient_cases": 6, "passed": 18,
    "fixture_fingerprint": "efb802da11a90ec83aa2da7b41ed7a1c1948d0ffba0d67921d814f5cab0e6b2e",
}

# Frozen gate of policy 27.
CLIENT_FORGERY_RULE_GATE_V27 = {
    "rules": ["client_forgery_v1", "forged_browser_v1"], "final_cases": 10, "insufficient_cases": 5, "passed": 15,
    "fixture_fingerprint": "5855f200440f3f43634a7a418b8723f9583158c93a936040440ac8cae9a7a88d",
}

# Frozen gate of policy 26.
CLIENT_FORGERY_RULE_GATE_V26 = {
    "rules": ["client_forgery_v1"], "final_cases": 5, "insufficient_cases": 4, "passed": 9,
    "fixture_fingerprint": "4674d61153c5788caf80980fa5c3196e3c91b20498a5e122672d5e52f74c48be",
}

# Frozen gate of policies 34-41.
CLIENT_FORGERY_RULE_GATE_V41 = {
    "rules": ["client_forgery_v1", "forged_browser_v1", "webview_webdriver_v1", "apple_synthetic_touch_v1",
              "ua_api_mismatch_v1", "platform_spoofed_v1", "desktop_fonts_v1", "desktop_evidence_v1"],
    "final_cases": 37, "insufficient_cases": 11, "passed": 48,
    "fixture_fingerprint": "e9475e17ae30a9b13eca8394c48bab4e35cc84efc1edb24e347a9efd1fb33233",
}

# Frozen gate of policies 42-44.
CLIENT_FORGERY_RULE_GATE_V44 = {
    "rules": ["client_forgery_v1", "forged_browser_v1", "webview_webdriver_v1", "apple_synthetic_touch_v1",
              "ua_api_mismatch_v1", "platform_spoofed_v1", "desktop_fonts_v1", "desktop_evidence_v1",
              "worker_one_channel_v1"],
    "final_cases": 39, "insufficient_cases": 11, "passed": 50,
    "fixture_fingerprint": "d2f8d5ee45098302c883c7514e486281462fece3738f2f727404ea53dfe6bf42",
}

# Frozen gate of policies 45-51.
CLIENT_FORGERY_RULE_GATE_V51 = {
    "rules": ["client_forgery_v1", "forged_browser_v1", "webview_webdriver_v1", "apple_synthetic_touch_v1",
              "ua_api_mismatch_v1", "platform_spoofed_v1", "desktop_fonts_v1", "desktop_evidence_v1",
              "worker_one_channel_v1", "anachronistic_ua_v1"],
    "final_cases": 43, "insufficient_cases": 11, "passed": 54,
    "fixture_fingerprint": "e4641fe12e4294ce93cf3510cc50898dbc78666f640f4606f1aca90983ef3f35",
}

# Frozen gate of policy 52.
CLIENT_FORGERY_RULE_GATE_V52 = {
    "rules": ["client_forgery_v1", "forged_browser_v1", "webview_webdriver_v1", "apple_synthetic_touch_v1",
              "ua_api_mismatch_v1", "platform_spoofed_v1", "desktop_fonts_v1", "desktop_evidence_v1",
              "worker_one_channel_v1", "anachronistic_ua_v1", "ua_hints_anchor_v1"],
    "final_cases": 47, "insufficient_cases": 12, "passed": 59,
    "fixture_fingerprint": "4543b6ae74d2633d5dc8f93c9c30479c3f0ed5bdc1e5828afe3f9b0cdb3fc707",
}

CLIENT_FORGERY_RULE_GATE = {
    "rules": ["client_forgery_v1", "forged_browser_v1", "webview_webdriver_v1", "apple_synthetic_touch_v1",
              "ua_api_mismatch_v1", "platform_spoofed_v1", "desktop_fonts_v1", "desktop_evidence_v1",
              "worker_one_channel_v1", "anachronistic_ua_v1", "ua_hints_anchor_v1", "tls_stack_v1"],
    "final_cases": sum(state == "FINAL" for _, state, _, _ in CLIENT_FORGERY_CASES),
    "insufficient_cases": sum(state != "FINAL" for _, state, _, _ in CLIENT_FORGERY_CASES),
    "passed": len(CLIENT_FORGERY_CASES),
    "fixture_fingerprint": hashlib.sha256(
        json.dumps(CLIENT_FORGERY_CASES, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest(),
}


# Policy 48: three verdicts. The detector's insufficient result becomes HUMAN without an anomaly (an untouched
# iPhone, a phone page an in-app browser preloaded, a short desktop visit) and SUSPECT with one (no page token,
# a sensor that reports nothing, a desktop page shown 10 s without the mouse moving, an automation family, a
# desktop page never shown). Results the evidence decided stay as they are.
_WINDOWS_DESKTOP = {"pluginsLength": 5, "platform": "Win32", "hardwareConcurrency": 8, "deviceMemory": 8}


def _moves(n, dt, step=14.0):
    """``n`` mouse moves ``dt`` ms apart, travelling ``step`` px each along a gently curving path."""
    return [{"time": 1000 + i * dt, "x": round(300 + step * i, 1), "y": round(400 + 0.02 * step * i * i, 1),
             "type": "move", "source": "mouse"} for i in range(n)]


def _with_moves(payload, records):
    payload["mouse"]["records"] = records
    payload["mouse"]["counters"] = {"mousemove": len(records), "mousedown": 0, "click": 0, "wheel": 0}
    return payload
THREE_VERDICT_CASES = (
    ("HUMAN", "FINAL", "no_bot_evidence", [],
     _seen(_phone(_IOS18, "iPhone", "Apple GPU", []), first_touch_ms=None, motion={"status": "permission_gated"})),
    ("HUMAN", "FINAL", "no_bot_evidence", [],
     _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8), shown=False)),
    ("SUSPECT", "FINAL", "input_anomaly", ["UNVERIFIED_PAGE_LOAD"],
     _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8, headers={"page_view": "missing"}),
           first_touch_ms=None, motion=_TABLE_MOTION)),
    ("SUSPECT", "FINAL", "input_anomaly", ["SENSORS_UNAVAILABLE"],
     _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, [], memory=4, cores=8, headers={"audio_hash_sessions": 4}),
           first_touch_ms=None, motion=_SENSORLESS_MOTION, visible_ms=40000)),
    ("SUSPECT", "FINAL", "input_anomaly", ["DESKTOP_IDLE"],
     _seen(_automation(fingerprint=dict(_WINDOWS_DESKTOP)), first_touch_ms=None, visible_ms=20000)),
    ("HUMAN", "FINAL", "no_bot_evidence", [],
     _seen(_automation(fingerprint=dict(_WINDOWS_DESKTOP)), first_touch_ms=None, visible_ms=2000)),
    ("SUSPECT", "FINAL", "input_anomaly", ["ENVIRONMENT_FAMILY"],
     _seen(_automation(signals=_PATCHED, fingerprint=dict(_WINDOWS_DESKTOP)), first_touch_ms=None, visible_ms=2000)),
    ("SUSPECT", "FINAL", "input_anomaly", ["NOT_VIEWED"],
     _seen(_automation(fingerprint=dict(_WINDOWS_DESKTOP)), shown=False)),
    ("HUMAN", "FINAL", "mobile_clean_environment", None,
     _seen(_phone(_ANDROID10, "Linux armv81", _ADRENO, _ANDROID_HAND, memory=4, cores=8), motion=_HAND_MOTION)),
    ("BOT", "FINAL", "automation_marker", None,
     _automation(browser_ua=_HEADLESS_UA, http_ua=_HEADLESS_UA, fingerprint=dict(_WINDOWS_DESKTOP))),
    # Policy 51: 15 moves travelling at 60 ms intervals (a script sleeping between moves) are an anomaly; the same
    # 15 moves at a mouse's 17 ms, and 18 moves fired by scrolling under a still pointer, are not.
    ("SUSPECT", "FINAL", "input_anomaly", ["SPARSE_POINTER"],
     _with_moves(_seen(_automation(fingerprint=dict(_WINDOWS_DESKTOP)), first_touch_ms=None, visible_ms=8000),
                 _moves(15, 60))),
    ("HUMAN", "FINAL", "no_bot_evidence", [],
     _with_moves(_seen(_automation(fingerprint=dict(_WINDOWS_DESKTOP)), first_touch_ms=None, visible_ms=8000),
                 _moves(15, 17))),
    ("HUMAN", "FINAL", "no_bot_evidence", [],
     _with_moves(_seen(_automation(fingerprint=dict(_WINDOWS_DESKTOP)), first_touch_ms=None, visible_ms=29000),
                 _moves(18, 60, step=0.0))),
)

# Frozen gate of policies 48-50.
THREE_VERDICT_GATE_V50 = {
    "rules": ["three_verdicts_v1"], "human_cases": 4, "suspect_cases": 5, "bot_cases": 1, "passed": 10,
    "fixture_fingerprint": "e91da1aa310c0ad3838248ad3ece7773ac0b1b9cd29d8834b4d6c220ddf1c1af",
}

THREE_VERDICT_GATE = {
    "rules": ["three_verdicts_v1", "sparse_pointer_v1"],
    "human_cases": sum(verdict == "HUMAN" for verdict, _, _, _, _ in THREE_VERDICT_CASES),
    "suspect_cases": sum(verdict == "SUSPECT" for verdict, _, _, _, _ in THREE_VERDICT_CASES),
    "bot_cases": sum(verdict == "BOT" for verdict, _, _, _, _ in THREE_VERDICT_CASES),
    "passed": len(THREE_VERDICT_CASES),
    "fixture_fingerprint": hashlib.sha256(
        json.dumps(THREE_VERDICT_CASES, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest(),
}
