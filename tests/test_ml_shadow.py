"""DATACAT-ML shadow scorer: loads, scores, explains, never raises, never changes the verdict."""
import copy
import math

import pytest

from core_ml import ml_shadow

pytestmark = pytest.mark.ml_shadow


def _desktop_bot_doc():
    # A desktop "Chrome" with three environment families and two contradictions from two sources.
    return {
        "fingerprint": {"userAgent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/147.0 Safari/537.36",
                        "fontsCount": 0, "hardwareConcurrency": 640, "deviceMemory": 8, "maxTouchPoints": 0,
                        "pluginsLength": 0, "pixelRatio": 1, "colorDepth": 24},
        "botd": {"detectors": {"webdriver": False, "virtualGpu": True}, "heuristicScore": 0.6, "flaggedCount": 3},
        "breakdown": {
            "automation_evidence": {"families": {"GPU": ["x"], "CONTEXT": ["x"], "HEADLESS_ENV": ["x"]}, "family_count": 3,
                                    "markers": [], "cloud_vm": False},
            "client_forgery": {"codes": ["SERVER_CPU"], "contradictions": ["SERVER_CPU", "ENVIRONMENT_EVIDENCE"]},
            "desktop_risk": {"codes": ["SERVER_CPU", "ENVIRONMENT_EVIDENCE", "PLUGINS_EMPTY"]},
            "touch": {"taps": 0, "gestures": 0, "gestures_total": 0},
            "mouse_points": 0,
        },
        "mouse_stats": {}, "mouse_trajectory": [],
    }


def _phone_human_doc():
    # An Android phone touched five times, held in the hand, no evidence against it.
    return {
        "fingerprint": {"userAgent": "Mozilla/5.0 (Linux; Android 14; SM-A155F) AppleWebKit/537.36 Chrome/141.0 Mobile Safari/537.36",
                        "fontsCount": 5, "hardwareConcurrency": 8, "deviceMemory": 4, "maxTouchPoints": 5,
                        "pluginsLength": 0, "pixelRatio": 2.625, "colorDepth": 24},
        "botd": {"detectors": {"webdriver": False}, "heuristicScore": 0, "flaggedCount": 0},
        "breakdown": {
            "automation_evidence": {"families": {}, "family_count": 0, "markers": [], "cloud_vm": False},
            "client_forgery": {"codes": [], "contradictions": []},
            "mobile_human": {"risk": [], "gestures": 5, "held_eligible": True},
            "touch": {"taps": 5, "gestures": 5, "gestures_total": 5, "zero_time_taps": 0, "synthetic_contact_gestures": 0},
            "presence": {"codes": [], "visible_ms": 21000, "motion": {"status": "ok", "events": 1200, "gravity": 9.79,
                                                                       "gravity_sd": 0.21, "tilt_deg": 34.0, "rotation_sd": 6.5}},
            "mouse_points": 0,
        },
        "mouse_stats": {}, "mouse_trajectory": [],
    }


@pytest.fixture(scope="module")
def scorer():
    return ml_shadow.ShadowScorer()


def test_model_has_the_research_feature_contract(scorer):
    assert len(scorer.feature_names) == 223
    assert {m for m in scorer.methods} <= set(ml_shadow.GROUPS)
    assert scorer.vector({}).shape == (1, 223)
    assert all(math.isnan(v) for v in scorer.vector({})[0])


def test_score_is_a_probability_with_an_explanation(scorer):
    out = scorer.score(_desktop_bot_doc())
    assert 0.0 <= out["bot_probability"] <= 1.0
    assert out["version"] == ml_shadow.SHADOW_VERSION
    assert len(out["top_features"]) == 3
    assert set(out["method_contribution"]) <= set(ml_shadow.GROUPS)
    expected = "BOT" if out["bot_probability"] >= 0.9 else "SUSPECT" if out["bot_probability"] >= 0.5 else "HUMAN"
    assert out["verdict"] == expected
    assert scorer.score(_desktop_bot_doc()) == out  # deterministic


def test_bot_evidence_scores_above_a_held_phone(scorer):
    bot = scorer.score(_desktop_bot_doc())
    human = scorer.score(_phone_human_doc())
    assert bot["bot_probability"] >= 0.9
    assert human["bot_probability"] < 0.5
    assert bot["top_features"][0]["method"] == "specification"


def test_shadow_never_raises_and_never_changes_the_analysis(monkeypatch):
    monkeypatch.setenv("ML_SHADOW_ENABLED", "1")
    analysis = {"verdict": "HUMAN", "breakdown": {"automation_evidence": "not a dict"}, "reasons": ["r"]}
    before = copy.deepcopy(analysis)
    out = ml_shadow.shadow_score({"fingerprint": "garbage", "mouse": {"records": [{"x": "a"}]}}, analysis)
    assert analysis == before
    assert out is not None and out["version"] == ml_shadow.SHADOW_VERSION


def test_shadow_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("ML_SHADOW_ENABLED", "0")
    assert ml_shadow.shadow_score({}, {"verdict": "BOT"}) is None


def test_document_view_matches_what_save_detection_result_stores():
    records = [{"type": "move", "x": 10 + i, "y": 20 + (i % 7), "time": 1000 + 16 * i} for i in range(60)]
    records.append({"type": "move", "x": 1, "y": 1, "time": 2000, "source": "touch"})
    view = ml_shadow.document_view({"mouse": {"records": records}, "fingerprint": {"userAgent": "x"}},
                                   {"breakdown": {"k": 1}})
    assert view["breakdown"] == {"k": 1}
    assert view["mouse_stats"]["chunks_count"] >= 1 and view["mouse_stats"]["has_enough_data"] is True
    assert len(view["mouse_trajectory"]) == 61  # touch records are kept in the trajectory, as stored


def test_mouse_rescore_runs_on_every_session_with_enough_moves(scorer):
    records = [{"type": "move", "x": 100 + 3 * i, "y": 200 + (i % 9) * 2, "time": 1000 + 17 * i} for i in range(80)]
    doc = ml_shadow.document_view({"mouse": {"records": records}, "fingerprint": {"userAgent": "x"}}, {"breakdown": {}})
    feats = ml_shadow.features(doc)  # without models: scores stay missing, sufficiency is still recorded
    assert feats["rs_enough"] == 1.0 and math.isnan(feats["rs_lstm"])


def test_api_records_the_shadow_without_changing_the_verdict(monkeypatch):
    from fastapi.testclient import TestClient

    from api_service import database, main

    monkeypatch.setenv("ML_SHADOW_ENABLED", "1")
    monkeypatch.setattr(main.settings, "CAPTURE_ENABLED", False)
    monkeypatch.setattr(main, "_require_inference_models", lambda: None)
    monkeypatch.setattr(main.ensemble_detector, "predict",
                        lambda data: {"verdict": "HUMAN", "breakdown": _phone_human_doc()["breakdown"]})
    saved = []
    monkeypatch.setattr(database, "save_detection_result", lambda data, analysis: saved.append(analysis) or "s")
    main._rate_limit_records.clear()
    response = TestClient(main.app).post("/api/v1/telemetry", json={"sessionId": "shadow-s", "visitorId": "v"})
    assert response.status_code == 200
    assert "ml_shadow" not in response.json() and "bot_probability" not in response.json()
    assert saved and saved[0]["verdict"] == "HUMAN"
    assert saved[0]["ml_shadow"]["version"] == ml_shadow.SHADOW_VERSION
