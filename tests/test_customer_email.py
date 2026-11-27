"""The customer advisory email is two emails, not a report: no title block, contents, document control or chapter rules; the subject sits outside the body; a short
guide sits outside the copy area; the Word file is bare; the clipboard gets rich text and plain text. Needs Playwright (skipped without it)."""
import os
import sys
import unittest
import zipfile
import io
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8105")
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

JS = """async () => {
  const cap = []; window._dlBlob = (f, b) => { cap.push({ f, b }); };
  const out = {};
  for (const fmt of ['txt', 'docx']) { window.__dlFmtOverride = fmt; downloadDeliverable('EMAIL'); }
  const e = window.__lastEmail;
  out.file = e.text; out.a = e.a.text; out.b = e.b.text; out.ah = e.a.html; out.subjects = [e.a.subject, e.b.subject];
  const d = cap.find(c => /\.docx$/.test(c.f)); out.docx = Array.from(new Uint8Array(await d.b.arrayBuffer()));
  out.names = cap.map(c => c.f);
  return out;
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class CustomerEmailTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        devlib.start_server()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        ctx = cls.browser.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        cls.page = ctx.new_page()
        cls.page.goto(devlib.URL)
        cls.page.wait_for_function("window.state && state.systems && state.systems.length > 5", timeout=420000)
        cls.r = cls.page.evaluate(JS)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def test_the_body_reads_as_an_email_without_report_furniture(self):
        for body in (self.r["a"], self.r["b"]):
            self.assertNotIn("DOCUMENT CONTROL", body)
            self.assertNotIn("=" * 20, body)
            self.assertNotIn("ABOUT THIS FILE", body)
            self.assertNotIn("Subject:", body)
        self.assertTrue(self.r["a"].startswith("Dear Storage Operations Team,"))
        self.assertIn("Best regards,", self.r["a"])

    def test_subject_and_guide_sit_outside_the_copy_area(self):
        f = self.r["file"]
        self.assertIn("ABOUT THIS FILE", f)
        self.assertIn("PURPOSE", f)
        self.assertEqual(f.count("COPY FROM THE NEXT LINE"), 2)
        for s in self.r["subjects"]:
            self.assertTrue(s)
            self.assertIn(s, f)
            self.assertNotIn(s, self.r["a"] + self.r["b"])

    def test_critical_actions_come_before_high(self):
        a = self.r["a"]
        if "[CRITICAL]" in a and "[HIGH]" in a:
            self.assertLess(a.index("[CRITICAL]"), a.index("[HIGH]"))

    def test_rich_text_is_inline_styled_and_has_no_report_markup(self):
        h = self.r["ah"]
        self.assertIn("font-family:Calibri", h)
        self.assertNotIn("<h1", h)
        self.assertNotIn("<script", h)

    def test_word_file_is_bare(self):
        z = zipfile.ZipFile(io.BytesIO(bytes(self.r["docx"])))
        names = z.namelist()
        self.assertIn("word/document.xml", names)
        self.assertFalse([n for n in names if "header" in n or "footer" in n or "numbering" in n])
        xml = z.read("word/document.xml").decode("utf-8")
        self.assertNotIn("Heading1", xml)
        self.assertNotIn("TOC", xml)
        self.assertIn("COPY FROM THE NEXT LINE", xml)


if __name__ == "__main__":
    unittest.main()
