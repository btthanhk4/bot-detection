"""Aggregate-only probe: docs per session, date range, manual labels, labeled_captures fields."""
import collections
import sys

from archive_reader import iter_docs

A = sys.argv[1]
per_session = collections.Counter()
days = collections.Counter()
verdicts = collections.Counter()
for _, d in iter_docs(A, {"detection_results"}):
    per_session[d.get("sessionId")] += 1
    days[d["created_at"].strftime("%m-%d")] += 1
    verdicts[d.get("verdict")] += 1
print("detection_results docs:", sum(per_session.values()), "distinct sessions:", len(per_session),
      "max docs/session:", max(per_session.values()))
print("by day:", dict(sorted(days.items())))
print("verdicts:", dict(verdicts))

ml = collections.Counter()
ml_keys = collections.Counter()
for _, d in iter_docs(A, {"research_sessions"}):
    m = d.get("manual_label")
    if m:
        ml[(m.get("source"), m.get("label"))] += 1
        for k in m:
            ml_keys[k] += 1
print("manual labels (source,label):", dict(ml))
print("manual_label keys:", dict(ml_keys))

lk = collections.Counter()
lab = collections.Counter()
for _, d in iter_docs(A, {"labeled_captures"}):
    for k in d:
        lk[k] += 1
    lab[(str(d.get("label")), str(d.get("source")))] += 1
print("labeled_captures keys:", dict(lk))
print("labeled_captures label/source:", dict(lab))
