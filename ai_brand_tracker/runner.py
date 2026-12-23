"""Run all questions N times against a model and build the run record."""
import datetime

from . import __version__
from .detect import analyse_answer
from .metrics import compute_metrics
from .models import AuthError, SampleError, redact

CAVEAT = ("API model answers are a proxy: they are not what consumer ChatGPT, Claude.ai, "
          "Perplexity or AI Overviews show users (those add web search, personalisation and location).")


def run_tracker(config, model, progress=None, now=None):
    brand, comps = config["brand"], config["competitors"]
    samples = []
    total = len(config["questions"]) * config["runs_per_question"]
    done = 0
    for q in config["questions"]:
        for i in range(config["runs_per_question"]):
            sample = {"question": q, "index": i}
            try:
                text = model.complete(q, i)
                sample.update(ok=True, text=text, error=None,
                              analysis=analyse_answer(text, brand, comps))
            except SampleError as exc:
                sample.update(ok=False, text="", error=redact(exc), analysis=None)
            except AuthError:
                raise
            samples.append(sample)
            done += 1
            if progress:
                progress(done, total)
    stamp = now or datetime.datetime.now(datetime.timezone.utc)
    return {
        "version": 1,
        "tool_version": __version__,
        "timestamp": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": "mock" if model.is_mock else "real",
        "model": "mock" if model.is_mock else model.model,
        "brand": brand,
        "competitors": comps,
        "questions": config["questions"],
        "runs_per_question": config["runs_per_question"],
        "caveat": CAVEAT,
        "samples": samples,
        "metrics": compute_metrics(samples, brand["name"], [c["name"] for c in comps]),
    }
