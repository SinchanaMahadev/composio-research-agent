"""HUMAN CHECK.
  python check.py sample   -> makes human_check.csv (20 apps, 2 per category)
  (you read the official docs and fill it in; do NOT look at the agent's answers first)
  python check.py score    -> compares pass 1 and pass 2 with your answers
"""
import csv, random, sys
from collections import defaultdict
from common import CHOICES, LIST_FIELDS, RESULTS, ROOT, load_apps, read_json, write_json

FIELDS = ["auth_methods", "access", "api_type", "mcp", "verdict"]
SHEET = ROOT / "human_check.csv"


def sample(seed=42):
    if SHEET.exists():
        sys.exit("human_check.csv already exists - not overwriting your work.")
    groups = defaultdict(list)
    for a in load_apps():
        groups[a["category"]].append(a)
    rng = random.Random(seed)
    with open(SHEET, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "app", "hint", *FIELDS, "docs_url_you_used", "notes"])
        for apps in groups.values():
            for a in sorted(rng.sample(apps, 2), key=lambda x: int(x["id"])):
                w.writerow([a["id"], a["app"], a["hint"]] + [""] * (len(FIELDS) + 2))
    print("Created human_check.csv. Allowed answers (join several with ; ):")
    for field in FIELDS:
        print(f"  {field}: {', '.join(CHOICES[field])}")


def parse(field, text):
    values = sorted({v.strip().lower() for v in text.split(";") if v.strip()})
    bad = [v for v in values if v not in CHOICES[field]]
    if bad or (field not in LIST_FIELDS and len(values) > 1):
        sys.exit(f"Invalid answer for {field}: '{text}'. Allowed: {CHOICES[field]}")
    return values if field in LIST_FIELDS else values[0]


def score():
    if not SHEET.exists():
        sys.exit("No human_check.csv. Run: python check.py sample")
    with open(SHEET, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    truth = {r["id"]: {k: parse(k, r[k]) for k in FIELDS if (r.get(k) or "").strip()} for r in rows}
    truth = {k: v for k, v in truth.items() if v}
    if not truth:
        sys.exit("human_check.csv has no answers yet.")
    # Compare the same apps in both passes so the two numbers are fair.
    ids = [i for i in truth if all((RESULTS / p / f"{i}.json").exists() for p in ("pass1", "pass2"))]
    skipped = sorted(set(truth) - set(ids), key=int)
    if not ids:
        sys.exit("None of your checked apps has both pass 1 and pass 2 results yet.")
    report = {"apps_checked": len(ids), "skipped_ids": skipped, "truth": {i: truth[i] for i in ids}, "passes": {}}
    # Pass 3 (recover.py) is scored too once every checked app has one.
    stages = ["pass1", "pass2"] + (["pass3"] if all((RESULTS / "pass3" / f"{i}.json").exists() for i in ids) else [])
    for p in stages:
        per = {k: [0, 0] for k in FIELDS}
        misses = []
        for i in ids:
            rec = read_json(RESULTS / p / f"{i}.json")
            for field, correct in truth[i].items():
                per[field][1] += 1
                if rec[field] == correct:
                    per[field][0] += 1
                else:
                    misses.append({"app": rec["app"], "field": field, "agent": rec[field], "human": correct})
        right = sum(v[0] for v in per.values())
        total = sum(v[1] for v in per.values())
        report["passes"][p] = {"right": right, "total": total, "per_field": per, "misses": misses}
        if total:
            print(f"{p}: {right}/{total} = {100 * right / total:.1f}%")
    write_json(RESULTS / "accuracy.json", report)
    if skipped:
        print("Skipped (agent has no result yet):", ", ".join(skipped))


if __name__ == "__main__":
    {"sample": sample, "score": score}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
