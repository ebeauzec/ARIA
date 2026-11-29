"""A supported release line is kept only when it can clear every finding that has a published fix. When a high or critical finding is fixed only on a newer line, the system's
one target is the release on that line that clears everything, every screen reads that one release, and the best release on the current line is shown as the interim with the
findings it leaves open (owner, 2026-11-29). Needs Playwright (skipped without it)."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8111")
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

JS = (ROOT / "tests" / "line_cannot_clear_probe.js").read_text(encoding="utf-8")


@unittest.skipIf(sync_playwright is None, "Playwright is not available")
class LineCannotClearTests(unittest.TestCase):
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

    def test_a_finding_fixed_only_on_a_newer_line_moves_the_target_there(self):
        a = self.r["a"]
        self.assertEqual(a["target"], "9.15.1P6")
        self.assertEqual(a["reason"], "findings")
        self.assertTrue(a["leaves"] and not a["oos"])
        self.assertEqual(a["interim"], "9.13.1P21HF1")
        self.assertEqual(a["open"], 1)

    def test_every_screen_reads_the_same_release(self):
        a = self.r["a"]
        self.assertEqual(a["cpTarget"], "9.15.1P6")
        self.assertEqual(a["fleet"], "9.15.1P6")
        self.assertEqual(a["audit"], [])
        self.assertIn("Upgrade ONTAP to 9.15.1P6", a["doc"])

    def test_the_change_plan_says_why_and_names_the_interim(self):
        doc = self.r["a"]["doc"]
        self.assertIn("**Why 9.15.1P6:**", doc)
        self.assertIn("9.13.1P21HF1 is the best release on the current line", doc)
        self.assertIn("a newer release line", self.r["a"]["cpNote"])

    def test_a_line_that_clears_everything_is_kept(self):
        b = self.r["b"]
        self.assertEqual(b["target"], "9.13.1P21HF1")
        self.assertFalse(b["leaves"])
        self.assertIsNone(b["reason"])
        self.assertNotIn("**Why ", b["doc"])

    def test_an_advisory_release_written_with_ga_is_read_as_that_release(self):
        # CVE-2021-26995 lists its fix as 11.70.1.GA; unread, the finding showed as "no specific change is published" (customer screenshot, 2026-11-29)
        self.assertEqual(self.r["ga"], ["11.70.1", "11.80.1", "11.80", "11.70R3", None])


if __name__ == "__main__":
    unittest.main()
