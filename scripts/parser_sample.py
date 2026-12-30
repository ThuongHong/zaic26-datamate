"""Parser probe samples (docs/experiments/2026-10-29-parser-probe.md §2). Reads ids and business ids only, never answers.jsonl.
ids.json: 15 per DEV business from DEV questions outside the pool; pilot_ids.json (M1): 2 pool questions per DEV business;
pilot2_ids.json: 2 more pool questions per DEV business, disjoint from pilot_ids.json (seed 2028)."""
import json
import random
from pathlib import Path

from p1_score import TRAIN, read

DIR = Path("docs/experiments/2026-10-29-parser-probe")
POOL_FILES = ["tests/fixtures/exec_dev_specs.jsonl", "docs/experiments/2026-10-29-c-oracle/specs.jsonl"]


def pick(dev, by_biz, n, seed=2027):
    rng = random.Random(seed)
    return [i for b in sorted(dev) for i in rng.sample(sorted(by_biz[b]), n)]


def main():
    dev = json.loads(Path("docs/splits.json").read_text())["dev"]
    pool = {r["id"]: r["business_id"] for f in POOL_FILES for r in read(f)}
    assert len(pool) == 307, len(pool)
    qs = [(q["id"], q["business_id"]) for q in read(TRAIN / "questions.jsonl") if q["business_id"] in dev]
    rest = {b: [i for i, bb in qs if bb == b and i not in pool] for b in dev}
    inpool = {b: [i for i, bb in pool.items() if bb == b] for b in dev}
    ids, pilot = pick(dev, rest, 15), pick(dev, inpool, 2)
    assert len(ids) == len(set(ids)) == 300 and not set(ids) & set(pool) and len(pilot) == len(set(pilot)) == 40
    rest2 = {b: [i for i in inpool[b] if i not in pilot] for b in dev}
    pilot2 = pick(dev, rest2, 2, 2028)
    assert len(pilot2) == len(set(pilot2)) == 40 and not set(pilot2) & set(pilot)
    DIR.mkdir(parents=True, exist_ok=True)
    (DIR / "ids.json").write_text(json.dumps(ids, indent=0))
    (DIR / "pilot_ids.json").write_text(json.dumps(pilot, indent=0))
    (DIR / "pilot2_ids.json").write_text(json.dumps(pilot2, indent=0))
    print(f"{len(ids)} ids, {len(pilot)} pilot ids + {len(pilot2)} pilot2 ids -> {DIR}")


if __name__ == "__main__":
    main()
