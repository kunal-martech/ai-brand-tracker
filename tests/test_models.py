import os
import unittest
from unittest import mock

from ai_brand_tracker.models import (AuthError, MockModel, RealModel, SampleError, estimate_cost,
                                     redact)
from ai_brand_tracker.runner import run_tracker
from tests.helpers import BRAND, COMPS, FakeClient, config, response


class AuthLike(Exception):
    status_code = 401


class AuthenticationError(Exception):
    pass


class MockTests(unittest.TestCase):
    def test_deterministic(self):
        a, b = MockModel(BRAND, COMPS), MockModel(BRAND, COMPS)
        for i in range(5):
            self.assertEqual(a.complete("q", i), b.complete("q", i))

    def test_seed_changes_output(self):
        outs = set(MockModel(BRAND, COMPS, seed=s).complete("best hampers?", 0) for s in range(8))
        self.assertGreater(len(outs), 1)

    def test_labelled_mock_and_uses_config_brands(self):
        text = MockModel(BRAND, COMPS).complete("best hampers?", 1)
        self.assertIn("mock", text.lower())
        self.assertTrue(MockModel.is_mock)

    def test_run_record_labelled_mock(self):
        run = run_tracker(config(), MockModel(BRAND, COMPS))
        self.assertEqual(run["mode"], "mock")
        self.assertEqual(run["model"], "mock")
        self.assertEqual(len(run["samples"]), 12)

    def test_mock_run_is_reproducible(self):
        a = run_tracker(config(), MockModel(BRAND, COMPS))
        b = run_tracker(config(), MockModel(BRAND, COMPS))
        self.assertEqual(a["metrics"], b["metrics"])


class RealModelTests(unittest.TestCase):
    def test_request_shape(self):
        client = FakeClient([response()])
        RealModel("claude-sonnet-5-5", client=client).complete("hi?", 0)
        call = client.calls[0]
        self.assertEqual(call["max_tokens"], 2000)
        self.assertNotIn("temperature", call)
        self.assertEqual(call["model"], "claude-sonnet-5-5")
        self.assertEqual(call["messages"], [{"role": "user", "content": "hi?"}])

    def test_returns_text(self):
        self.assertEqual(RealModel("m", client=FakeClient([response("Hello")])).complete("q", 0), "Hello")

    def test_truncated_is_error(self):
        with self.assertRaises(SampleError) as cm:
            RealModel("m", client=FakeClient([response("partial", stop="max_tokens")])).complete("q", 0)
        self.assertIn("max_tokens", str(cm.exception))

    def test_empty_is_error(self):
        for r in (response(""), response("   \n"), response(None)):
            with self.assertRaises(SampleError):
                RealModel("m", client=FakeClient([r])).complete("q", 0)

    def test_refusal_is_error(self):
        with self.assertRaises(SampleError):
            RealModel("m", client=FakeClient([response("no", stop="refusal")])).complete("q", 0)

    def test_auth_by_status_and_class(self):
        for exc in (AuthLike("bad key"), AuthenticationError("bad")):
            with self.assertRaises(AuthError):
                RealModel("m", client=FakeClient([exc])).complete("q", 0)

    def test_other_exception_is_sample_error(self):
        with self.assertRaises(SampleError):
            RealModel("m", client=FakeClient([RuntimeError("boom")])).complete("q", 0)

    def test_truncated_sample_not_counted_in_run(self):
        client = FakeClient([response("Hamper & Co", "max_tokens"), response("Hamper & Co is great.")])
        run = run_tracker(config(), RealModel("m", client=client))
        self.assertEqual(run["metrics"]["samples_errored"], 1)
        self.assertEqual(run["metrics"]["samples_ok"], 11)
        self.assertEqual(run["mode"], "real")

    def test_auth_error_stops_run_and_flags_incomplete(self):
        run = run_tracker(config(), RealModel("m", client=FakeClient([AuthLike("x")])))
        self.assertTrue(run["incomplete"])
        self.assertIn("authentication", run["incomplete_reason"])
        self.assertEqual(run["metrics"]["samples_total"], 0)

    def test_error_text_redacted_in_run(self):
        key = "sk-ant-api03-SECRETSECRETSECRET"
        client = FakeClient([RuntimeError("failed with key " + key)])
        run = run_tracker(config(), RealModel("m", client=client))
        self.assertNotIn("SECRET", repr(run["samples"]))
        self.assertIn("[REDACTED]", run["samples"][0]["error"])


class RedactTests(unittest.TestCase):
    def test_patterns(self):
        self.assertEqual(redact("k=sk-ant-api03-abcDEF_123-xyz"), "k=[REDACTED]")
        self.assertNotIn("abcdefghijklmnopqrstuv", redact("sk-abcdefghijklmnopqrstuv"))

    def test_header_style(self):
        out = redact('x-api-key: abcdef123456789')
        self.assertNotIn("abcdef123456789", out)

    def test_env_value(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "weirdformatkey99"}):
            self.assertNotIn("weirdformatkey99", redact("oops weirdformatkey99 leaked"))

    def test_plain_text_untouched(self):
        self.assertEqual(redact("connection reset"), "connection reset")


class CostTests(unittest.TestCase):
    def test_known_model(self):
        calls, ceiling, known = estimate_cost("claude-sonnet-5-5", ["q" * 30] * 2, 3)
        self.assertEqual(calls, 6)
        self.assertTrue(known)
        self.assertGreater(ceiling, 6 * 2000 * 10 / 1e6 - 1e-9)

    def test_unknown_model_has_no_ceiling(self):
        _, unk_c, known = estimate_cost("mystery", ["q"], 1)
        self.assertFalse(known)
        self.assertIsNone(unk_c)
