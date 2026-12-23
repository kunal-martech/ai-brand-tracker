import csv
import io
import re
import unittest

from ai_brand_tracker.metrics import compute_metrics, diff_runs
from ai_brand_tracker.reports import csv_safe, md_escape, render_csv, render_html, render_markdown
from tests.helpers import BRAND, COMPS, make_run

EVIL = "=HYPERLINK(\"http://evil.example\",\"x\") <script>alert(1)</script> [click](http://evil.example)"


def evil_run():
    run = make_run(2, 3)
    run["samples"][0]["text"] = EVIL
    run["samples"][1]["ok"] = False
    run["samples"][1]["error"] = "@cmd " + EVIL
    run["samples"][1]["analysis"] = None
    run["metrics"] = compute_metrics(run["samples"], BRAND["name"], [c["name"] for c in COMPS])
    return run


class CsvTests(unittest.TestCase):
    def test_csv_safe_prefixes(self):
        for bad in ("=1+1", "+1", "-1", "@SUM(A1)", "\tx", "\rx", "  =cmd"):
            self.assertTrue(csv_safe(bad).startswith("'"), bad)
        for ok in ("hello", "a=b", "", 5):
            self.assertEqual(csv_safe(ok), ok)

    def test_csv_output_neutralised(self):
        rows = list(csv.reader(io.StringIO(render_csv(evil_run()))))
        self.assertEqual(len(rows), 4)
        errors = [r[-1] for r in rows[1:] if r[-1]]
        self.assertTrue(errors and all(e.startswith("'@cmd") for e in errors))
        for r in rows[1:]:
            for cell in r:
                self.assertNotRegex(cell, r"^[=+\-@]")

    def test_csv_mode_column(self):
        rows = list(csv.reader(io.StringIO(render_csv(make_run(1, 2)))))
        self.assertTrue(all(r[0] == "MOCK" for r in rows[1:]))
        real = list(csv.reader(io.StringIO(render_csv(make_run(1, 2, mode="real", model="m")))))
        self.assertEqual(real[1][0], "REAL")


class MarkdownTests(unittest.TestCase):
    def test_escape_links_and_html(self):
        out = md_escape("[x](http://a.example) <b>hi</b> | *bold* `code`")
        self.assertNotIn("<b>", out)
        self.assertIn("\\[x\\]\\(", out)
        self.assertIn("\\|", out)
        self.assertIn("\\*bold\\*", out)

    def test_escape_collapses_newlines_and_truncates(self):
        self.assertNotIn("\n", md_escape("a\n# heading\nb"))
        self.assertTrue(md_escape("x" * 500, 20).endswith("\\.\\.\\."))

    def test_report_contains_no_raw_model_markup(self):
        md = render_markdown([evil_run()])
        self.assertNotIn("<script>", md)
        self.assertNotIn("](http://evil.example)", md)
        self.assertNotRegex(md, r"(?m)^#\s*heading")

    def test_mock_label_everywhere(self):
        md = render_markdown([make_run(1, 2)])
        self.assertIn("[MOCK]", md.splitlines()[0])
        self.assertIn("MOCK DATA", md)

    def test_real_run_not_labelled_mock(self):
        md = render_markdown([make_run(1, 2, mode="real", model="m")])
        self.assertNotIn("MOCK", md)
        self.assertIn("proxy", md)

    def test_diff_section(self):
        runs = [make_run(1, 20), make_run(18, 20)]
        md = render_markdown(runs, diff_runs(*runs))
        self.assertIn("real change", md)
        self.assertIn("No previous run", render_markdown(runs[:1]))


class HtmlTests(unittest.TestCase):
    def setUp(self):
        runs = [make_run(5, 10, ts="2026-01-01T00:00:00Z"), evil_run()]
        runs[1]["brand"] = dict(BRAND, name=BRAND["name"])
        self.html = render_html(runs, diff_runs(*runs))

    def test_strict_csp(self):
        m = re.search(r'Content-Security-Policy" content="([^"]+)"', self.html)
        self.assertIsNotNone(m)
        csp = m.group(1)
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertNotIn("unsafe-eval", csp)
        self.assertNotIn("http", csp)

    def test_csp_hash_matches_script(self):
        import base64
        import hashlib
        script = re.findall(r"<script>(.*?)</script>", self.html, re.S)[0]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("sha256-" + digest, self.html)

    def test_model_text_escaped_in_data(self):
        self.assertNotIn("<script>alert", self.html)
        self.assertEqual(self.html.count("<script"), 2)

    def test_textcontent_only_and_no_network(self):
        self.assertNotIn("innerHTML", self.html)
        self.assertNotIn("outerHTML", self.html)
        self.assertNotIn("insertAdjacentHTML", self.html)
        self.assertNotIn("document.write", self.html)
        self.assertNotIn("<link", self.html)
        self.assertNotRegex(self.html, r'(src|href)=')
        self.assertNotRegex(self.html, r"@import|url\(")

    def test_inline_svg_chart_and_mock_label(self):
        self.assertIn("createElementNS", self.html)
        self.assertIn("MOCK DATA", self.html)
        self.assertIn("<title>AI brand tracker report [MOCK]</title>", self.html)
