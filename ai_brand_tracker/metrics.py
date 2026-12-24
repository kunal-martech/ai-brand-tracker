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
        "samples_truncated": sum(1 for s in samples if not s.get("ok") and s.get("error_kind") == "truncated"),
        "samples_refused": sum(1 for s in samples if not s.get("ok") and s.get("error_kind") == "refused"),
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


MIN_OK_FRACTION = 0.8
MIN_OK_SAMPLES = 10


def quality_issues(run):
    """Reasons a run is low quality (empty list = fine). Works on stored runs of any age."""
    m = run["metrics"]
    total, ok = m.get("samples_total", 0), m.get("samples_ok", 0)
    issues = []
    if run.get("incomplete"):
        issues.append("run is incomplete (%s)" % (run.get("incomplete_reason") or "stopped early"))
    if total and ok < MIN_OK_FRACTION * total:
        issues.append("only %d of %d calls succeeded (need at least %d%%)"
                      % (ok, total, int(MIN_OK_FRACTION * 100)))
    if ok < MIN_OK_SAMPLES:
        issues.append("only %d usable answers (need at least %d)" % (ok, MIN_OK_SAMPLES))
    return issues


def is_low_quality(run):
    return bool(quality_issues(run))


def p_value(k1, n1, k2, n2):
    """Two-sided two-proportion z-test (pooled). Assumes independent answers; informational only."""
    if n1 <= 0 or n2 <= 0:
        return None
    pooled = (k1 + k2) / float(n1 + n2)
    if pooled in (0.0, 1.0):
        return 1.0
    se = math.sqrt(pooled * (1 - pooled) * (1.0 / n1 + 1.0 / n2))
    z = (k2 / float(n2) - k1 / float(n1)) / se
    return math.erfc(abs(z) / math.sqrt(2))


def _fmt(x):
    return "n/a" if x is None else "%.1f%%" % (x * 100)


VERDICT_NOISE = "not distinguishable at this sample size"
RULE_TEXT = ("Rule: a change is called real only when the two 95% Wilson intervals do not overlap. "
             "That rule is conservative and can miss real changes. Answers to the same question are "
             "correlated, so the intervals are optimistic. The p-value is a two-proportion z-test, "
             "extra information only, and it also assumes independent answers.")


def _question_set(run):
    return sorted(set(q.strip().casefold() for q in run.get("questions") or []))


def diff_runs(prev, curr):
    """Compare two stored runs.

    Verdicts: "not comparable" (different brand, mode or question set), "insufficient data"
    (a run is low quality), "real change" (Wilson intervals do not overlap) or
    "not distinguishable at this sample size".
    """
    pm, cm = prev["metrics"], curr["metrics"]
    blockers = []
    if prev.get("mode") != curr.get("mode"):
        blockers.append("mode differs (%s vs %s)" % (prev.get("mode"), curr.get("mode")))
    pb, cb = (prev.get("brand") or {}).get("name"), (curr.get("brand") or {}).get("name")
    if pb != cb:
        blockers.append("brand differs (%s vs %s)" % (pb, cb))
    if _question_set(prev) != _question_set(curr):
        blockers.append("question set differs")
    notes = ["not comparable: " + b for b in blockers]
    if prev.get("model") != curr.get("model") and prev.get("mode") == curr.get("mode"):
        notes.append("model differs (%s vs %s): not a like-for-like comparison"
                     % (prev.get("model"), curr.get("model")))
    result = {"previous": prev.get("timestamp"), "current": curr.get("timestamp"), "notes": notes,
              "p_value": None, "rule": RULE_TEXT}
    low = quality_issues(prev) + quality_issues(curr)
    if blockers:
        result.update(verdict="not comparable", direction=None, delta=None)
    elif low or not pm["samples_ok"] or not cm["samples_ok"]:
        result.update(verdict="insufficient data", direction=None, delta=None)
        notes.extend("insufficient data: " + t for t in low)
    else:
        plo, phi = pm["mention_rate_ci95"]
        clo, chi = cm["mention_rate_ci95"]
        delta = cm["mention_rate"] - pm["mention_rate"]
        if clo > phi:
            verdict, direction = "real change", "up"
        elif chi < plo:
            verdict, direction = "real change", "down"
        else:
            verdict, direction = VERDICT_NOISE, ("up" if delta > 0 else "down" if delta < 0 else "flat")
        result.update(verdict=verdict, direction=direction, delta=delta,
                      p_value=p_value(pm["mentioned"], pm["samples_ok"], cm["mentioned"], cm["samples_ok"]))
    result["metrics"] = {}
    for key in ("mention_rate", "avg_first_position", "share_of_voice", "citation_rate"):
        a, b = pm.get(key), cm.get(key)
        result["metrics"][key] = {"previous": a, "current": b,
                                  "delta": (b - a) if a is not None and b is not None else None}
    return result


def verdict_text(d):
    m = d["metrics"]["mention_rate"]
    if d["verdict"] == "not comparable":
        return "Mention rate: not comparable (%s)." % "; ".join(
            n[len("not comparable: "):] for n in d["notes"] if n.startswith("not comparable: "))
    if d["verdict"] == "insufficient data":
        return "Mention rate: insufficient data (a run is low quality: too few or failed answers)."
    p = d.get("p_value")
    return "Mention rate %s -> %s (%+.1f points): %s%s%s." % (
        _fmt(m["previous"]), _fmt(m["current"]), d["delta"] * 100, d["verdict"],
        (", " + d["direction"]) if d["verdict"] == "real change" else "",
        (" (z-test p = %.3f, informational)" % p) if p is not None else "")
