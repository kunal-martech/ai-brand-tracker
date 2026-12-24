"""Model backends: a deterministic mock and the real Anthropic API."""
import hashlib
import os
import re

MAX_TOKENS = 2000

# USD per 1M tokens (input, output), standard API rates for prompts up to 100K tokens.
PRICES_SOURCE = "claude-api skill model table"
PRICES_AS_OF = "2026-11-03"
PRICES = {
    "claude-fable-5-2": (8.0, 40.0), "claude-mythos-5-2": (8.0, 40.0),
    "claude-fable-5-1": (10.0, 50.0), "claude-mythos-5-1": (10.0, 50.0),
    "claude-fable-5": (10.0, 50.0),
    "claude-opus-5-5": (4.0, 20.0), "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0), "claude-opus-4-7": (5.0, 25.0), "claude-opus-4-6": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0), "claude-sonnet-5": (2.0, 10.0), "claude-sonnet-4-6": (3.0, 15.0),
    "claude-haiku-5-5": (0.10, 0.50), "claude-haiku-4-5": (1.0, 5.0),
}
_DATE_SUFFIX = re.compile(r"[-@]\d{8}$")


def normalize_model(model):
    """Lower-case and strip a trailing date suffix (-YYYYMMDD or @YYYYMMDD)."""
    return _DATE_SUFFIX.sub("", str(model).strip().lower())


def price_for(model):
    """(input, output) USD per 1M tokens, or None when the model is not in the table."""
    return PRICES.get(normalize_model(model))


class SampleError(Exception):
    """One call failed or produced no usable answer. The run continues.

    kind is "truncated", "refused" or "other".
    """

    def __init__(self, message, kind="other"):
        Exception.__init__(self, message)
        self.kind = kind


class AuthError(Exception):
    """Credentials missing or rejected. The run stops."""


class SetupError(Exception):
    """The real backend cannot be set up (SDK missing)."""


_KEY_PATTERNS = [
    re.compile(r"(?<![A-Za-z0-9])sk-ant-[A-Za-z0-9_\-]+"),
    re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{16,}"),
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


def has_credentials(environ=None):
    """True when ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN is set and non-empty.

    A profile from `ant auth login` cannot be detected reliably, so it is not checked here.
    """
    env = os.environ if environ is None else environ
    return any((env.get(v) or "").strip() for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"))


def estimate_cost(model, questions, runs):
    """Return (calls, ceiling_usd, price_known).

    The ceiling assumes every call uses max_tokens. For a model not in the table it is None:
    the price is unknown, so there is no ceiling (no price is guessed).
    """
    calls = len(questions) * runs
    price = price_for(model)
    if price is None:
        return calls, None, False
    tokens_in = sum(len(q) // 3 + 30 for q in questions) * runs
    return calls, (tokens_in * price[0] + calls * MAX_TOKENS * price[1]) / 1e6, True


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
            if (status in (401, 403) or "could not resolve authentication method" in str(exc).lower()
                    or type(exc).__name__ in ("AuthenticationError", "PermissionDeniedError")):
                raise AuthError("authentication failed (HTTP %s): %s" % (status, redact(exc)))
            raise SampleError("API call failed: %s" % redact(exc)[:300])
        stop = getattr(resp, "stop_reason", None)
        if stop == "max_tokens":
            raise SampleError("truncated: stop_reason max_tokens (answer discarded)", "truncated")
        if stop == "refusal":
            raise SampleError("model refused (stop_reason refusal)", "refused")
        parts = [getattr(b, "text", "") for b in (getattr(resp, "content", None) or [])
                 if getattr(b, "type", None) == "text"]
        text = "".join(p for p in parts if isinstance(p, str))
        if not text.strip():
            raise SampleError("empty output")
        return text
