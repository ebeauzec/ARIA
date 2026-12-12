"""
test_eseries_report_lists.py - E-Series Assessment: an action that covers many arrays lists them one per line.
=========================================================================
Playwright, demo data. "Recommended actions" wrote every array of an action into one sentence; a customer with 58 arrays on "AutoSupport is off" got one
paragraph of 2,847 characters. An action with more than three arrays now names the count in the sentence and lists the arrays one per line below it;
up to three arrays stay in the sentence.

Run via: python tests/run_tests.py  (or directly: python tests/test_eseries_report_lists.py)
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "tools" / "dev"))
import devlib

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class ESeriesReportListTests(unittest.TestCase):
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

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def _report(self, n):
        return self.page.evaluate("""(n) => {
          const base = state.systems.find(s => _platformFamily(s) === 'eseries' && _eseriesRole(s).kind === 'standalone');
          if (!base) return null;
          const list = []; for (let i = 0; i < n; i++) { const c = JSON.parse(JSON.stringify(base)); const t = 'ESLIST' + n + 'X' + i; c.systemName = c.clusterName = c.hostName = t; c.serialNumber = t + 'SN'; c.customerName = 'Demo List Customer'; c.autosupport = { enabled: false, failureReason: 'None' }; list.push(c); }
          return compileESeriesReport(list, 'Demo List Customer'); }""", n)

    def test_many_arrays_are_listed_one_per_line(self):
        md = self._report(6)
        self.assertIsNotNone(md)
        lines = md.split("\n")
        self.assertLess(max(len(x) for x in lines if not x.startswith("|")), 700, "a paragraph is still too long")
        i = next(k for k, x in enumerate(lines) if "AutoSupport is off" in x and x[:1].isdigit())
        self.assertIn("6 arrays, one per line below", lines[i])
        self.assertNotIn("ESLIST6X0, ESLIST6X1", lines[i])
        listed = [x.strip() for x in lines[i + 1:i + 9]]
        for k in range(6):
            self.assertIn("- ESLIST6X%d" % k, listed, listed)

    def test_up_to_three_arrays_stay_in_the_sentence(self):
        md = self._report(3)
        line = next(x for x in md.split("\n") if "AutoSupport is off" in x and x[:1].isdigit())
        self.assertIn("3 arrays: ESLIST3X0, ESLIST3X1, ESLIST3X2", line)
        self.assertNotIn("one per line", line)


if __name__ == "__main__":
    unittest.main()
