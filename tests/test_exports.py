"""The downloads and the print window that carry the direct read marks.

  * ScopeTests (fast, needs node): _dlScopeSystems, the systems a downloaded document covers. The cover, header and footer of a Word document say what was read directly for these systems only,
    never for the whole page: a customer without direct reads must not be told its document includes them.
  * BrowserTests (ARIA_WORD_TESTS=1, needs Playwright and openpyxl): tools/dev/exportcheck.py loads the demo estate twice (without and with directly read systems), downloads the workbook, the CSV files
    and the documents the way the buttons do (real browser downloads), opens the print window as a real popup and reads everything back.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ScopeTests(unittest.TestCase):
    def scope(self, name, planner, systems):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        src = (ROOT / "app.js").read_text(encoding="utf-8")
        f = re.search(r"function _dlScopeSystems\(scope\) \{.*?\n\}\r?\n", src, re.S).group(0)
        code = ("const state = { systems: JSON.parse(process.argv[2]) }; const _planScopeSystems = () => JSON.parse(process.argv[3]);\n" + f +
                "\nconsole.log(JSON.stringify(_dlScopeSystems(process.argv[1]).map(s => s.systemName)));")
        r = subprocess.run([node, "-e", code, name, json.dumps(systems), json.dumps(planner)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    SYS = [{"systemName": "a1", "customerName": "Acme Corp"}, {"systemName": "a2", "customerName": "Acme Corp"}, {"systemName": "b1", "customerName": "Beta Ltd"}]

    def test_the_planner_scope_is_used_when_its_title_is_the_document_scope(self):
        planner = {"title": "Customer: Acme Corp", "systems": [self.SYS[0]]}
        self.assertEqual(self.scope("Acme Corp", planner, self.SYS), ["a1"])
        self.assertEqual(self.scope("Customer_Acme_Corp", planner, self.SYS), ["a1"])

    def test_otherwise_the_customer_of_that_name(self):
        planner = {"title": "Customer: Beta Ltd", "systems": [self.SYS[2]]}
        self.assertEqual(self.scope("Acme Corp", planner, self.SYS), ["a1", "a2"])

    def test_an_unknown_scope_makes_no_claim(self):
        planner = {"title": "Group: Edge sites", "systems": [self.SYS[2]]}
        self.assertEqual(self.scope("Gamma Inc", planner, self.SYS), [])


class DataFileTests(unittest.TestCase):
    """A data file (the CSV downloads) keeps ISO dates: the prose polish that writes "14 November 2026" in documents must not run on it."""

    def test_a_single_file_download_is_not_given_prose_dates(self):
        src = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn("function _dfPolish(text, isData)", src)
        self.assertIn("(isData || /\\S {2,}\\S/.test(l)", src)
        self.assertIn("function _dfUnbrand(text, isData)", src)
        self.assertIn("_dfAddBasis(text), !!(opts && opts.single))", src)


@unittest.skipUnless(os.environ.get("ARIA_WORD_TESTS") == "1", "set ARIA_WORD_TESTS=1 to download and read back the exports in the browser")
class BrowserTests(unittest.TestCase):
    def test_exports_and_print_window(self):
        out = ROOT / "data" / "dev" / "exports_test"
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "dev" / "exportcheck.py"), "Harbourview", str(out)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900, cwd=str(ROOT))
        tail = "\n".join((r.stdout + r.stderr).splitlines()[-40:])
        self.assertEqual(r.returncode, 0, tail)
        self.assertIn("0 failure(s)", r.stdout)


if __name__ == "__main__":
    unittest.main()


class PageBreakRuleTests(unittest.TestCase):
    """Table rows that are taller than half a page may split; the header row stays with the row after it."""

    def test_header_row_keeps_with_next_and_tall_rows_split(self):
        src = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn("(rows.length > 1 && ri === 0) || (rows.length <= 8 && ri < rows.length - 1)", src)
        self.assertIn("${tall(r) ? '' : '<w:cantSplit/>'}", src)
