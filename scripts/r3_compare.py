"""R3: paired exact McNemar between two scored runs (exec.jsonl in each RUN_DIR)."""
import json
import sys
from math import comb
from pathlib import Path


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(b, c) + 1)) / 2**n)


def correct(run):
    rows = [json.loads(x) for x in (Path(run) / "exec.jsonl").read_text(encoding="utf-8").splitlines()]
    return {r["id"]: r["bucket"] == "ok" for r in rows}


def main():
    a, b = correct(sys.argv[1]), correct(sys.argv[2])
    assert a.keys() == b.keys(), "runs cover different questions"
    nb = sum(a[i] and not b[i] for i in a)  # A right, B wrong
    nc = sum(b[i] and not a[i] for i in a)
    print(f"n={len(a)} A_only={nb} B_only={nc} p={mcnemar_exact(nb, nc):.4f}")


if __name__ == "__main__":
    main()
