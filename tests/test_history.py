import os
import unittest

from ai_brand_tracker.history import load_runs, save_run
from tests.helpers import make_run, tmpdir


class HistoryTests(unittest.TestCase):
    def test_save_and_load(self):
        d = tmpdir(self)
        p = save_run(d, make_run(1, 2), stamp="20260101T000000Z")
        self.assertTrue(p.endswith("20260101T000000Z.json"))
        self.assertEqual(len(load_runs(d)), 1)

    def test_suffix_when_name_exists(self):
        d = tmpdir(self)
        a = save_run(d, make_run(1, 2), stamp="20260101T000000Z")
        b = save_run(d, make_run(2, 2), stamp="20260101T000000Z")
        c = save_run(d, make_run(0, 2), stamp="20260101T000000Z")
        self.assertEqual([os.path.basename(x) for x in (a, b, c)],
                         ["20260101T000000Z.json", "20260101T000000Z-1.json", "20260101T000000Z-2.json"])

    def test_order_with_suffix_and_numeric_suffix(self):
        d = tmpdir(self)
        for _ in range(12):
            save_run(d, make_run(1, 2), stamp="20260101T000000Z")
        save_run(d, make_run(2, 2), stamp="20260102T000000Z")
        files = [r["_file"] for r in load_runs(d)]
        self.assertEqual(files[0], "20260101T000000Z.json")
        self.assertEqual(files[11], "20260101T000000Z-11.json")
        self.assertEqual(files[-1], "20260102T000000Z.json")

    def test_missing_dir_and_junk_files(self):
        d = tmpdir(self)
        self.assertEqual(load_runs(os.path.join(d, "nope")), [])
        with open(os.path.join(d, "20260101T000000Z.json"), "w") as fh:
            fh.write("{not json")
        with open(os.path.join(d, "notes.txt"), "w") as fh:
            fh.write("x")
        self.assertEqual(load_runs(d), [])
