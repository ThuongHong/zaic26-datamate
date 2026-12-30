"""Ids whose question hits a Nhà thuốc rulebook row under the PRE-parse-v5 guard (rows uncited): the questions whose parse-v4
output may now be answered wrongly, re-parsed with parse-v5 (rx/ingredient). Runtime-style routing on question text, no answers."""
import json
import sys
from pathlib import Path

from datamate import guard as G

WIDE = {"hoat chat", "ke don"}  # routing only: one distinctive bigram of the rx/ingredient rows is enough to re-parse


def main():
    split, ids_files, out = Path(sys.argv[1]), sys.argv[2:-1], sys.argv[-1]
    G.CITED = {r for r in G.CITED if r[0] != G.PH}  # as before parse-v5
    rb = G.parse_rulebook((split / "rulebook.md").read_text(encoding="utf-8"))
    want = {i for f in ids_files for i in json.loads(Path(f).read_text())}
    sel = [q["id"] for q in map(json.loads, (split / "questions.jsonl").read_text(encoding="utf-8").splitlines())
           if q["id"] in want and (G.term_guard(q["question"], rb) or G.bigrams(q["question"], False) & WIDE)]
    Path(out).write_text(json.dumps(sel))
    print(len(sel), "of", len(want))


if __name__ == "__main__":
    main()
