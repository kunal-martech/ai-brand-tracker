import unittest

from ai_brand_tracker.metrics import compute_metrics, diff_runs, verdict_text, wilson
from tests.helpers import BRAND, COMPS, make_run


class WilsonTests(unittest.TestCase):
    def test_half(self):
        lo, hi = wilson(5, 10)
        self.assertAlmostEqual(lo, 0.2366, places=3)
        self.assertAlmostEqual(hi, 0.7634, places=3)

    def test_zero_successes(self):
        lo, hi = wilson(0, 10)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.2775, places=3)

    def test_all_successes(self):
        lo, hi = wilson(10, 10)
        self.assertAlmostEqual(lo, 0.7225, places=3)
        self.assertEqual(hi, 1.0)

    def test_no_trials(self):
        self.assertEqual(wilson(0, 0), (0.0, 1.0))

    def test_narrows_with_n(self):
        a, b = wilson(50, 100), wilson(5, 10)
        self.assertLess(a[1] - a[0], b[1] - b[0])


class MetricsTests(unittest.TestCase):
    def test_rates(self):
        run = make_run(mentioned=3, n=4)
        m = run["metrics"]
        self.assertEqual(m["mention_rate"], 0.75)
        self.assertEqual(m["avg_first_position"], 1.0)
        self.assertEqual(m["samples_ok"], 4)

    def test_share_of_voice(self):
        m = make_run(mentioned=2, n=4)["metrics"]
        # brand present in 2 answers, GiftNest in 2: share 2/4
        self.assertEqual(m["share_of_voice"], 0.5)

    def test_zero_ok_samples(self):
        m = compute_metrics([{"question": "q", "index": 0, "ok": False, "analysis": None}],
                            BRAND["name"], [c["name"] for c in COMPS])
        self.assertIsNone(m["mention_rate"])
        self.assertEqual(m["samples_errored"], 1)

    def test_per_question(self):
        m = make_run(mentioned=1, n=2)["metrics"]
        self.assertEqual(m["per_question"][0]["mentioned"], 1)

    def test_errors_excluded(self):
        run = make_run(mentioned=2, n=2)
        run["samples"].append({"question": "q1", "index": 9, "ok": False, "error": "x", "analysis": None})
        m = compute_metrics(run["samples"], BRAND["name"], [c["name"] for c in COMPS])
        self.assertEqual(m["mention_rate"], 1.0)
        self.assertEqual(m["samples_total"], 3)


class DiffTests(unittest.TestCase):
    def test_real_increase(self):
        d = diff_runs(make_run(1, 20), make_run(18, 20))
        self.assertEqual((d["verdict"], d["direction"]), ("real change", "up"))

    def test_real_decrease(self):
        d = diff_runs(make_run(18, 20), make_run(1, 20))
        self.assertEqual((d["verdict"], d["direction"]), ("real change", "down"))

    def test_within_noise(self):
        d = diff_runs(make_run(5, 10), make_run(7, 10))
        self.assertEqual(d["verdict"], "not distinguishable at this sample size")
        self.assertIn("not distinguishable at this sample size", verdict_text(d))
        self.assertNotIn("within noise", verdict_text(d))

    def test_identical(self):
        d = diff_runs(make_run(5, 10), make_run(5, 10))
        self.assertEqual((d["verdict"], d["direction"]), ("not distinguishable at this sample size", "flat"))

    def test_insufficient(self):
        empty = make_run(0, 0)
        self.assertEqual(diff_runs(empty, make_run(5, 10))["verdict"], "insufficient data")

    def test_mode_mismatch_noted(self):
        d = diff_runs(make_run(5, 10, mode="mock"), make_run(5, 10, mode="real", model="m"))
        self.assertTrue(any("mode differs" in n for n in d["notes"]))

    def test_delta_values(self):
        d = diff_runs(make_run(5, 10), make_run(8, 10))
        self.assertAlmostEqual(d["delta"], 0.3)
