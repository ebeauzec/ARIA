"""The layout rules for the Word documents (tools/dev/wordlint.py).

Two parts:
  * rule tests: a small .docx with a known defect must be reported, a clean one must pass (fast; needs python-docx, skipped without it);
  * the full check: every deliverable and Action Planner section is generated through the browser code and linted. It needs Playwright and takes
    several minutes, so it runs only when ARIA_WORD_TESTS=1 (the release routine in tools/dev/README.md says when).
"""
import io
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    import docx
    import wordlint
except ImportError:                                   # python-docx is a development dependency only
    docx = None


def _doc(build):
    d = docx.Document()
    for s in ("Title", "Subtitle"):
        pass
    build(d)
    bio = io.BytesIO()
    d.save(bio)
    return bio.getvalue()


def _rules(build):
    return {r for _, r, _ in wordlint.lint("t.docx", _doc(build))}


@unittest.skipIf(docx is None, "python-docx is not installed")
class RuleTests(unittest.TestCase):
    def test_plain_capitals_title_is_reported(self):
        self.assertIn("title left as plain capitals", _rules(lambda d: d.add_paragraph("30-DAY VIEW TREND SUMMARY")))

    def test_leaked_markup_is_reported(self):
        self.assertTrue(any(r.startswith("leaked markup") for r in _rules(lambda d: d.add_paragraph("a **bold** claim"))))

    def test_chapter_numbers_out_of_sequence(self):
        def build(d):
            for t in ("1. One", "2. Two", "4. Four"):
                d.add_heading(t, 1)
                d.add_paragraph("text")
        self.assertIn("chapter numbers not in sequence", _rules(build))

    def test_unnumbered_chapter_among_numbered_ones(self):
        def build(d):
            for t in ("1. One", "2. Two", "3. Three", "Appendix"):
                d.add_heading(t, 1)
                d.add_paragraph("text")
        self.assertIn("unnumbered chapter among numbered ones", _rules(build))

    def test_heading_level_skipped(self):
        def build(d):
            d.add_heading("1. One", 1)
            d.add_heading("Deep", 3)
            d.add_paragraph("text")
        self.assertIn("heading level skipped", _rules(build))

    def test_chapter_with_nothing_in_it(self):
        def build(d):
            d.add_heading("1. One", 1)
            d.add_heading("2. Two", 1)
            d.add_paragraph("text")
        self.assertIn("chapter with nothing in it", _rules(build))

    def test_plural_after_one(self):
        self.assertIn("plural after 1", _rules(lambda d: d.add_paragraph("1 systems need action.")))

    def test_clean_document_has_no_finding_but_page_furniture(self):
        def build(d):
            d.add_heading("1. One", 1)
            d.add_paragraph("A sentence of ordinary text.")
            d.add_heading("2. Two", 1)
            d.add_paragraph("More ordinary text.")
        self.assertEqual(_rules(build), {"no header", "no footer"})


@unittest.skipUnless(docx is not None and os.environ.get("ARIA_WORD_TESTS") == "1", "set ARIA_WORD_TESTS=1 to generate and lint every document (needs Playwright)")
class GeneratedDocumentTests(unittest.TestCase):
    def test_every_generated_document_passes(self):
        out = ROOT / "data" / "dev" / "word_test"
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "dev" / "wordcheck.py"), "TeleCom Global", str(out)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        tail = "\n".join(r.stdout.splitlines()[-45:])
        self.assertEqual(r.returncode, 0, tail)


if __name__ == "__main__":
    unittest.main()
