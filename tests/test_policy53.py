"""Policy 53 (tls_stack_v1): a user agent claiming iOS whose telemetry arrived over a TLS stack that is not Apple's."""

import copy
import hashlib
import json

from core_ml.features.client_forgery import forgery_codes, ios_tls_mismatch, tls_stack
from core_ml.release_cases import (
    _APPLE_TLS,
    _BORINGSSL_TLS,
    _UNSEEN_TLS,
    CLIENT_FORGERY_CASES,
    CLIENT_FORGERY_RULE_GATE,
    CLIENT_FORGERY_RULE_GATE_V52,
)

IOS_SAFARI = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
              "Version/18.7 Mobile/15E148 Safari/604.1")
IOS_CHROME = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
              "CriOS/157.0.7778.100 Mobile/15E148 Safari/604.1")
IPAD = ("Mozilla/5.0 (iPad; CPU OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.7 "
        "Mobile/15E148 Safari/604.1")
IPAD_DESKTOP = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                "Version/26.6 Safari/605.1.15")
ANDROID = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 "
           "Mobile Safari/537.36")
# Production signatures (20-29 Nov 2026): the Apple order with AES-256 first in TLS 1.3 too, and ChaCha20-first BoringSSL.
APPLE_IOS26 = {"ciphers": "TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256:TLS_AES_128_GCM_SHA256:"
                          "ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-ECDSA-AES128-GCM-SHA256"}
CHACHA_FIRST = {"ciphers": "TLS_CHACHA20_POLY1305_SHA256:TLS_AES_128_GCM_SHA256:TLS_AES_256_GCM_SHA384:"
                           "ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305:ECDHE-ECDSA-AES128-GCM-SHA256"}


def payload(ua, tls):
    return {"fingerprint": {"userAgent": ua}, "_server_headers": ({"tls_client": tls} if tls is not None else {})}


def test_tls_stack_classifier():
    assert tls_stack(_APPLE_TLS) == "apple" and tls_stack(APPLE_IOS26) == "apple"
    assert tls_stack(_BORINGSSL_TLS) == "other_stack" and tls_stack(CHACHA_FIRST) == "other_stack"
    assert tls_stack(_UNSEEN_TLS) == "unknown", "an order never seen is not judged"
    assert tls_stack({"ciphers": "TLS_AES_128_GCM_SHA256:TLS_AES_256_GCM_SHA384"}) == "unknown", "TLS 1.3 suites only"
    assert tls_stack(None) == "unknown" and tls_stack({}) == "unknown" and tls_stack("x") == "unknown"


def test_rule_conditions():
    assert ios_tls_mismatch(payload(IOS_SAFARI, _BORINGSSL_TLS))
    assert ios_tls_mismatch(payload(IOS_CHROME, CHACHA_FIRST)), "Chrome on iOS still uses Apple's stack"
    assert ios_tls_mismatch(payload(IPAD, _BORINGSSL_TLS))
    assert not ios_tls_mismatch(payload(IOS_SAFARI, _APPLE_TLS))
    assert not ios_tls_mismatch(payload(IOS_CHROME, APPLE_IOS26)), "the author's iPhone (Chrome, iOS 18)"
    assert not ios_tls_mismatch(payload(IOS_SAFARI, _UNSEEN_TLS))
    assert not ios_tls_mismatch(payload(IOS_SAFARI, None)), "no TLS summary (older capture, other host)"
    assert not ios_tls_mismatch(payload(ANDROID, _BORINGSSL_TLS))
    assert not ios_tls_mismatch(payload(IPAD_DESKTOP, _BORINGSSL_TLS)), "a Mac user agent is not judged"
    assert not ios_tls_mismatch(None) and not ios_tls_mismatch({"fingerprint": "x", "_server_headers": "y"})


def test_forgery_code_on_phones_and_desktops():
    assert "TLS_STACK_MISMATCH" in forgery_codes(payload(IOS_SAFARI, _BORINGSSL_TLS), {}, desktop=False)
    assert "TLS_STACK_MISMATCH" not in forgery_codes(payload(IOS_SAFARI, _APPLE_TLS), {}, desktop=False)
    assert "TLS_STACK_MISMATCH" not in forgery_codes(payload(ANDROID, _BORINGSSL_TLS), {}, desktop=False)


def test_fixtures_and_frozen_gate():
    from api_service.main import ensemble_detector

    ours = CLIENT_FORGERY_CASES[59:]
    assert [(v, s, b) for v, s, b, _ in ours] == [
        ("HUMAN", "FINAL", "mobile_clean_environment"), ("SUSPECT", "FINAL", "mobile_risk"),
        ("BOT", "FINAL", "forged_browser"), ("HUMAN", "FINAL", "mobile_clean_environment"),
        ("HUMAN", "FINAL", "mobile_clean_environment"), ("HUMAN", "FINAL", "mobile_clean_environment")]
    for verdict, state, basis, case in ours:
        result = ensemble_detector.predict(copy.deepcopy(case))
        assert (result["verdict"], result["decision_state"], result["breakdown"]["decision_basis"]) == (verdict, state, basis)
    suspect = ensemble_detector.predict(copy.deepcopy(ours[1][3]))
    assert suspect["breakdown"]["mobile_human"]["risk"] == ["TLS_STACK_MISMATCH"]
    assert any("tls stack mismatch" in reason for reason in suspect["reasons"])
    bot = ensemble_detector.predict(copy.deepcopy(ours[2][3]))
    assert bot["breakdown"]["automation_rule"] == "forged_browser_v1" and bot["breakdown"]["verdict_locked"] is True
    assert any("desktop fonts, tls stack mismatch" in reason for reason in bot["reasons"])
    assert CLIENT_FORGERY_RULE_GATE_V52["fixture_fingerprint"] == hashlib.sha256(
        json.dumps(CLIENT_FORGERY_CASES[:59], sort_keys=True, default=str).encode("utf-8")).hexdigest()
    assert "tls_stack_v1" in CLIENT_FORGERY_RULE_GATE["rules"] and CLIENT_FORGERY_RULE_GATE["passed"] == 65
    assert "tls_stack_v1" not in CLIENT_FORGERY_RULE_GATE_V52["rules"]


def test_same_phone_without_tls_is_unchanged():
    """Sessions without a TLS summary (everything before 20 Nov 2026) keep their verdict."""
    from api_service.main import ensemble_detector

    case = copy.deepcopy(CLIENT_FORGERY_CASES[60][3])
    case["_server_headers"].pop("tls_client")
    assert ensemble_detector.predict(case)["verdict"] == "HUMAN"


def test_policy_version():
    from core_ml.models.ensemble import DECISION_POLICY_VERSION

    assert DECISION_POLICY_VERSION == "53"
