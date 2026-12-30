"""C oracle sample: 5 questions per DEV business (seed 2026), excluding the P1 pilot ids whose gold was
read while building the agent -> docs/experiments/2026-10-29-c-oracle/ids.json. Never reads answers.jsonl."""
import json
import random
from pathlib import Path

from p1_score import TRAIN, read

OUT = Path("docs/experiments/2026-10-29-c-oracle/ids.json")


def main():
    dev = json.loads(Path("docs/splits.json").read_text())["dev"]
    pilot = set(json.loads(Path("runs/p1/task_ids.json").read_text()))
    qs = read(TRAIN / "questions.jsonl")
    rng, ids = random.Random(2026), []
    for b in sorted(dev):
        pool = sorted(q["id"] for q in qs if q["business_id"] == b and q["id"] not in pilot)
        ids += rng.sample(pool, 5)
    assert len(ids) == len(set(ids)) == 5 * len(dev) and not set(ids) & pilot
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(ids, indent=0))
    print(f"{len(ids)} ids -> {OUT}")


if __name__ == "__main__":
    main()
