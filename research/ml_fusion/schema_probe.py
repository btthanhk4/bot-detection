"""Print the field structure (key paths, types, fill rate) of selected collections. No values of identifiers are printed."""
import collections
import sys

from archive_reader import iter_docs

ARCHIVE = sys.argv[1]
COLLS = set(sys.argv[2].split(","))
LIMIT = int(sys.argv[3]) if len(sys.argv) > 3 else 3000
SAFE_VALUE_KEYS = {"verdict", "final_verdict", "label", "source", "device_type", "decision_basis", "basis", "verdict_basis",
                   "policy_version", "site", "page_kind", "mapped", "verdict_mapped", "verdict_locked", "reason", "reasons", "codes"}

paths = {c: collections.Counter() for c in COLLS}
types = {c: collections.defaultdict(set) for c in COLLS}
seen = collections.Counter()


def walk(c, d, prefix="", depth=0):
    for k, v in d.items():
        p = f"{prefix}.{k}" if prefix else k
        paths[c][p] += 1
        types[c][p].add(type(v).__name__)
        if isinstance(v, dict) and depth < 3:
            walk(c, v, p, depth + 1)


for coll, doc in iter_docs(ARCHIVE, COLLS):
    if seen[coll] >= LIMIT:
        continue
    seen[coll] += 1
    walk(coll, doc)

for c in COLLS:
    print(f"=== {c} (sampled {seen[c]})")
    for p, n in sorted(paths[c].items()):
        if n / max(seen[c], 1) >= 0.02:
            print(f"  {p:70s} {n / seen[c]:5.0%}  {','.join(sorted(types[c][p]))}")
