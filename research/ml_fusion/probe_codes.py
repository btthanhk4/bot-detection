"""Count code vocabularies stored in detection_results (aggregate only)."""
import collections
import sys

from archive_reader import iter_docs

A = sys.argv[1]
C = collections.defaultdict(collections.Counter)


def g(d, path, default=None):
    for k in path.split("."):
        if not isinstance(d, dict):
            return default
        d = d.get(k)
    return d if d is not None else default


fields = {
    "reasons": "reasons",
    "suspect_reason_codes": "breakdown.suspect_reason_codes",
    "decision_basis": "breakdown.decision_basis",
    "forgery.codes": "breakdown.client_forgery.codes",
    "forgery.contradictions": "breakdown.client_forgery.contradictions",
    "auto.markers": "breakdown.automation_evidence.markers",
    "auto.rule": "breakdown.automation_evidence.rule",
    "automation_rule": "breakdown.automation_rule",
    "desktop_risk.codes": "breakdown.desktop_risk.codes",
    "input.evidence_codes": "breakdown.input_provenance.evidence_codes",
    "input.synthetic_input_rule": "breakdown.input_provenance.synthetic_input_rule",
    "typing.codes": "breakdown.input_provenance.typing.codes",
    "presence.codes": "breakdown.presence.codes",
    "mobile_human.rule": "breakdown.mobile_human.rule",
    "mobile_human.risk": "breakdown.mobile_human.risk",
    "mobile_human.held_rule": "breakdown.mobile_human.held_rule",
    "touch.research_flags": "breakdown.touch.research_flags",
    "three_verdicts.anomalies": "breakdown.three_verdicts.anomalies",
    "motion.status": "breakdown.presence.motion.status",
    "profile_shadow.signals": "breakdown.profile_shadow.signals",
    "botd.reasons": "botd.reasons",
    "decision_state": "decision_state",
}
for _, d in iter_docs(A, {"detection_results"}):
    for name, path in fields.items():
        v = g(d, path)
        if isinstance(v, list):
            for x in v:
                C[name][x if isinstance(x, str) else str(x)[:60]] += 1
        elif v is not None:
            C[name][str(v)[:60]] += 1
    fam = g(d, "breakdown.automation_evidence.families", {}) or {}
    for k in fam:
        C["families"][k] += 1
for name, c in C.items():
    print(f"== {name} ({len(c)})")
    print("   " + "; ".join(f"{k}:{n}" for k, n in c.most_common(45)))
