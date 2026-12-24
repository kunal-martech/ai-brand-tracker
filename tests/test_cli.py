import contextlib
import io
import os
import unittest
from unittest import mock

from ai_brand_tracker import cli
from ai_brand_tracker.history import load_runs
from ai_brand_tracker.models import RealModel
from tests.helpers import CONFIG_DATA, FakeClient, response, tmpdir, write_config


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class CliMockTests(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir(self)
        self.cfg = write_config(self.d)
        self.h = os.path.join(self.d, "history")
        self.r = os.path.join(self.d, "reports")

    def args(self, *extra):
        return ("run", "--config", self.cfg, "--mock", "--history-dir", self.h,
                "--reports-dir", self.r) + extra

    def test_mock_run_writes_everything(self):
        code, out, _ = run_cli(*self.args())
        self.assertEqual(code, 0)
        self.assertIn("MOCK", out)
        self.assertEqual(len(load_runs(self.h)), 1)
        self.assertEqual(sorted(f.rsplit(".", 1)[1] for f in os.listdir(self.r)), ["csv", "html", "md"])

    def test_two_runs_give_diff(self):
        run_cli(*self.args("--mock-seed", "1"))
        code, out, _ = run_cli(*self.args("--mock-seed", "2"))
        self.assertEqual(code, 0)
        self.assertIn("Mention rate", out)
        code, out, _ = run_cli("diff", "--history-dir", self.h)
        self.assertEqual(code, 0)
        self.assertRegex(out, "real change|not distinguishable|insufficient|not comparable")

    def test_diff_needs_two_runs(self):
        run_cli(*self.args())
        self.assertEqual(run_cli("diff", "--history-dir", self.h)[0], 2)

    def test_report_command(self):
        self.assertEqual(run_cli("report", "--history-dir", self.h, "--reports-dir", self.r)[0], 2)
        run_cli(*self.args())
        self.assertEqual(run_cli("report", "--history-dir", self.h, "--reports-dir", self.r)[0], 0)

    def test_bad_config_exit_2(self):
        self.assertEqual(run_cli("run", "--config", os.path.join(self.d, "none.json"), "--mock")[0], 2)

    def test_bad_arguments_exit_2(self):
        self.assertEqual(run_cli("run")[0], 2)
        self.assertEqual(run_cli("bogus")[0], 2)

    def test_help_exit_0(self):
        self.assertEqual(run_cli("--help")[0], 0)


class CliRealTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key-not-real"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.d = tmpdir(self)
        self.cfg = write_config(self.d)
        self.h = os.path.join(self.d, "history")
        self.r = os.path.join(self.d, "reports")

    def go(self, client, *extra, answer=None):
        def factory(model):
            return RealModel(model, client=client)
        argv = ("run", "--config", self.cfg, "--history-dir", self.h, "--reports-dir", self.r) + extra
        with mock.patch.object(cli, "RealModel", factory):
            if answer is None:
                return run_cli(*argv)
            with mock.patch("builtins.input", return_value=answer):
                return run_cli(*argv)

    def test_yes_skips_prompt_and_prints_cost(self):
        client = FakeClient([response()])
        code, out, _ = self.go(client, "--yes")
        self.assertEqual(code, 0)
        self.assertIn("12 API calls", out)
        self.assertIn("cost ceiling", out)
        self.assertEqual(len(client.calls), 12)
        self.assertIn("[REAL]", out)

    def test_prompt_declined_makes_no_calls(self):
        client = FakeClient([response()])
        code, out, _ = self.go(client, answer="n")
        self.assertEqual(code, 0)
        self.assertEqual(client.calls, [])
        self.assertIn("No API calls", out)

    def test_prompt_default_is_no(self):
        client = FakeClient([response()])
        self.go(client, answer="")
        self.assertEqual(client.calls, [])

    def test_prompt_accepted(self):
        client = FakeClient([response()])
        code, _, _ = self.go(client, answer="y")
        self.assertEqual(code, 0)
        self.assertEqual(len(client.calls), 12)

    def test_all_calls_fail_exit_3_nothing_saved(self):
        code, _, err = self.go(FakeClient([RuntimeError("down")]), "--yes")
        self.assertEqual(code, 3)
        self.assertEqual(load_runs(self.h), [])
        self.assertIn("no successful answers out of 12", err)

    def test_all_truncated_exit_3(self):
        code, _, _ = self.go(FakeClient([response("x", "max_tokens")]), "--yes")
        self.assertEqual(code, 3)

    def test_auth_error_exit_3_and_key_redacted(self):
        class Boom(Exception):
            status_code = 401
        client = FakeClient([Boom("invalid key sk-ant-api03-LEAKLEAKLEAK")])
        code, out, err = self.go(client, "--yes")
        self.assertEqual(code, 3)
        self.assertNotIn("LEAKLEAK", out + err)

    def test_partial_failure_still_ok(self):
        client = FakeClient([response("Hamper & Co rocks")] * 11 + [RuntimeError("blip")])
        code, out, _ = self.go(client, "--yes")
        self.assertEqual(code, 0)
        self.assertIn("1 errored", out)

    def test_missing_sdk_exit_2(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k" * 12}), \
                mock.patch.object(cli, "RealModel", side_effect=cli.SetupError("no sdk")):
            code, _, err = run_cli("run", "--config", self.cfg, "--yes")
        self.assertEqual(code, 2)
        self.assertIn("no sdk", err)

    def test_non_tty_without_yes_aborts(self):
        with mock.patch("builtins.input", side_effect=EOFError):
            client = FakeClient([response()])
            with mock.patch.object(cli, "RealModel", lambda m: RealModel(m, client=client)):
                code, _, _ = run_cli("run", "--config", self.cfg, "--history-dir", self.h)
        self.assertEqual((code, client.calls), (2, []))
