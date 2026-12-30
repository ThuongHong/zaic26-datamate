"""Jobs in the repair-ticket cell Làm gì (README: several jobs in one cell): split into tasks, match a job name asked in a question.

Everything is learnt from the ledger itself: an abbreviation is the initials of a phrase written out elsewhere in it ("bd" = bảo dưỡng), a bare
brand ("castrol") belongs to the noun that every other task naming it also names ("nhớt castrol"). The only fixed knowledge is rulebook §6 Sửa xe,
row "Việc ghi trong ô Làm gì": plain `nhớt` is engine oil, not gear oil; plain `ruột` is a new tube, not patching.
"""
import re
from collections import Counter

from datamate.norm.canon import _plain

SPLIT = re.compile(r"\s*(?:\+|,|;|\bvà\b)\s*")
LIGHT = {"thay", "lam", "sua", "xe", "bo", "day", "cai", "ve", "sinh", "vs", "rua"}  # verbs / fillers that do not name the job
PLAIN_EXCLUDES = {"nhot": {"lap"}, "ruot": {"va"}}  # rulebook §6 Sửa xe: plain nhớt = engine oil (not láp), plain ruột = new tube (not vá)
ALIAS = (("hop", "so"), "lap")  # gearbox oil and láp oil are one job in the ledger; the rulebook names only láp


def _words(task: str) -> tuple:
    w, out, i = re.findall(r"\w+", _plain(task)), [], 0
    while i < len(w):
        hit = tuple(w[i:i + len(ALIAS[0])]) == ALIAS[0]
        out.append(ALIAS[1] if hit else w[i])
        i += len(ALIAS[0]) if hit else 1
    return tuple(out)


def _content(words) -> frozenset:
    return frozenset([w for w in words if w not in LIGHT] or [w for w in words if w != "xe"] or words)


class Jobs:
    def __init__(self, cells):
        """cells: job cells of paying tickets (warranty tickets repeat the job under "bảo hành" and would blur the families)."""
        self.tasks = {c: [_words(t) for t in SPLIT.split(c) if t.strip()] for c in set(cells.dropna().astype(str))}
        raw = {t for ts in self.tasks.values() for t in ts}
        wins = Counter()
        for t in raw:
            for n in (2, 3, 4):
                for i in range(len(t) - n + 1):
                    wins[("".join(w[0] for w in t[i:i + n]), t[i:i + n])] += 1
        self.abbr = {}
        for (ini, win), _ in sorted(wins.items(), key=lambda x: (-x[1], x[0][1])):
            self.abbr.setdefault(ini, win)
        self.exp = {t: self._expand(t) for t in raw}
        self.cont = {t: _content(e) for t, e in self.exp.items()}
        self.ext = {t: self._extend(t) for t in raw}

    def _expand(self, words) -> tuple:
        out = []
        for w in words:
            if re.search(r"[aeiouy]", w) or len(w) < 2:  # an abbreviation has no vowel: bd, vs, nsd, bdtq
                out.append(w)
                continue
            win = self.abbr.get(w) or next((self.abbr[i] for i in self.abbr if len(i) >= 2 and w.startswith(i) and 0 < len(w) - len(i) <= 2), None)
            out.extend(win or (w,))
        return tuple(out)

    def _extend(self, task) -> frozenset:
        c = self.cont[task]
        occ = [o for o in ([t for t in self.exp if w in self.exp[t] and t != task] for w in c) if o]
        if not occ or len(c) > 3:
            return c
        common = set.intersection(*[set(self.cont[t]) for o in occ for t in o]) - c
        return c | {n for n in common if any(self.cont[t] == {n} for t in self.exp)}

    def key(self, name: str) -> frozenset:
        want = _content(self._expand(_words(name)))
        if not any(want in (self.cont[t], self.ext[t]) for t in self.exp):
            raise ValueError(f"job {name!r} is not written in the ledger")
        return want

    def has(self, cell, want: frozenset) -> bool:
        return any(want <= e and not any(want == {n} and e & x for n, x in PLAIN_EXCLUDES.items())
                   for e in (self.ext[t] for t in self.tasks.get(str(cell), [])))
