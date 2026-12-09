"""Compact per-field mismatch report: one line per wrong field, grouped by field.
Usage: python eval/diff.py [outputs_dir] [labels_dir]"""
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from score import field_matches  # noqa: E402

out_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "eval/outputs")
lab_dir = Path(sys.argv[2] if len(sys.argv) > 2 else "dev/labelled/labels")
bad = defaultdict(list)
intent = []


def short(v):
    if isinstance(v, dict):
        v = {k: x for k, x in v.items() if k not in ("evidence", "ticket_id")}
        return ",".join(str(x) for x in v.values())
    return str(v)


def get(d, f):
    for k in f.split("."):
        d = (d or {}).get(k)
    return d


for lf in sorted(lab_dir.glob("*.json")):
    lab = json.loads(lf.read_text())
    tid, exp = lab["thread_id"], lab["expected"]
    p = out_dir / f"{tid}.json"
    o = (json.loads(p.read_text()).get("output") if p.exists() else None) or {}
    if not o:
        bad["MISSING"].append(tid)
        continue
    if o.get("intent") != exp["intent"]:
        intent.append(f"{tid}: {o.get('intent')} != {exp['intent']}")
    for f, ok in field_matches(o, exp).items():
        if not ok:
            bad[f].append(f"{tid}: got {short(get(o, f))} | want {short(get(exp, f))}")
print("intent:", len(intent))
for x in intent:
    print("  ", x)
for f, xs in sorted(bad.items(), key=lambda kv: -len(kv[1])):
    print(f"{f}: {len(xs)}")
    for x in xs:
        print("  ", x)
