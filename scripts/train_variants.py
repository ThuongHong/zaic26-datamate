"""Train-question variants for robustness checks (train split only; official FAQ allows synthetic data from train).

usage: train_variants.py OUT_DIR [--per-business 14] [--seed 0]
Takes questions of data/train written cleanly (accents on, none of the shorthands below) and rewrites each one per family,
keeping business, as-of date and therefore the train answer:
- noaccent: accents dropped (768/3000 train questions are typed that way);
- telex: Telex typed with the input method off, keys after the word ("ddieenj", "vaayj" occur in train);
- vni: VNI typed the same way, digits after the word ("tha1ng", "d9o7n" -> written "don79");
- abbr: the shorthands train questions use (bn/bnhiu/nhiu, dthu, dc/đc, hnay, hqua, vs, ko/hok, j, sp, hd, th, z);
- mixed: noaccent + abbr.
Writes OUT_DIR/questions.jsonl (id = <train id>__<family>, question, business_id, as_of_date: the parse input, no answers)
and OUT_DIR/answers.jsonl (the train answer under each variant id; stays local). Deterministic for a seed.
"""
import argparse
import collections
import json
import random
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from datamate.parse.vn_text import plain

ROOT = Path(__file__).resolve().parents[1]
# shorthand -> what it stands for, as train questions write them (counts in data/train/questions.jsonl, 2026-11-12)
ABBR = [("bao nhiêu", ["bn", "bnhiu", "bao nhiu"]), ("doanh thu", ["dthu"]), ("được", ["dc", "đc"]), ("hôm nay", ["hnay"]),
        ("hôm qua", ["hqua"]), ("với", ["vs"]), ("không", ["ko", "hok"]), ("gì", ["j"]), ("sản phẩm", ["sp"]),
        ("hoá đơn", ["hd"]), ("hóa đơn", ["hd"]), ("tháng", ["th"])]
SHORT = re.compile(r"\b(?:bn|bnhiu|nhiu|dthu|dc|đc|hnay|hqua|vs|ko|hok|j|sp|hd|th|z)\b")
TONE_TELEX = {"́": "s", "̀": "f", "̉": "r", "̃": "x", "̣": "j"}
TONE_VNI = {"́": "1", "̀": "2", "̉": "3", "̃": "4", "̣": "5"}
# base letters with a hat / horn / breve, as Telex and VNI type them
SHAPE_TELEX = {"â": "aa", "ê": "ee", "ô": "oo", "ă": "aw", "ơ": "ow", "ư": "uw", "đ": "dd"}
SHAPE_VNI = {"â": "a6", "ê": "e6", "ô": "o6", "ă": "a8", "ơ": "o7", "ư": "u7", "đ": "d9"}


def _split(word):
    """(base letters with shapes kept, tone mark or None) of one lower-case word."""
    tone, out = None, []
    for ch in unicodedata.normalize("NFD", word):
        if ch in TONE_TELEX:
            tone = ch
        else:
            out.append(ch)
    return unicodedata.normalize("NFC", "".join(out)), tone


def _typed(word, shapes, tones, keys_after):
    base, tone = _split(word.lower())
    if tone is None and not any(ch in shapes for ch in base):
        return word
    letters, keys = [], []
    for ch in base:
        if ch in shapes:
            k = shapes[ch]
            letters.append(k[0])
            keys.append(k[1:])
        else:
            letters.append(ch)
    if keys_after:  # free typing: the word's letters, then its keys (Telex "ddieenj" keeps inside doubles; VNI "don79")
        s = "".join(letters) + "".join(keys) + (tones[tone] if tone else "")
    else:
        s = "".join(letters) + (tones[tone] if tone else "")
    return s


def telex(q):
    def word(m):
        w = m.group(0)
        base, tone = _split(w.lower())
        s = "".join(SHAPE_TELEX.get(ch, ch) for ch in base)  # Telex doubles are typed inside the word
        return s + (TONE_TELEX[tone] if tone else "")
    return re.sub(r"[^\W\d_]+", word, q.lower())


def vni(q):
    return re.sub(r"[^\W\d_]+", lambda m: _typed(m.group(0), SHAPE_VNI, TONE_VNI, True), q.lower())


def noaccent(q):
    return plain(q)


def abbr(q, rng):
    s = q
    for long, shorts in ABBR:
        s = re.sub(rf"(?i)\b{re.escape(long)}\b", lambda m, shorts=shorts: rng.choice(shorts), s)
    s = re.sub(r"\s*\b(vậy|thế)\s*\?*\s*$", " z", s.rstrip())
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out")
    ap.add_argument("--per-business", type=int, default=14)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    qs = [json.loads(x) for x in open(ROOT / "data/train/questions.jsonl", encoding="utf-8")]
    ans = {r["id"]: r for r in map(json.loads, open(ROOT / "data/train/answers.jsonl", encoding="utf-8"))}
    by = collections.defaultdict(list)
    for q in qs:
        if plain(q["question"]) != q["question"].lower() and not SHORT.search(q["question"].lower()):
            by[q["business_id"]].append(q)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows, golds = [], []
    for b in sorted(by):
        for q in rng.sample(by[b], min(a.per_business, len(by[b]))):
            forms = {"noaccent": noaccent(q["question"]), "telex": telex(q["question"]), "vni": vni(q["question"]),
                     "abbr": abbr(q["question"], rng)}
            forms["mixed"] = noaccent(abbr(q["question"], rng))
            for fam, text in forms.items():
                vid = f"{q['id']}__{fam}"
                rows.append({**{k: v for k, v in q.items() if k != "question"}, "id": vid, "question": text})
                golds.append({**ans[q["id"]], "id": vid})
    (out / "questions.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (out / "answers.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in golds), encoding="utf-8")
    print(len(rows), "variants of", len(rows) // 5, "train questions ->", out)


if __name__ == "__main__":
    main()
