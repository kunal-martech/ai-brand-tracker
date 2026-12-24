"""Regression tests for the QA findings (H1-H3, M1-M9, L1-L10)."""
import contextlib
import io
import json
import os
import unittest
from unittest import mock

from ai_brand_tracker import cli
from ai_brand_tracker.config import ConfigError, load_config, parse_config
from ai_brand_tracker.detect import analyse_answer
from ai_brand_tracker.history import atomic_write_text, load_runs, save_run
from ai_brand_tracker.metrics import diff_runs, p_value, verdict_text
from ai_brand_tracker.models import (AuthError, PRICES, PRICES_AS_OF, PRICES_SOURCE, RealModel,
                                     estimate_cost, has_credentials, normalize_model, redact)
from ai_brand_tracker.reports import LIMITS, render_html, render_markdown
from ai_brand_tracker.runner import run_tracker
from tests.helpers import (BRAND, COMPS, CONFIG_DATA, FakeClient, config, make_run, response, tmpdir,
                           write_config)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def ent(name, aliases=(), **kw):
    d = {"name": name, "aliases": list(aliases), "domain": ""}
    d.update(kw)
    return d


def mentions(text, brand, comps=()):
    return analyse_answer(text, brand, list(comps))["mentions"]


def cfg_with(**kw):
    d = json.loads(json.dumps(CONFIG_DATA))
    d.update(kw)
    return d


