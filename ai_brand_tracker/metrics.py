"""Run metrics, Wilson interval, and run-to-run diff."""
import math


def wilson(k, n, z=1.96):
    """95% Wilson score interval for k successes in n trials."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def _rate(k, n):
    return k / n if n else None


def compute_metrics(samples, brand_name, competitor_names):
    """samples: list of dicts with ok, question, analysis (see runner)."""
    ok = [s for s in samples if s.get("ok")]
    n = len(ok)
    mentioned = [s for s in ok if s["analysis"]["brand_mentioned"]]
    k = len(mentioned)
    positions = [s["analysis"]["brand_position"] for s in mentioned]
    tracked = [brand_name] + list(competitor_names)
    presence = dict((name, sum(1 for s in ok if name in s["analysis"]["mentions"])) for name in tracked)
    total_presence = sum(presence.values())
    cited = sum(1 for s in ok if s["analysis"]["cited"])
    lo, hi = wilson(k, n)
    sentiments = {"positive": 0, "neutral": 0, "negative": 0}
    for s in mentioned:
        sentiments[s["analysis"]["brand_sentiment"]] += 1
    per_q = []
    seen = []
    for s in samples:
        if s["question"] not in seen:
            seen.append(s["question"])
    for q in seen:
        qs = [s for s in samples if s["question"] == q]
        qok = [s for s in qs if s.get("ok")]
        qm = [s for s in qok if s["analysis"]["brand_mentioned"]]
        qpos = [s["analysis"]["brand_position"] for s in qm]
        per_q.append({
            "question": q, "samples": len(qs), "ok": len(qok), "mentioned": len(qm),
            "mention_rate": _rate(len(qm), len(qok)),
            "avg_position": (sum(qpos) / len(qpos)) if qpos else None,
            "cited": sum(1 for s in qok if s["analysis"]["cited"]),
        })
    return {
        "samples_total": len(samples),
        "samples_ok": n,
        "samples_errored": len(samples) - n,
        "mentioned": k,
        "mention_rate": _rate(k, n),
        "mention_rate_ci95": [lo, hi],
        "avg_first_position": (sum(positions) / len(positions)) if positions else None,
        "share_of_voice": _rate(presence[brand_name], total_presence),
        "citation_rate": _rate(cited, n),
        "brand_sentiment_rough": sentiments,
        "answers_mentioning": presence,
        "per_question": per_q,
    }


def _fmt(x):
    return "n/a" if x is None else "%.1f%%" % (x * 100)


def diff_runs(prev, curr):
    """Compare two stored runs. Verdict is 'real' only if Wilson intervals do not overlap."""
    pm, cm = prev["metrics"], curr["metrics"]
    notes = []
    for key in ("mode", "model"):
        if prev.get(key) != curr.get(key):
            notes.append("%s differs (%s vs %s): not a like-for-like comparison"
                         % (key, prev.get(key), curr.get(key)))
    if prev.get("brand", {}).get("name") != curr.get("brand", {}).get("name"):
        notes.append("brand differs between runs")
    if prev.get("questions") != curr.get("questions"):
        notes.append("question list differs between runs")
    result = {"previous": prev.get("timestamp"), "current": curr.get("timestamp"), "notes": notes}
    if not pm["samples_ok"] or not cm["samples_ok"]:
        result.update(verdict="insufficient data", direction=None, delta=None)
    else:
        plo, phi = pm["mention_rate_ci95"]
        clo, chi = cm["mention_rate_ci95"]
        delta = cm["mention_rate"] - pm["mention_rate"]
        if clo > phi:
            verdict, direction = "real change", "up"
        elif chi < plo:
            verdict, direction = "real change", "down"
        else:
            verdict, direction = "within noise", ("up" if delta > 0 else "down" if delta < 0 else "flat")
        result.update(verdict=verdict, direction=direction, delta=delta)
    result["metrics"] = {}
    for key in ("mention_rate", "avg_first_position", "share_of_voice", "citation_rate"):
        a, b = pm.get(key), cm.get(key)
        result["metrics"][key] = {"previous": a, "current": b,
                                  "delta": (b - a) if a is not None and b is not None else None}
    return result


def verdict_text(d):
    m = d["metrics"]["mention_rate"]
    if d["verdict"] == "insufficient data":
        return "Mention rate: insufficient data (a run has no successful answers)."
    return "Mention rate %s -> %s (%+.1f points): %s%s." % (
        _fmt(m["previous"]), _fmt(m["current"]), d["delta"] * 100, d["verdict"],
        (", " + d["direction"]) if d["verdict"] == "real change" else "")
