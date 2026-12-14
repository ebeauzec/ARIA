"""The imported Active IQ performance report reaches the As-Built section and workbook for the clusters in scope.
Playwright, demo data; the report is put into the page's memory only (nothing is written to data/)."""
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

SETUP = """() => {
  const sys = state.systems.find(s => s.clusterName && _platformFamily(s) === 'ontap');
  const rows = [['2026-12-07T02:00:00', 1000, 100, 300, null], ['2026-12-07T03:00:00', 4000, 200, 600, null], ['2026-12-07T04:00:00', 2000, 900, 100, null]];
  _AIQPERF = { clusters: [{ cluster: sys.clusterName, customer: 'Customer A', hours: 3, start: rows[0][0], end: rows[2][0], peakIops: { value: 4000, at: rows[1][0] }, avgIops: 2333.3, p95Iops: 4000,
    atPeakIops: { inMBs: 200, outMBs: 600, totalMBs: 800, latMs: null }, peakInMBs: { value: 900, at: rows[2][0] }, peakOutMBs: { value: 600, at: rows[1][0] }, peakTotalMBs: { value: 1000, at: rows[2][0] },
    avgTotalMBs: 733.33, atPeakThroughput: { iops: 2000, latMs: null }, avgIoSizeKiB: 330, ioSizeAtPeakIopsKiB: 204.8, rows }], imports: [] };
  return { serial: sys.serialNumber, cluster: sys.clusterName };
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class AsBuiltPerformanceReport(unittest.TestCase):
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

    def test_section_and_workbook_carry_the_report(self):
        r = self.page.evaluate("""(setup) => {
          const info = eval('(' + setup + ')')();
          const sys = state.systems.find(s => s.serialNumber === info.serial);
          const html = _renderAsBuiltSection([sys]);
          let sheets = null; const keep = [window._dlBlob, window._buildXlsx, window._planPick];
          window._buildXlsx = s => { sheets = s; return new Blob(['x']); }; window._dlBlob = () => {}; window._planPick = () => 'SYS:' + info.serial;
          try { downloadAsBuiltXlsx(); } finally { [window._dlBlob, window._buildXlsx, window._planPick] = keep; }
          return { html: html.includes('Performance report from Active IQ') && html.includes('Peak throughput (In + Out)'), sheets: (sheets || []).map(s => s.name),
                   hourly: ((sheets || []).find(s => s.name === 'Performance hourly') || {}).rows, summary: ((sheets || []).find(s => s.name === 'Performance report') || {}).rows }; }""", SETUP)
        self.assertTrue(r["html"], r)
        self.assertIn("Performance report", r["sheets"])
        self.assertIn("Performance hourly", r["sheets"])
        self.assertEqual(len(r["hourly"]), 3)
        self.assertEqual(r["hourly"][1][2:6], [4000, 200, 600, 800])           # IOPS, In, Out, total of the peak hour
        self.assertEqual(r["summary"][0][5], 4000)

    def test_no_report_adds_nothing(self):
        r = self.page.evaluate("""() => { _AIQPERF = { clusters: [], imports: [] }; const sys = state.systems.find(s => s.clusterName && _platformFamily(s) === 'ontap');
          return _renderAsBuiltSection([sys]).includes('Performance report from Active IQ'); }""")
        self.assertFalse(r)


if __name__ == "__main__":
    unittest.main()
