"""Mention, position, sentiment and citation detection."""
import re
import unicodedata

POSITIVE = frozenset("""best top leading great excellent popular reliable trusted recommended
recommend favorite favourite affordable quality outstanding premium loved beautiful stylish
convenient strong standout superb solid good well-reviewed praised""".split())
NEGATIVE = frozenset("""worst poor expensive overpriced unreliable avoid complaints complaint
weak disappointing limited slow lacking cheap mediocre bad delays delayed negative problems
issues inferior""".split())
NEGATORS = frozenset(["not", "no", "never", "isn't", "isnt", "wasn't", "n't", "hardly"])
WINDOW = 80
_WORD = re.compile(r"[a-z][a-z'\-]*")


_QUOTES = dict((ord(c), "'") for c in "\u2018\u2019\u201a\u201b\u2032\u02bc")
_QUOTES.update((ord(c), '"') for c in "\u201c\u201d\u201e\u201f\u2033")

# Scripts normally written without spaces between words: no word-boundary check at their edges.
_NOSPACE = ((0x0E00, 0x0EFF), (0x1000, 0x109F), (0x1780, 0x17FF), (0x3040, 0x30FF), (0x31F0, 0x31FF),
            (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF), (0xFF66, 0xFF9F),
            (0x20000, 0x2FA1F))


def normalize(text):
    """NFKC, straight quotes, single spaces. Applied to answers, names and aliases alike."""
    return " ".join(unicodedata.normalize("NFKC", str(text)).translate(_QUOTES).split())


def _nospace(ch):
    cp = ord(ch)
    return any(lo <= cp <= hi for lo, hi in _NOSPACE)


def _term_regex(term):
    pre = "" if _nospace(term[0]) else r"(?<!\w)"
    post = "" if _nospace(term[-1]) else r"(?!\w)"
    return pre + re.escape(term) + post


def name_pattern(terms, case_sensitive=False):
    """Word-boundary pattern for a set of names/aliases (case-insensitive unless asked).

    The boundary check is skipped on an edge written in a script without spaces (CJK, Thai, kana).
    """
    clean = sorted(set(normalize(t) for t in terms if t and normalize(t)), key=len, reverse=True)
    if not clean:
        return None
    return re.compile("|".join(_term_regex(t) for t in clean), 0 if case_sensitive else re.IGNORECASE)


def _terms(entity):
    return [entity["name"]] + list(entity.get("aliases", []))


def sentiment_score(text, start, end):
    """Rough lexicon score in a window around [start, end)."""
    lo = max(0, start - WINDOW)
    hi = min(len(text), end + WINDOW)
    words = _WORD.findall(text[lo:hi].lower().replace("’", "'"))
    score = 0
    for i, w in enumerate(words):
        sign = 1 if w in POSITIVE else -1 if w in NEGATIVE else 0
        if not sign:
            continue
        if any(p in NEGATORS or p.endswith("n't") for p in words[max(0, i - 2):i]):
            sign = -sign
        score += sign
    return score


def sentiment_label(score):
    return "positive" if score > 0 else "negative" if score < 0 else "neutral"


def domain_pattern(domain):
    d = normalize(domain or "").strip().lower()
    d = re.sub(r"^[a-z][a-z0-9+.-]*://", "", d)
    d = d.split("/")[0]
    if d.startswith("www."):
        d = d[4:]
    if not d:
        return None
    return re.compile(r"(?<![\w-])(?:www\.)?%s(?![\w-]|\.\w)" % re.escape(d), re.IGNORECASE)


def analyse_answer(text, brand, competitors):
    """Analyse one answer.

    Returns a dict: mentions {name: {position, count, sentiment, score}} for tracked brands,
    plus brand_* convenience fields and `cited`.
    """
    text = normalize(text)
    entities = [brand] + list(competitors)
    spans = []  # (start, end, entity index)
    for i, ent in enumerate(entities):
        pat = name_pattern(_terms(ent), bool(ent.get("case_sensitive")))
        if pat is not None:
            spans.extend((m.start(), m.end(), i) for m in pat.finditer(text))
    # A match inside a longer match of another entity ("Delta" in "Delta Air Lines") is dropped.
    kept = [m for m in spans
            if not any(o[2] != m[2] and o[0] <= m[0] and m[1] <= o[1] and o[1] - o[0] > m[1] - m[0]
                       for o in spans)]
    per = {}
    for start, end, i in kept:
        per.setdefault(i, []).append((start, end))
    found = []
    for i, ms in per.items():
        score = sum(sentiment_score(text, s0, e0) for s0, e0 in ms)
        found.append((min(s0 for s0, _ in ms), entities[i]["name"], len(ms), score))
    found.sort()
    mentions = {}
    for rank, (_, name, count, score) in enumerate(found, 1):
        mentions[name] = {"position": rank, "count": count,
                          "sentiment": sentiment_label(score), "score": score}
    dpat = domain_pattern(brand.get("domain"))
    cited = bool(dpat and dpat.search(text))
    b = mentions.get(brand["name"])
    return {
        "mentions": mentions,
        "brand_mentioned": b is not None,
        "brand_position": b["position"] if b else None,
        "brand_sentiment": b["sentiment"] if b else None,
        "cited": cited,
    }
