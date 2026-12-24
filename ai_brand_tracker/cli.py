"""Command line interface."""
import argparse
import os
import sys

from . import __version__
from .config import ConfigError, load_config
from .history import atomic_write_text, check_writable, load_runs, save_fallback, save_run
from .metrics import RULE_TEXT, diff_runs, quality_issues, verdict_text
from .models import (AuthError, MAX_TOKENS, MockModel, PRICES_AS_OF, PRICES_SOURCE, RealModel,
                     SetupError, estimate_cost, has_credentials, redact)
from .reports import mode_label, render_csv, render_html, render_markdown
from .runner import run_tracker

EXIT_OK, EXIT_LOW_QUALITY, EXIT_BAD_INPUT, EXIT_FAILED = 0, 1, 2, 3

NO_CREDENTIALS = ("no Anthropic credentials found. Set ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN "
                  "and run again. (A profile from `ant auth login` is not detected by this check; "
                  "if you use one, add --skip-auth-check.)")


def _err(msg):
    print("error: " + redact(msg), file=sys.stderr)


def _write_reports(runs, diff, out_dir, stem):
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for ext, text in (("md", render_markdown(runs, diff)), ("csv", render_csv(runs[-1])),
                      ("html", render_html(runs, diff))):
        path = os.path.join(out_dir, "%s.%s" % (stem, ext))
        atomic_write_text(path, text)
        paths.append(path)
    return paths


def _confirm(calls, ceiling, known, model, assume_yes):
    """Return True (go), False (declined) or None (no input available)."""
    print("Real mode: %d API calls to %s (max_tokens %d each)." % (calls, model, MAX_TOKENS))
    if known:
        print("Estimated cost ceiling: up to $%.2f (prices: %s, as of %s; check current prices)"
              % (ceiling, PRICES_SOURCE, PRICES_AS_OF))
    else:
        print("Estimated cost ceiling: unknown price, no ceiling (model not in the price table).")
    if assume_yes:
        print("--yes given: continuing without prompt.")
        return True
    try:
        answer = input("Continue? [y/N] ")
    except EOFError:
        return None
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
    for label, directory in (("history", args.history_dir), ("reports", args.reports_dir)):
        try:
            check_writable(directory)
        except OSError as exc:
            _err("%s directory %s is not writable: %s. Nothing was run." % (
                label, directory, exc.strerror or exc))
            return EXIT_BAD_INPUT
    if args.mock:
        model = MockModel(config["brand"], config["competitors"], seed=args.mock_seed)
    else:
        if not args.skip_auth_check and not has_credentials():
            _err(NO_CREDENTIALS)
            return EXIT_FAILED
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
        go = _confirm(calls, ceiling, known, config["model"], args.yes)
        if go is None:
            _err("no input available for the confirmation prompt; pass --yes to run unattended. "
                 "No API calls were made.")
            return EXIT_BAD_INPUT
        if not go:
            print("Aborted. No API calls were made.")
            return EXIT_OK
    label = "MOCK" if args.mock else "REAL"
    print("[%s] running %d questions x %d runs" % (label, len(config["questions"]),
                                                   config["runs_per_question"]))
    run = run_tracker(config, model, progress=_progress)
    if run["incomplete"]:
        _err("run stopped early: " + run["incomplete_reason"])
    if run["metrics"]["samples_ok"] == 0:
        first = next((s["error"] for s in run["samples"] if s["error"]), "none")
        _err("no successful answers out of %d calls (first error: %s). Nothing saved."
             % (len(run["samples"]), first))
        return EXIT_FAILED
    issues = quality_issues(run)
    run["low_quality"] = bool(issues)
    run["quality_issues"] = issues
    try:
        path = save_run(args.history_dir, run)
    except OSError as exc:
        _err("could not save to history %s: %s" % (args.history_dir, exc.strerror or exc))
        try:
            fallback = save_fallback(run)
        except OSError as exc2:
            _err("fallback save failed too: %s. The run is lost." % (exc2.strerror or exc2))
            return EXIT_FAILED
        _print_summary(run, None)
        print("Run saved to fallback file instead: " + fallback, file=sys.stderr)
        print("Copy it into %s to keep it in your history." % args.history_dir, file=sys.stderr)
        return EXIT_FAILED
    runs = load_runs(args.history_dir)
    diff = diff_runs(runs[-2], runs[-1]) if len(runs) > 1 else None
    stem = os.path.splitext(os.path.basename(path))[0]
    paths = []
    try:
        paths = _write_reports(runs, diff, args.reports_dir, stem)
    except OSError as exc:
        _err("could not write reports: %s (the run itself is saved)" % (exc.strerror or exc))
    _print_summary(run, diff)
    print("Saved run: " + path)
    for p in paths:
        print("Report: " + p)
    if run["incomplete"]:
        print("Partial run saved and flagged incomplete.", file=sys.stderr)
        return EXIT_FAILED
    if issues:
        for t in issues:
            print("warning: LOW QUALITY RUN: " + t, file=sys.stderr)
        return EXIT_LOW_QUALITY
    return EXIT_OK


def _print_summary(run, diff):
    m = run["metrics"]
    print("[%s] %s | model %s" % (mode_label(run), run["brand"]["name"], run["model"]))
    if run["mode"] == "mock":
        print("MOCK DATA: fake model output, not a real measurement.")
    print("Answers: %d of %d used; %d errored (%d truncated, %d refused)" % (
        m["samples_ok"], m["samples_total"], m["samples_errored"],
        m.get("samples_truncated", 0), m.get("samples_refused", 0)))
    if run.get("low_quality") or run.get("incomplete"):
        print("LOW QUALITY RUN: " + "; ".join(run.get("quality_issues") or quality_issues(run)))
    print("Mention rate: %.1f%% (%d of %d answers)" % ((m["mention_rate"] or 0) * 100, m["mentioned"],
                                                       m["samples_ok"]))
    if diff:
        print(verdict_text(diff))


def _p1(x):
    return "n/a" if x is None else "%.1f%%" % (x * 100)


def _p2(x):
    return "n/a" if x is None else "%.2f" % x


def cmd_diff(args):
    runs = load_runs(args.history_dir)
    if len(runs) < 2:
        _err("need at least 2 runs in %s (found %d)" % (args.history_dir, len(runs)))
        return EXIT_BAD_INPUT
    d = diff_runs(runs[-2], runs[-1])
    print("[%s] comparing %s -> %s" % (mode_label(runs[-1]), d["previous"], d["current"]))
    print(verdict_text(d))
    for key, v in d["metrics"].items():
        f = _p2 if key == "avg_first_position" else _p1
        print("  %s: %s -> %s" % (key, f(v["previous"]), f(v["current"])))
    for note in d["notes"]:
        print("note: " + note)
    print(RULE_TEXT)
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
    r.add_argument("--skip-auth-check", action="store_true",
                   help="real mode: do not require ANTHROPIC_API_KEY/ANTHROPIC_AUTH_TOKEN "
                        "(for `ant auth login` profiles)")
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
