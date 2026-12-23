"""Mention, position, sentiment and citation detection."""
import re

POSITIVE = frozenset("""best top leading great excellent popular reliable trusted recommended
recommend favorite favourite affordable quality outstanding premium loved beautiful stylish
convenient strong standout superb solid good well-reviewed praised""".split())
NEGATIVE = frozenset("""worst poor expensive overpriced unreliable avoid complaints complaint
weak disappointing limited slow lacking cheap mediocre bad delays delayed negative problems
issues inferior""".split())
NEGATORS = frozenset(["not", "no", "never", "isn't", "isnt", "wasn't", "n't", "hardly"])
WINDOW = 80
_WORD = re.compile(r"[a-z][a-z'\-]*")


def name_pattern(terms):
    """Case-insensitive, word-boundary pattern for a set of names/aliases."""
    parts = [re.escape(t) for t in sorted(set(terms), key=len, reverse=True) if t]
    if not parts:
        return None
    return re.compile(r"(?<!\w)(?:%s)(?!\w)" % "|".join(parts), re.IGNORECASE)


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
    d = (domain or "").strip().lower()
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
    entities = [brand] + list(competitors)
    found = []
    for ent in entities:
        pat = name_pattern(_terms(ent))
        if pat is None:
            continue
        matches = list(pat.finditer(text))
        if matches:
            score = sum(sentiment_score(text, m.start(), m.end()) for m in matches)
            found.append((matches[0].start(), ent["name"], len(matches), score))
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
