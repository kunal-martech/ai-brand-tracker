import json
import os
import tempfile
from types import SimpleNamespace

from ai_brand_tracker.config import parse_config
from ai_brand_tracker.detect import analyse_answer
from ai_brand_tracker.metrics import compute_metrics

BRAND = {"name": "Hamper & Co", "aliases": ["HamperCo"], "domain": "hamperco.example"}
COMPS = [{"name": "GiftNest", "aliases": ["Gift Nest"], "domain": "giftnest.example"},
         {"name": "Box", "aliases": [], "domain": "box.example"},
         {"name": "BoxJoy", "aliases": [], "domain": "boxjoy.example"}]
CONFIG_DATA = {"brand": BRAND, "competitors": COMPS, "questions": ["best hampers?", "gift boxes?"],
               "runs_per_question": 6}


def config():
    return parse_config(json.loads(json.dumps(CONFIG_DATA)))


def make_run(mentioned, n=None, mode="mock", model="mock", ts="2026-01-01T00:00:00Z", question="q1"):
    """Run record with `mentioned` brand-mentioning answers out of n successful answers."""
    n = n if n is not None else mentioned
    samples = []
    for i in range(n):
        text = "Hamper & Co is fine." if i < mentioned else "Try GiftNest."
        samples.append({"question": question, "index": i, "ok": True, "text": text, "error": None,
                        "analysis": analyse_answer(text, BRAND, COMPS)})
    return {"timestamp": ts, "mode": mode, "model": model, "brand": BRAND, "competitors": COMPS,
            "questions": [question], "samples": samples,
            "metrics": compute_metrics(samples, BRAND["name"], [c["name"] for c in COMPS])}


def tmpdir(testcase):
    d = tempfile.TemporaryDirectory()
    testcase.addCleanup(d.cleanup)
    return d.name


def write_config(d, data=None):
    path = os.path.join(d, "config.json")
    with open(path, "w") as fh:
        json.dump(data or CONFIG_DATA, fh)
    return path


class FakeClient:
    """Stands in for anthropic.Anthropic(). `script` items are responses or exceptions."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        return item


def response(text="Hamper & Co is great.", stop="end_turn"):
    blocks = [SimpleNamespace(type="text", text=text)] if text is not None else []
    return SimpleNamespace(content=blocks, stop_reason=stop)
