"""Token counts of a rulebook (Vietnamese) and of its section 1 vs an English translation.

Usage: count_rulebook_tokens.py <dir with <model>.json tokenizers + sec1_en.md> <rulebook.md>
"""
import re
import sys
from pathlib import Path

from tokenizers import Tokenizer

d, rb = Path(sys.argv[1]), Path(sys.argv[2]).read_text(encoding="utf-8")
sec1 = re.split(r"(?m)^(?=## )", rb)[1]
en = (d / "sec1_en.md").read_text(encoding="utf-8")
print(f"{'tokenizer':32} {'rulebook VI':>11} {'sec1 VI':>8} {'sec1 EN':>8} {'EN/VI':>6}")
for f in sorted(d.glob("*.json")):
    tok = Tokenizer.from_file(str(f))
    rb_n, vi, eng = (len(tok.encode(s, add_special_tokens=False).ids) for s in (rb, sec1, en))
    print(f"{f.stem:32} {rb_n:>11} {vi:>8} {eng:>8} {eng / vi:>6.2f}")
print("chars: rulebook", len(rb), "sec1 VI", len(sec1), "sec1 EN", len(en))
