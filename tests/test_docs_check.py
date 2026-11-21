import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import aiq_docs_check as D  # noqa: E402

PAGE = "# Limits\nYou can send 300 requests in any five-minute period.\nA request over 60 seconds ends with REQUEST_TIMEOUT 504.\n"
SAMPLE = "## x\nquery($c: String) {\nsummary(customerId: $c) {\nsystem\n}\n}\n"


class DocsCheckTests(unittest.TestCase):
    def _root(self, pages):
        d = Path(tempfile.mkdtemp())
        (d / "data" / D.FOLDER).mkdir(parents=True)
        for n, t in pages.items():
            (d / "data" / D.FOLDER / n).write_text(t, encoding="utf-8")
        (d / "server.py").write_text('os.environ.get("ARIA_GQL_BUDGET", "290")', encoding="utf-8")
        (d / "tools").mkdir()
        (d / "tools" / "aiq_raw_capture.py").write_text("MIN_INTERVAL = 1.1\n", encoding="utf-8")
        (d / "api_queries.json").write_text(json.dumps({"q": "{ systems { serialNumber } }"}), encoding="utf-8")
        return d

    def test_extract_queries_takes_whole_documents(self):
        qs = D.extract_queries(SAMPLE + "text\nmutation { a { b } }\n")
        self.assertEqual(len(qs), 2)
        self.assertIn("summary(customerId", qs[0])

    def test_a_fact_that_disappears_from_the_page_is_reported(self):
        r = D.check(self._root({"x-rate-query-limits.md": PAGE}), schema=False)
        self.assertFalse([p for p in r["problems"] if "300 requests" in p])
        r2 = D.check(self._root({"x-rate-query-limits.md": "Nothing about limits here."}), schema=False)
        self.assertTrue([p for p in r2["problems"] if "300 requests" in p])

    def test_a_changed_figure_is_listed_on_the_next_run(self):
        root = self._root({"x-rate-query-limits.md": PAGE})
        D.check(root, schema=False)
        (root / "data" / D.FOLDER / "x-rate-query-limits.md").write_text(PAGE.replace("300 requests", "100 requests"), encoding="utf-8")
        r = D.check(root, schema=False)
        self.assertTrue(any("100 requests" in c["line"] for c in r["changed"]))

    def test_a_limiter_at_the_published_limit_is_a_problem(self):
        root = self._root({"x-rate-query-limits.md": PAGE})
        (root / "server.py").write_text('os.environ.get("ARIA_GQL_BUDGET", "300")', encoding="utf-8")
        self.assertTrue(any("limiter" in p for p in D.check(root, schema=False)["problems"]))

    def test_two_pages_giving_different_figures_are_reported(self):
        pages = {"a-active-iq-x-html": "The refresh token is valid for 7 days.", "b-active-iq-y-html": "A refresh token lasts 30 days."}
        out = D._cross_page(pages)
        self.assertEqual(len(out), 1)
        self.assertIn("refresh token", out[0])
        self.assertEqual(D._cross_page({"a": "The refresh token is valid for 7 days.", "b": "The refresh token expires after 7 days."}), [])

    def test_a_name_the_schema_does_not_have_is_found_in_the_prose(self):
        from graphql import build_schema
        sc = build_schema("type Query { systems: [String] }")
        root = self._root({"x-active-iq-guide-html-1.md": "Use `systems` and `fooBarBaz` here."})
        r = D.check(root, schema=sc)
        self.assertTrue(any("fooBarBaz" in p for p in r["problems"]), r["problems"])
        self.assertFalse(any("'systems'" in p for p in r["problems"]))


if __name__ == "__main__":
    unittest.main()
