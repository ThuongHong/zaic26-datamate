"""Pub #1 sample: 250 public-test ids at random (seed 2026), ids only — question texts are not read here.
-> docs/experiments/2026-10-29-pub1/ids.json"""
import json
import random
from pathlib import Path

OUT = Path("docs/experiments/2026-10-29-pub1/ids.json")
QUESTIONS = Path("data/public_test/public_test/questions.jsonl")


def main():
    ids = sorted(json.loads(x)["id"] for x in QUESTIONS.read_text(encoding="utf-8").splitlines() if x.strip())
    pick = random.Random(2026).sample(ids, 250)
    assert len(ids) == 1000 and len(set(pick)) == 250
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(pick, indent=0))
    print(f"{len(pick)} of {len(ids)} ids -> {OUT}")


if __name__ == "__main__":
    main()
