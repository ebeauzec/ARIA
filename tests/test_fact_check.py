"""The fact check flags a release, CVE or advisory id that appears in no source (Active IQ data, NetApp advisories, procedure library) and passes values that do.
Needs Playwright (skipped without it)."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8107")
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

JS = """() => {
  const s = state.systems.find(x => /\d\.\d+\.\d+P\d+/.test(String(x.ontapVersion || x.osVersion || '')));
  const real = s ? (String(s.ontapVersion || s.osVersion).match(/9\.\d+\.\d+P\d+/) || [''])[0] : '';
  const ok = _dfFactScan('Upgrade to ' + real + ' now.');
  const bad = _dfFactScan('Upgrade to 9.99.9P99 and see CVE-2031-99999 and NTAP-20990101-0001, demo CVE-2099-1234.');
  const other = state.systems.find(x => x !== s) || state.systems[0];
  other.cases = (other.cases || []).concat([{ id: 'case-fact-test', symptom: 'Customer asked about CVE-2031-88123 affecting AFF systems.' }]);
  _factProv = null;
  const caseOk = _dfFactScan('See CVE-2031-88123 for details.');
  return { real, ok, bad: bad.map(x => x.value), caseOk: caseOk.map(x => x.value) };
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not available")
class FactCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        devlib.start_server()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        ctx = cls.browser.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        page = ctx.new_page()
        page.goto(devlib.URL)
        page.wait_for_function("window.state && state.systems && state.systems.length > 5", timeout=420000)
        cls.r = page.evaluate(JS)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def test_a_value_from_the_data_passes(self):
        self.assertTrue(self.r["real"])
        self.assertEqual(self.r["ok"], [])

    def test_values_with_no_source_are_flagged_and_demo_cves_are_not(self):
        self.assertEqual(sorted(self.r["bad"]), sorted(["9.99.9P99", "CVE-2031-99999", "NTAP-20990101-0001"]))

    def test_a_cve_quoted_in_a_real_support_case_passes(self):
        self.assertEqual(self.r["caseOk"], [])


if __name__ == "__main__":
    unittest.main()
