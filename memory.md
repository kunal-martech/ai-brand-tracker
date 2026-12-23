# Project memory: ai-brand-tracker

## Knowledge base
- Package `ai_brand_tracker`, run with `python3 -m ai_brand_tracker`. Stdlib only; `anthropic` loaded lazily in real mode.
- Spec decisions: Wilson 95% interval on mention rate; a change is "real" only if intervals do not overlap.
- Real mode was never run (no key); tested with a fake client only. Mock sample in `samples/sample-report`.
- Tests: `python3 -m unittest discover -s tests -t .` (works on 3.9 and 3.14).
- Price table in `models.py` is a snapshot (cached 2026-11-03).

## Build log
- 2026-12-23: Built package, 96 offline tests, docs, mock sample (2 runs). Initial commit.
