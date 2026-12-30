"""Full submission-config parse (G3 role mapping by the same LLM + parse arms with rescue / re-parse), Round 6 source.

usage: python r6_full_driver.py SPLIT OUT IDS.json
Same config as the cached Public Ornith run (/marimo/r6/config.json). No cached roles: run.main calls map_all with the LLM.
"""
import sys
from pathlib import Path

R6 = Path("/marimo/r6")
sys.path.insert(0, str(R6 / "src"))


def main():
    from datamate.parse import run

    split, out, ids = sys.argv[1], sys.argv[2], sys.argv[3]
    run.main(["--split", split, "--out", out, "--config", str(R6 / "config.json"), "--ids", ids,
              "--dsl", str(R6 / "assets/dsl.md"), "--pool", *sorted(str(p) for p in (R6 / "assets").glob("pool_*.jsonl"))])
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