class HistoryValidationTests(unittest.TestCase):  # H1, L2
    def test_non_run_json_skipped_with_warning(self):
        d = tmpdir(self)
        save_run(d, make_run(5, 10), stamp="20260101T000000Z")
        for i, body in enumerate(["[]", "null", "42", '{"metrics": {}}',
                                  '{"metrics": {}, "samples": [], "timestamp": 5}',
                                  '{"metrics": [], "samples": [], "timestamp": "t"}']):
            with open(os.path.join(d, "2026010%dT000000Z.json" % (i + 2)), "w") as fh:
                fh.write(body)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            runs = load_runs(d)
        self.assertEqual(len(runs), 1)
        self.assertEqual(err.getvalue().count("warning: skipping"), 6)

    def test_corrupt_file_warns(self):
        d = tmpdir(self)
        with open(os.path.join(d, "20260101T000000Z.json"), "w") as fh:
            fh.write("{broken")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(load_runs(d), [])
        self.assertIn("skipping 20260101T000000Z.json", err.getvalue())

    def test_diff_command_survives_junk_file(self):
        d = tmpdir(self)
        save_run(d, make_run(5, 10), stamp="20260101T000000Z")
        save_run(d, make_run(5, 10), stamp="20260102T000000Z")
        with open(os.path.join(d, "20260103T000000Z.json"), "w") as fh:
            fh.write("[]")
        self.assertEqual(run_cli("diff", "--history-dir", d)[0], 0)

    def test_atomic_save_leaves_no_temp_files(self):
        d = tmpdir(self)
        save_run(d, make_run(5, 10), stamp="20260101T000000Z")
        self.assertEqual(os.listdir(d), ["20260101T000000Z.json"])

    def test_failed_replace_keeps_old_file_and_no_temp(self):
        d = tmpdir(self)
        path = os.path.join(d, "f.txt")
        atomic_write_text(path, "old")
        with mock.patch("os.replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                atomic_write_text(path, "new")
        with open(path) as fh:
            self.assertEqual(fh.read(), "old")
        self.assertEqual(os.listdir(d), ["f.txt"])


class WritableAndFallbackTests(unittest.TestCase):  # H2
    def setUp(self):
        self.d = tmpdir(self)
        self.cfg = write_config(self.d)

    def test_unwritable_history_dir_stops_before_any_call_or_prompt(self):
        blocker = os.path.join(self.d, "afile")
        with open(blocker, "w") as fh:
            fh.write("x")
        client = FakeClient([response()])
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k" * 12}), \
                mock.patch.object(cli, "RealModel", lambda m: RealModel(m, client=client)), \
                mock.patch("builtins.input", side_effect=AssertionError("prompted")):
            code, out, err = run_cli("run", "--config", self.cfg, "--history-dir",
                                     os.path.join(blocker, "h"), "--reports-dir", self.d)
        self.assertEqual(code, 2)
        self.assertEqual(client.calls, [])
        self.assertNotIn("Continue?", out)
        self.assertIn("not writable", err)

    def test_save_failure_dumps_fallback_in_cwd(self):
        cwd = os.getcwd()
        os.chdir(self.d)
        self.addCleanup(os.chdir, cwd)
        with mock.patch.object(cli, "save_run", side_effect=OSError("disk full")):
            code, _, err = run_cli("run", "--config", self.cfg, "--mock", "--history-dir",
                                   os.path.join(self.d, "h"), "--reports-dir", os.path.join(self.d, "r"))
        self.assertEqual(code, 3)
        files = [f for f in os.listdir(self.d) if f.startswith("ai-brand-tracker-run-")]
        self.assertEqual(len(files), 1)
        self.assertIn(files[0], err)
        with open(os.path.join(self.d, files[0])) as fh:
            self.assertIn("metrics", json.load(fh))


class LowQualityTests(unittest.TestCase):  # H3
    def test_few_samples_low_quality_exit_1_and_saved_flagged(self):
        d = tmpdir(self)
        cfgp = write_config(d, cfg_with(runs_per_question=2))  # 4 samples < 10
        h = os.path.join(d, "h")
        code, out, err = run_cli("run", "--config", cfgp, "--mock", "--history-dir", h,
                                 "--reports-dir", os.path.join(d, "r"))
        self.assertEqual(code, 1)
        self.assertIn("LOW QUALITY", out + err)
        self.assertTrue(load_runs(h)[0]["low_quality"])

    def test_enough_samples_exit_0(self):
        d = tmpdir(self)
        code, _, _ = run_cli("run", "--config", write_config(d), "--mock",
                             "--history-dir", os.path.join(d, "h"), "--reports-dir", os.path.join(d, "r"))
        self.assertEqual(code, 0)

    def test_below_80_percent_ok_is_low_quality_and_counts_reported(self):
        d = tmpdir(self)
        h = os.path.join(d, "h")
        items = ([response("Hamper & Co is great.")] * 6 + [response("x", "max_tokens")] * 3
                 + [response("x", "refusal")] * 2 + [RuntimeError("blip")])
        client = FakeClient(items)
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k" * 12}), \
                mock.patch.object(cli, "RealModel", lambda m: RealModel(m, client=client)):
            code, out, _ = run_cli("run", "--config", write_config(d), "--yes", "--history-dir", h,
                                   "--reports-dir", os.path.join(d, "r"))
        self.assertEqual(code, 1)
        self.assertIn("3 truncated, 2 refused", out)
        m = load_runs(h)[0]["metrics"]
        self.assertEqual((m["samples_truncated"], m["samples_refused"]), (3, 2))

    def test_diff_with_low_quality_run_is_insufficient_data(self):
        low = make_run(4, 8)  # n < 10
        d = diff_runs(make_run(5, 20), low)
        self.assertEqual(d["verdict"], "insufficient data")
        self.assertIn("insufficient data", verdict_text(d))

    def test_error_rate_makes_low_quality(self):
        run = make_run(5, 20)
        run["metrics"]["samples_total"] = 30  # 20 of 30 ok = 67%
        self.assertEqual(diff_runs(make_run(5, 20), run)["verdict"], "insufficient data")

    def test_report_shows_banner_and_counts(self):
        md = render_markdown([make_run(2, 4)])
        self.assertIn("LOW QUALITY RUN", md)
        self.assertIn("truncated", md)
        self.assertIn("LOW QUALITY RUN", render_html([make_run(2, 4)]))


class MatchingTests(unittest.TestCase):  # M1, M2, M4, L5
    def test_cjk_term_matches_without_word_boundary(self):
        self.assertIn("苹果", mentions("我喜欢苹果手机", ent("苹果")))
        self.assertIn("ブランド", mentions("このブランドは人気です", ent("ブランド")))
        self.assertIn("ไทย", mentions("ฉันชอบไทยมาก", ent("ไทย")))

    def test_ascii_boundary_still_applies_next_to_cjk(self):
        self.assertNotIn("Box", mentions("Boxes are nice", ent("Box")))
        self.assertIn("Box", mentions("我喜欢 Box 品牌", ent("Box")))

    def test_longer_match_from_other_entity_wins(self):
        out = mentions("Delta Air Lines is big.", ent("Delta"), [ent("Delta Air Lines")])
        self.assertNotIn("Delta", out)
        self.assertIn("Delta Air Lines", out)

    def test_short_name_still_counted_outside_longer_match(self):
        out = mentions("Delta Air Lines and Delta both fly.", ent("Delta"), [ent("Delta Air Lines")])
        self.assertEqual(out["Delta"]["count"], 1)
        self.assertEqual(out["Delta Air Lines"]["count"], 1)

    def test_case_sensitive_option(self):
        brand = ent("Apple", case_sensitive=True)
        self.assertNotIn("Apple", mentions("an apple a day", brand))
        self.assertIn("Apple", mentions("Apple makes phones", brand))
        self.assertIn("Apple", mentions("an apple a day", ent("Apple")))

    def test_case_sensitive_must_be_bool(self):
        with self.assertRaises(ConfigError):
            parse_config(cfg_with(brand=dict(BRAND, case_sensitive="yes")))
        self.assertTrue(parse_config(cfg_with(brand=dict(BRAND, case_sensitive=True)))["brand"]["case_sensitive"])

    def test_curly_quotes_nfkc_and_whitespace(self):
        self.assertIn("Domino's", mentions("I like Domino’s pizza", ent("Domino's")))
        self.assertIn("Domino’s", mentions("I like Domino's pizza", ent("Domino’s")))
        self.assertIn("GiftNest", mentions("ＧｉｆｔNest is fine", ent("GiftNest")))
        self.assertIn("Gift Nest", mentions("try Gift \n  Nest today", ent("Gift Nest")))
        self.assertIn("Gift Nest", mentions("try Gift Nest today", ent("Gift Nest")))


class ConfigRuleTests(unittest.TestCase):  # M3, M8, L6
    def test_alias_equal_to_other_name_rejected_case_insensitively(self):
        with self.assertRaises(ConfigError):
            parse_config(cfg_with(brand=dict(BRAND, aliases=["GIFTNEST"])))

    def test_alias_shared_between_competitors_rejected(self):
        comps = [ent("A", ["Same"]), ent("B", ["same"])]
        with self.assertRaises(ConfigError):
            parse_config(cfg_with(competitors=comps))

    def test_alias_equal_to_own_name_rejected(self):
        with self.assertRaises(ConfigError):
            parse_config(cfg_with(brand=dict(BRAND, aliases=["hamper & co"])))

    def test_bom_config_loads(self):
        d = tmpdir(self)
        p = os.path.join(d, "bom.json")
        with open(p, "wb") as fh:
            fh.write(b"\xef\xbb\xbf" + json.dumps(CONFIG_DATA).encode("utf-8"))
        self.assertEqual(load_config(p)["brand"]["name"], "Hamper & Co")

    def test_duplicate_questions_rejected(self):
        with self.assertRaises(ConfigError):
            parse_config(cfg_with(questions=["Best hampers?", "  best   hampers? "]))


class VerdictWordingTests(unittest.TestCase):  # M5, M6, L7
    def test_noise_wording_and_p_value(self):
        d = diff_runs(make_run(10, 20), make_run(12, 20))
        self.assertEqual(d["verdict"], "not distinguishable at this sample size")
        self.assertTrue(0 < d["p_value"] <= 1)
        self.assertIn("p =", verdict_text(d))

    def test_p_value_known_values(self):
        self.assertAlmostEqual(p_value(10, 20, 10, 20), 1.0)
        self.assertAlmostEqual(p_value(0, 20, 0, 20), 1.0)
        self.assertAlmostEqual(p_value(10, 50, 25, 50), 0.00166, places=5)
        self.assertIsNone(p_value(1, 0, 1, 5))

    def test_caveats_in_report_limits_and_readme(self):
        text = " ".join(LIMITS)
        self.assertIn("correlated", text)
        self.assertIn("conservative", text)
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            readme = fh.read()
        for needle in ("correlated", "conservative", "common words", "case_sensitive"):
            self.assertIn(needle, readme)

    def test_not_comparable_cases(self):
        a = make_run(10, 20)
        other_brand = make_run(10, 20)
        other_brand["brand"] = dict(BRAND, name="Other")
        other_mode = make_run(10, 20, mode="real", model="m")
        other_q = make_run(10, 20, question="different?")
        for b in (other_brand, other_mode, other_q):
            d = diff_runs(a, b)
            self.assertEqual(d["verdict"], "not comparable")
            self.assertIn("not comparable", verdict_text(d))

    def test_same_question_set_in_different_order_is_comparable(self):
        a, b = make_run(10, 20), make_run(10, 20)
        a["questions"], b["questions"] = ["x", "y"], ["Y", "x"]
        self.assertNotEqual(diff_runs(a, b)["verdict"], "not comparable")

    def test_html_chart_lists_only_same_brand_runs(self):
        other = make_run(10, 20)
        other["brand"] = dict(BRAND, name="Other Brand")
        html = render_html([other, make_run(10, 20), make_run(11, 20)])
        data = json.loads(html.split('id="data">')[1].split("</script>")[0])
        self.assertEqual(len(data["series"]), 2)
        self.assertEqual(len(data["runs"]), 2)

    def test_diff_command_prints_one_decimal_and_rule(self):
        d = tmpdir(self)
        h = os.path.join(d, "h")
        for seed in ("1", "2"):
            run_cli("run", "--config", write_config(d), "--mock", "--mock-seed", seed,
                    "--history-dir", h, "--reports-dir", os.path.join(d, "r"))
        _, out, _ = run_cli("diff", "--history-dir", h)
        self.assertIn("Rule:", out)
        self.assertRegex(out, r"mention_rate: \d+\.\d% -> \d+\.\d%")
        self.assertNotRegex(out, r"\d\.\d{4,}")


class CredentialTests(unittest.TestCase):  # M7, L10
    def setUp(self):
        self.d = tmpdir(self)
        self.cfg = write_config(self.d)

    def test_has_credentials(self):
        self.assertFalse(has_credentials({}))
        self.assertFalse(has_credentials({"ANTHROPIC_API_KEY": "  "}))
        self.assertTrue(has_credentials({"ANTHROPIC_AUTH_TOKEN": "tok"}))

    def test_missing_credentials_exit_3_before_prompt(self):
        client = FakeClient([response()])
        env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(cli, "RealModel", lambda m: RealModel(m, client=client)), \
                mock.patch("builtins.input", side_effect=AssertionError("prompted")):
            code, out, err = run_cli("run", "--config", self.cfg, "--history-dir",
                                     os.path.join(self.d, "h"), "--reports-dir", os.path.join(self.d, "r"))
        self.assertEqual(code, 3)
        self.assertIn("ANTHROPIC_API_KEY", err)
        self.assertEqual(client.calls, [])
        self.assertNotIn("Continue?", out)

    def test_resolve_authentication_error_maps_to_auth_error(self):
        err = TypeError('"Could not resolve authentication method. Expected either api_key or '
                        'auth_token to be set."')
        with self.assertRaises(AuthError):
            RealModel("m", client=FakeClient([err])).complete("q", 0)

    def test_eof_at_prompt_exits_2(self):
        client = FakeClient([response()])
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k" * 12}), \
                mock.patch.object(cli, "RealModel", lambda m: RealModel(m, client=client)), \
                mock.patch("builtins.input", side_effect=EOFError):
            code, _, err = run_cli("run", "--config", self.cfg, "--history-dir",
                                   os.path.join(self.d, "h"), "--reports-dir", os.path.join(self.d, "r"))
        self.assertEqual((code, client.calls), (2, []))
        self.assertIn("--yes", err)


class PriceTests(unittest.TestCase):  # M9
    def test_date_suffix_stripped(self):
        self.assertEqual(normalize_model("claude-sonnet-5-5-20261101"), "claude-sonnet-5-5")
        self.assertEqual(normalize_model("Claude-Haiku-4-5@20251001"), "claude-haiku-4-5")
        self.assertTrue(estimate_cost("claude-opus-5-5-20260401", ["q"], 1)[2])

    def test_unknown_model_no_ceiling_and_message(self):
        calls, ceiling, known = estimate_cost("claude-mystery-9", ["q"], 3)
        self.assertEqual((calls, ceiling, known), (3, None, False))

    def test_cli_says_unknown_price(self):
        d = tmpdir(self)
        client = FakeClient([response()])
        cfgp = write_config(d, cfg_with(model="claude-mystery-9"))
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k" * 12}), \
                mock.patch.object(cli, "RealModel", lambda m: RealModel(m, client=client)):
            _, out, _ = run_cli("run", "--config", cfgp, "--yes", "--history-dir", os.path.join(d, "h"),
                                "--reports-dir", os.path.join(d, "r"))
        self.assertIn("unknown price, no ceiling", out)

    def test_table_has_source_and_date(self):
        self.assertTrue(PRICES_SOURCE and PRICES_AS_OF)
        self.assertEqual(PRICES["claude-opus-5-5"], (4.0, 20.0))
        self.assertEqual(PRICES["claude-sonnet-5-5"], (2.0, 10.0))


class PartialRunTests(unittest.TestCase):  # L1
    class Interrupting:
        label, is_mock, model = "real", False, "m"

        def __init__(self, exc, after):
            self.exc, self.after, self.n = exc, after, 0

        def complete(self, q, i):
            self.n += 1
            if self.n > self.after:
                raise self.exc
            return "Hamper & Co is great."

    def _go(self, exc):
        d = tmpdir(self)
        h = os.path.join(d, "h")
        model = self.Interrupting(exc, 5)
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k" * 12}), \
                mock.patch.object(cli, "RealModel", lambda m: model):
            code, _, err = run_cli("run", "--config", write_config(d), "--yes", "--history-dir", h,
                                   "--reports-dir", os.path.join(d, "r"))
        return code, err, load_runs(h)

    def test_ctrl_c_saves_incomplete_run(self):
        code, err, runs = self._go(KeyboardInterrupt())
        self.assertEqual(code, 3)
        self.assertEqual(len(runs), 1)
        self.assertTrue(runs[0]["incomplete"])
        self.assertEqual(runs[0]["metrics"]["samples_total"], 5)
        self.assertIn("incomplete", err)

    def test_mid_run_auth_error_saves_incomplete_run(self):
        code, _, runs = self._go(AuthError("expired"))
        self.assertEqual(code, 3)
        self.assertTrue(runs[0]["incomplete"])
        self.assertIn("authentication", runs[0]["incomplete_reason"])

    def test_incomplete_run_makes_diff_insufficient(self):
        run = run_tracker(config(), self.Interrupting(KeyboardInterrupt(), 11))
        self.assertTrue(run["incomplete"])
        d = diff_runs(make_run(5, 20), dict(make_run(5, 20), incomplete=True))
        self.assertEqual(d["verdict"], "insufficient data")


class RedactionAndRepoTests(unittest.TestCase):  # L3, L9
    def test_sk_prefix_needs_non_alnum_before(self):
        self.assertEqual(redact("disk-abcdefghijklmnopqrstuv stays"), "disk-abcdefghijklmnopqrstuv stays")
        self.assertEqual(redact("disk-ant-api03-ABCDEF stays"), "disk-ant-api03-ABCDEF stays")
        self.assertIn("[REDACTED]", redact("key sk-abcdefghijklmnopqrstuv here"))
        self.assertIn("[REDACTED]", redact("(sk-ant-api03-ABCDEFGH)"))
        self.assertNotIn("ABCDEFGH", redact("(sk-ant-api03-ABCDEFGH)"))

    def test_gitignore_has_work_dir(self):
        with open(os.path.join(ROOT, ".gitignore")) as fh:
            self.assertIn(".work/", fh.read().split())
