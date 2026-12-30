"""Masked question templates and few-shot retrieval from the pool (never from the question's own business)."""
import difflib
import random
import re
import unicodedata

_QUOTED = re.compile(r"\"[^\"]*\"|“[^”]*”|'[^']*'|‘[^’]*’")
_DATE = re.compile(r"\d{1,4}[/-]\d{1,2}(?:[/-]\d{2,4})?")
_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def _plain(text):
    """Lower-case, đ -> d, accents stripped."""
    t = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def mask(text):
    t = _plain(text)
    t = _QUOTED.sub("<name>", t)
    t = _DATE.sub("<date>", t)
    return " ".join(_NUM.sub("<num>", t).split())


def without_measures(pool, hide):
    """Pool entries whose spec uses none of the hidden measures."""
    from datamate.exec.spec import measures
    return [p for p in pool if not set(measures(p["spec"])) & set(hide)] if hide else pool


def retrieve(question, qid, business_id, pool, mode="template", k=2):
    """k pool entries ({id, business_id, question, ...}) of other businesses, least similar first."""
    cand = sorted((p for p in pool if p.get("business_id") != business_id), key=lambda p: p["id"])
    if len(cand) < k:
        raise ValueError(f"pool has only {len(cand)} examples outside {business_id}")
    if mode == "random":
        return random.Random(f"fewshot|{qid}").sample(cand, k)
    if mode != "template":
        raise ValueError(f"unknown fewshot mode {mode!r}")
    m = mask(question)
    ratio = {p["id"]: difflib.SequenceMatcher(None, m, mask(p["question"])).ratio() for p in cand}
    best = sorted(cand, key=lambda p: (-ratio[p["id"]], p["id"]))[:k]
    return best[::-1]
