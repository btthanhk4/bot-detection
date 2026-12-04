"""The two-method view of a verdict (presentation only) and its copy in the dashboard."""
import json
import pathlib
import re

from core_ml import detection_methods as dm

DASHBOARD = pathlib.Path(__file__).resolve().parents[1] / "api_service" / "dashboard.html"


def _js_object(name: str):
    text = DASHBOARD.read_text(encoding="utf-8")
    match = re.search(rf"const {name} = (\{{.*?\}});", text, flags=re.S)
    assert match, name
    return match.group(1)


def test_dashboard_holds_the_same_basis_table():
    assert json.loads(_js_object("METHOD_OF_BASIS")) == dm.METHOD_OF_BASIS


def test_dashboard_holds_the_same_rule_and_code_exceptions():
    text = DASHBOARD.read_text(encoding="utf-8")
    keyboard = json.loads(re.search(r"const KEYBOARD_RULES = (\[.*?\]);", text).group(1).replace("'", '"'))
    mouse_codes = json.loads(re.search(r"const MOUSE_DESKTOP_CODES = (\[.*?\]);", text).group(1).replace("'", '"'))
    assert set(keyboard) == dm.KEYBOARD_RULES
    assert set(mouse_codes) == dm.MOUSE_DESKTOP_CODES


def test_every_policy_basis_has_a_method():
    from core_ml.models import ensemble

    source = pathlib.Path(ensemble.__file__).read_text(encoding="utf-8")
    produced = set(re.findall(r'"([a-z_]+)" if automation_rule', source))
    assert produced, "the policy's basis names were not found"
    assert produced <= set(dm.METHOD_OF_BASIS) | {"desktop_risk"}


def test_mouse_rules_and_models_are_the_mouse_method():
    assert dm.detection_method({"decision_basis": "ensemble"}) == dm.MOUSE
    assert dm.detection_method({"decision_basis": "synthetic_input", "automation_rule": "synthetic_pointer_path_v1"}) == dm.MOUSE
    assert dm.detection_method({"decision_basis": "synthetic_input", "automation_rule": "synthetic_pointer_v1"}) == dm.MOUSE
    assert dm.detection_method({"decision_basis": "replayed_trajectory"}) == dm.MOUSE
    assert dm.detection_method({"decision_basis": "desktop_risk",
                                "desktop_risk": {"codes": ["FRAME_LOCKED_POINTER"]}}) == dm.MOUSE


def test_browser_signals_and_the_combination_framework():
    assert dm.detection_method({"decision_basis": "forged_browser"}) == dm.BROWSER
    assert dm.detection_method({"decision_basis": "emulated_phone"}) == dm.BROWSER
    assert dm.detection_method({"decision_basis": "mobile_light_touch"}) == dm.BROWSER
    assert dm.detection_method({"decision_basis": "synthetic_input", "automation_rule": "synthetic_typing_v1"}) == dm.BROWSER
    assert dm.detection_method({"decision_basis": "desktop_risk", "desktop_risk": {"codes": ["SERVER_CPU"]}}) == dm.BROWSER
    assert dm.detection_method({"decision_basis": "no_bot_evidence"}) == dm.COMBINATION
    assert dm.detection_method({"decision_basis": "input_anomaly"}) == dm.COMBINATION
    assert dm.detection_method({}) is None and dm.detection_method(None) is None
