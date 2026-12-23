"""Model backends: a deterministic mock and the real Anthropic API."""
import hashlib
import os
import re

MAX_TOKENS = 2000

# USD per 1M tokens (input, output). Snapshot of public list prices; verify before relying on it.
PRICES = {
    "claude-sonnet-5-5": (2.0, 10.0), "claude-sonnet-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0), "claude-opus-5": (5.0, 25.0),
    "claude-haiku-5-5": (0.10, 0.50), "claude-fable-5-2": (8.0, 40.0),
    "claude-fable-5-1": (10.0, 50.0), "claude-fable-5": (10.0, 50.0),
    "claude-sonnet-4-6": (3.0, 15.0), "claude-haiku-4-5": (1.0, 5.0),
}


class SampleError(Exception):
    """One call failed or produced no usable answer. The run continues."""


class AuthError(Exception):
    """Credentials missing or rejected. The run stops."""


class SetupError(Exception):
    """The real backend cannot be set up (SDK missing)."""


_KEY_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]+"),
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?i)((?:x-api-key|authorization)[\"']?\s*[:=]\s*[\"']?)(?:bearer\s+)?[A-Za-z0-9_.\-]{8,}"),
]


def redact(text):
    """Remove API keys from any string before it is stored or printed."""
    text = str(text)
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        val = os.environ.get(var)
        if val and len(val) >= 8:
            text = text.replace(val, "[REDACTED]")
    text = _KEY_PATTERNS[0].sub("[REDACTED]", text)
    text = _KEY_PATTERNS[1].sub("[REDACTED]", text)
    return _KEY_PATTERNS[2].sub(lambda m: m.group(1) + "[REDACTED]", text)


def estimate_cost(model, questions, runs):
    """Return (calls, ceiling_usd, price_known). Ceiling assumes every call uses max_tokens."""
    calls = len(questions) * runs
    known = model in PRICES
    pin, pout = PRICES[model] if known else max(PRICES.values())
    tokens_in = sum(len(q) // 3 + 30 for q in questions) * runs
    ceiling = (tokens_in * pin + calls * MAX_TOKENS * pout) / 1e6
    return calls, ceiling, known


def _u(*parts):
    h = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(h[:8], "big") / float(1 << 64)


class MockModel:
    """Deterministic fake model built from the config brands. Same inputs, same text."""
    label = "mock"
    is_mock = True

    def __init__(self, brand, competitors, seed=0):
        self.seed = seed
        self.entities = [brand] + list(competitors)

    def complete(self, question, index):
        picked = []
        for i, ent in enumerate(self.entities):
            p = 0.55 if i == 0 else max(0.25, 0.8 - 0.15 * (i - 1))
            if _u(self.seed, question, index, ent["name"], "in") < p:
                picked.append((_u(self.seed, question, index, ent["name"], "ord"), ent))
        picked.sort(key=lambda t: t[0])
        if not picked:
            return "(mock answer) There are many options. Compare reviews, prices and delivery times before choosing."
        lines = ["(mock answer) For \"%s\", here are some options:" % question]
        for n, (_, ent) in enumerate(picked, 1):
            tone = _u(self.seed, question, index, ent["name"], "tone")
            if tone < 0.4:
                s = "is a popular and reliable choice"
            elif tone < 0.85:
                s = "offers a range of options"
            else:
                s = "is often criticised as expensive"
            lines.append("%d. %s %s." % (n, ent["name"], s))
            if ent.get("domain") and _u(self.seed, question, index, ent["name"], "cite") < 0.35:
                lines.append("   Source: https://%s/" % ent["domain"])
        return "\n".join(lines)


class RealModel:
    """Anthropic Messages API. The SDK is imported only here."""
    label = "real"
    is_mock = False

    def __init__(self, model, client=None):
        self.model = model
        if client is None:
            try:
                import anthropic
            except ImportError:
                raise SetupError("real mode needs the anthropic SDK: pip install anthropic")
            try:
                client = anthropic.Anthropic()
            except Exception as exc:
                raise AuthError("could not create Anthropic client: %s" % redact(exc))
        self.client = client

    def complete(self, question, index):
        try:
            resp = self.client.messages.create(
                model=self.model, max_tokens=MAX_TOKENS,
                messages=[{"role": "user", "content": question}])
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            if status in (401, 403) or type(exc).__name__ in ("AuthenticationError", "PermissionDeniedError"):
                raise AuthError("authentication failed (HTTP %s): %s" % (status, redact(exc)))
            raise SampleError("API call failed: %s" % redact(exc)[:300])
        stop = getattr(resp, "stop_reason", None)
        if stop == "max_tokens":
            raise SampleError("truncated: stop_reason max_tokens (answer discarded)")
        if stop == "refusal":
            raise SampleError("model refused (stop_reason refusal)")
        parts = [getattr(b, "text", "") for b in (getattr(resp, "content", None) or [])
                 if getattr(b, "type", None) == "text"]
        text = "".join(p for p in parts if isinstance(p, str))
        if not text.strip():
            raise SampleError("empty output")
        return text
