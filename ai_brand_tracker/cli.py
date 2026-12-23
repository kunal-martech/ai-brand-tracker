"""Command line interface."""
import argparse
import os
import sys

from . import __version__
from .config import ConfigError, load_config
from .history import load_runs, save_run
from .metrics import diff_runs, verdict_text
from .models import (AuthError, MAX_TOKENS, MockModel, RealModel, SetupError, estimate_cost,
                     redact)
from .reports import mode_label, render_csv, render_html, render_markdown
from .runner import run_tracker

EXIT_OK, EXIT_BAD_INPUT, EXIT_FAILED = 0, 2, 3


def _err(msg):
    print("error: " + redact(msg), file=sys.stderr)


def _write_reports(runs, diff, out_dir, stem):
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for ext, text in (("md", render_markdown(runs, diff)), ("csv", render_csv(runs[-1])),
                      ("html", render_html(runs, diff))):
        path = os.path.join(out_dir, "%s.%s" % (stem, ext))
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        paths.append(path)
    return paths


def _confirm(calls, ceiling, known, model, assume_yes):
    print("Real mode: %d API calls to %s (max_tokens %d each)." % (calls, model, MAX_TOKENS))
    print("Estimated cost ceiling: up to $%.2f%s" % (
        ceiling, "" if known else " (model not in price table; highest known price assumed)"))
    if assume_yes:
        print("--yes given: continuing without prompt.")
        return True
    try:
        answer = input("Continue? [y/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in ("y", "yes")


def _progress(done, total):
    if done == total or done % 10 == 0:
        print("  %d/%d answers" % (done, total), file=sys.stderr)


def cmd_run(args):
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        _err(exc)
        return EXIT_BAD_INPUT
    if args.mock:
        model = MockModel(config["brand"], config["competitors"], seed=args.mock_seed)
    else:
        try:
            model = RealModel(config["model"])
        except SetupError as exc:
            _err(exc)
            return EXIT_BAD_INPUT
        except AuthError as exc:
            _err(exc)
            return EXIT_FAILED
        calls, ceiling, known = estimate_cost(config["model"], config["questions"],
                                              config["runs_per_question"])
        if not _confirm(calls, ceiling, known, config["model"], args.yes):
            print("Aborted. No API calls were made.")
            return EXIT_OK
    label = "MOCK" if args.mock else "REAL"
    print("[%s] running %d questions x %d runs" % (label, len(config["questions"]),
                                                   config["runs_per_question"]))
    try:
        run = run_tracker(config, model, progress=_progress)
    except AuthError as exc:
        _err(exc)
        print("Run aborted; nothing saved.", file=sys.stderr)
        return EXIT_FAILED
    if run["metrics"]["samples_ok"] == 0:
        first = next((s["error"] for s in run["samples"] if s["error"]), "unknown")
        _err("all %d calls failed (first error: %s). Nothing saved." % (len(run["samples"]), first))
        return EXIT_FAILED
    path = save_run(args.history_dir, run)
    runs = load_runs(args.history_dir)
    diff = diff_runs(runs[-2], runs[-1]) if len(runs) > 1 else None
    stem = os.path.splitext(os.path.basename(path))[0]
    paths = _write_reports(runs, diff, args.reports_dir, stem)
    _print_summary(run, diff)
    print("Saved run: " + path)
    for p in paths:
        print("Report: " + p)
    if run["metrics"]["samples_errored"]:
        print("warning: %d of %d samples errored and were excluded"
              % (run["metrics"]["samples_errored"], run["metrics"]["samples_total"]), file=sys.stderr)
    return EXIT_OK


def _print_summary(run, diff):
    m = run["metrics"]
    print("[%s] %s | model %s" % (mode_label(run), run["brand"]["name"], run["model"]))
    if run["mode"] == "mock":
        print("MOCK DATA: fake model output, not a real measurement.")
    print("Mention rate: %.1f%% (%d of %d answers)" % ((m["mention_rate"] or 0) * 100, m["mentioned"],
                                                       m["samples_ok"]))
    if diff:
        print(verdict_text(diff))


def cmd_diff(args):
    runs = load_runs(args.history_dir)
    if len(runs) < 2:
        _err("need at least 2 runs in %s (found %d)" % (args.history_dir, len(runs)))
        return EXIT_BAD_INPUT
    d = diff_runs(runs[-2], runs[-1])
    print("[%s] comparing %s -> %s" % (mode_label(runs[-1]), d["previous"], d["current"]))
    print(verdict_text(d))
    for key, v in d["metrics"].items():
        print("  %s: %s -> %s" % (key, v["previous"], v["current"]))
    for note in d["notes"]:
        print("note: " + note)
    return EXIT_OK


def cmd_report(args):
    runs = load_runs(args.history_dir)
    if not runs:
        _err("no runs found in %s" % args.history_dir)
        return EXIT_BAD_INPUT
    diff = diff_runs(runs[-2], runs[-1]) if len(runs) > 1 else None
    stem = os.path.splitext(runs[-1]["_file"])[0]
    for p in _write_reports(runs, diff, args.reports_dir, stem):
        print("Report: " + p)
    return EXIT_OK


def build_parser():
    p = argparse.ArgumentParser(prog="ai_brand_tracker",
                                description="Track how an AI model talks about a brand over time.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp):
        sp.add_argument("--history-dir", default="history")
        sp.add_argument("--reports-dir", default="reports")

    r = sub.add_parser("run", help="ask the model every question N times and save a run")
    r.add_argument("--config", required=True)
    r.add_argument("--mock", action="store_true", help="use the deterministic fake model")
    r.add_argument("--mock-seed", type=int, default=0)
    r.add_argument("--yes", action="store_true", help="skip the real-mode cost prompt")
    common(r)
    r.set_defaults(func=cmd_run)
    d = sub.add_parser("diff", help="compare the last two runs")
    d.add_argument("--history-dir", default="history")
    d.set_defaults(func=cmd_diff)
    rp = sub.add_parser("report", help="rebuild reports from saved history")
    common(rp)
    rp.set_defaults(func=cmd_report)
    return p


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return EXIT_BAD_INPUT if exc.code not in (0, None) else EXIT_OK
    try:
        return args.func(args)
    except KeyboardInterrupt:
        _err("interrupted")
        return EXIT_FAILED
