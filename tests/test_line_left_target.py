"""A system on a release line that is out of support leaves it in ONE upgrade: every finding of that system names the same release in its steps. Before 5.6.802 each
advisory named its own fix release (9.11.1P10, 9.11.1P19 and 9.15.1P21 on one system). Needs Playwright (skipped without it)."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8106")
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

JS = (ROOT / "tests" / "line_left_probe.js").read_text(encoding="utf-8") if (ROOT / "tests" / "line_left_probe.js").exists() else ""


@unittest.skipIf(sync_playwright is None or not JS, "Playwright or the probe is not available")
class LineLeftTargetTests(unittest.TestCase):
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

    def test_the_plan_leaves_the_old_line_and_names_one_release(self):
        self.assertTrue(self.r["left"])
        targets = {t for row in self.r["rows"] for t in row["targets"]}
        self.assertEqual(targets, {self.r["left"]})

    def test_the_decision_record_holds_the_one_target_and_the_audit_is_clean(self):
        self.assertEqual(self.r["dec"]["target"], self.r["left"])
        self.assertTrue(self.r["dec"]["leaves"] and self.r["dec"]["oos"])
        self.assertEqual(self.r["audit"], [])
        self.assertEqual(self.r["fleet"], {"n": 2, "common": self.r["left"]})

    def test_the_change_plan_has_one_upgrade_that_clears_all_four(self):
        self.assertEqual(self.r["cp"]["target"], self.r["left"])
        self.assertEqual(self.r["cp"]["upCount"], 5)
        # a release-currency finding (OS upgrade asked for, no advisory) is cleared by the upgrade; a CVE with no published fix stays open
        self.assertTrue(self.r["rrk"]["cur"]); self.assertFalse(self.r["rrk"]["sec"])
        self.assertEqual(self.r["cp"]["remaining"], 1)
        self.assertTrue(self.r["cp"]["doc"])

    def test_the_estate_intelligence_report_has_its_sections(self):
        self.assertTrue(self.r["ei"]["head"])

    def test_every_finding_got_a_procedure(self):
        self.assertTrue(all(row["pb"] for row in self.r["rows"]))


if __name__ == "__main__":
    unittest.main()
