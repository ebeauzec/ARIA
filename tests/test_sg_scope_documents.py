"""A scope that holds only StorageGRID grids (and their E-Series controllers) must not be given ONTAP commands or an ONTAP upgrade order,
and the Management Summary must say how the grids stand. Needs Playwright (skipped without it)."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8096")
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

JS = """() => {
  const all = state.systems.filter(s => _platformFamily(s) === 'storagegrid'), by = {};
  all.forEach(s => { (by[s.customerName] = by[s.customerName] || []).push(s); });
  const cust = Object.keys(by).sort((x, y) => _dfStorageGridView(by[y]).grids.length - _dfStorageGridView(by[x]).grids.length)[0];   // the customer whose grids have a topology
  const sg = by[cust];
  return { steps: compileNextStepsMd(sg, 'Grid customer'), summary: compileManagementSummary(sg, 'Grid customer'), n: sg.length };
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class SgScopeTests(unittest.TestCase):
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
        cls.page.wait_for_function("state.systems.some(s => s.storagegridTopology)", timeout=120000)   # the demo grids with a topology load after the first systems
        cls.r = cls.page.evaluate(JS)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def test_grid_only_operational_guidelines_have_no_ontap_commands(self):
        self.assertGreater(self.r["n"], 0)
        for cmd in ("cluster show", "storage failover", "snapmirror show", "cluster image", "revert-to", "ONTAP upgrade order"):
            self.assertNotIn(cmd, self.r["steps"])
        self.assertIn("Grid Manager", self.r["steps"])

    def test_management_summary_has_an_object_storage_section(self):
        self.assertIn("OBJECT STORAGE (STORAGEGRID)", self.r["summary"])
        self.assertIn("Lowest health score", self.r["summary"])


if __name__ == "__main__":
    unittest.main()
