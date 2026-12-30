"""Folding of Vietnamese question text for cue matching (not for names): lower case, no accents, and the keys that Telex or
VNI typing leaves behind when the input method is off ("soos" = số, "ddown" = đơn, "don79" = đơn, "nhieuef" = nhiều).

A token is changed only when it is not a Vietnamese syllable and removing typing keys makes it one, so English words,
item codes and abbreviations (order, zalo, th3, 4m3, nv001, hnay, trc) stay as written. Typing keys:
- VNI: digits 1-9 anywhere in a word that starts with a letter (VNI has no 0 key);
- Telex, inside the word: dd aa ee oo aw ow uw (đ â ê ô ă ơ ư);
- Telex typed after the word (free typing): tone keys s f r x j z, the hook key w, a repeated vowel a / e / o (circumflex),
  and d when the word starts with d (đ).
"""
import re
import unicodedata

_TOKEN = re.compile(r"[a-z0-9]+")
_SYLLABLE = re.compile(r"(?:ngh|ng|nh|ch|gh|gi|kh|ph|th|tr|qu|[bcdghklmnpqrstvx])?[aeiouy]{1,3}(?:ch|ng|nh|[cmnpt])?")


def plain(s: str) -> str:
    return unicodedata.normalize("NFKD", s.lower().replace("đ", "d")).encode("ascii", "ignore").decode()


def _syllable(w: str) -> bool:
    # a doubled vowel is the Telex circumflex key (tooi = tôi, leen = lên, khoong = không); xoong and boong are words
    return bool(_SYLLABLE.fullmatch(w)) and (w in {"xoong", "boong"} or not re.search(r"aa|ee|oo", w))


def _untyped(w: str) -> str:
    if _syllable(w) or len(w) < 3:
        return w
    if any(ch.isdigit() for ch in w):  # VNI
        if w[0].isalpha() and "0" not in w and _syllable(u := re.sub(r"\d", "", w)):
            return u
        return w
    u = re.sub(r"([aou])w", r"\1", re.sub(r"([aeo])\1", r"\1", w.replace("dd", "d")))
    while not _syllable(u) and len(u) > 2:  # keys typed after the word, last first
        last, rest = u[-1], u[:-1]
        if last in "sfrxjzw" or (last in "aeo" and last in rest) or (last == "d" and rest.startswith("d")):
            u = rest
        else:
            break
    return u if _syllable(u) else w


def fold(s: str) -> str:
    """plain(s) with Telex / VNI leftovers undone, for matching question cues."""
    return _TOKEN.sub(lambda m: _untyped(m.group(0)), plain(s))


# ---- restoring the accents typed as keys (the question the parser reads) ----------------------------------------------
_TONE = {"s": "́", "f": "̀", "r": "̉", "x": "̃", "j": "̣",
         "1": "́", "2": "̀", "3": "̉", "4": "̃", "5": "̣"}
_HAT, _HORN, _BREVE = {"a": "â", "e": "ê", "o": "ô"}, {"o": "ơ", "u": "ư"}, {"a": "ă"}
_SHAPED = set("âêôơưă")
_WORD = re.compile(r"[^\W_]+")


def _keys(w: str) -> tuple[str, set, str | None] | None:
    """(plain letters, shape keys, tone key) typed in token w (lower case), or None when w is not Telex / VNI residue."""
    u = _untyped(w)
    if u == w:
        return None
    shapes, tone = set(), None
    if any(ch.isdigit() for ch in w):  # VNI: 6 hat, 7 horn, 8 breve, 9 đ, 1-5 tones
        for d in re.findall(r"\d", w):
            if d in "12345":
                tone = d
            else:
                shapes.add({"6": "hat", "7": "horn", "8": "breve", "9": "dd"}[d])
        return u, shapes, tone
    if w.startswith("dd") or (w[0] == "d" and w[-1] == "d" and u[0] == "d" and not u.endswith("d")):
        shapes.add("dd")
    for v in "aeo":
        if v + v in w or (w.endswith(v) and not u.endswith(v) and v in u):
            shapes.add("hat")
    if "w" in w:
        shapes.add("breve" if re.search(r"aw", w) or (not re.search(r"[ou]w|w$", w.replace("aw", "")) and "a" in u) and "o" not in u and "u" not in u
                   else "horn")
    t = [ch for ch in w[len(u) // 2:] if ch in "sfrxj"]
    tone = t[-1] if t and u[-1:] not in t[-1:] else (w[-1] if w[-1] in "sfrxj" and not u.endswith(w[-1]) else None)
    return u, shapes, tone


def _compose(u: str, shapes: set, tone: str | None) -> str:
    chars = list(u)
    if "dd" in shapes and chars[0] == "d":
        chars[0] = "đ"
    start = 2 if u[:2] in {"qu", "gi"} and len(u) > 2 and u[2] in "aeiouy" else 0
    vow = [i for i, ch in enumerate(chars) if i >= start and ch in "aeiouy"]
    if "hat" in shapes:
        i = next((i for i in reversed(vow) if chars[i] in _HAT), None)
        if i is not None:
            chars[i] = _HAT[chars[i]]
    if "horn" in shapes:
        s = "".join(chars)
        if "uo" in s:
            i = s.index("uo")
            chars[i], chars[i + 1] = "ư", "ơ"
        else:
            i = next((i for i in vow if chars[i] in _HORN), None)
            if i is not None:
                chars[i] = _HORN[chars[i]]
    if "breve" in shapes:
        i = next((i for i in vow if chars[i] == "a"), None)
        if i is not None:
            chars[i] = "ă"
    if tone:
        vow = [i for i, ch in enumerate(chars) if i >= start and ch in "aeiouyâêôơưă"]
        final = bool(vow) and vow[-1] < len(chars) - 1
        shaped = [i for i in vow if chars[i] in _SHAPED]
        if shaped:
            i = shaped[-1]
        elif len(vow) == 1 or final:
            i = vow[-1] if final else vow[0]
        elif len(vow) == 3:
            i = vow[1]
        else:
            i = vow[0]
        if vow:
            chars[i] = unicodedata.normalize("NFC", chars[i] + _TONE[tone])
    return "".join(chars)


def restore(s: str, keep=frozenset()) -> str:
    """s with Telex / VNI typing residue written as accented Vietnamese ("thangs" -> "tháng", "dduwowcj" -> "được",
    "cua73" -> "cửa"); every other word is kept as written. A word changes only where fold() undoes typing keys, only
    when the accented result folds back to the same syllable, and never when it is in `keep` (lower-case words of the
    business's own data: "Gas", "Max", "Power", "cheese" in item names stay)."""
    def word(m):
        w = m.group(0)
        if w.lower() != plain(w) or w.lower() in keep:  # already typed with accents, or a word the data writes
            return w
        k = _keys(w.lower())
        if k is None:
            return w
        out = _compose(*k)
        if plain(out) != k[0] or out == k[0]:
            return w
        return out.capitalize() if w[0].isupper() else out
    return FINAL_VAY.sub("vậy", _WORD.sub(word, s))


# "vay" typed without accents (or chat "z") at the very end of a question (before an address word: shop, ad, ạ ...) is
# the particle "vậy", not a loan or a name: "dthu ... dc bao nhieu vay", "duoc bao nhieu tien vay shop", "bnhiu ... z"
# (train: 21 of 21 question-final "vay").
FINAL_VAY = re.compile(r"\b(?:vay|z)(?=(?:\s+(?:shop|sop|ad|a|ạ|nhi|nhỉ|nhe|ha|ban|bạn|em|chi|chị|anh|z))?\s*[?.!]*\s*$)", re.IGNORECASE)
