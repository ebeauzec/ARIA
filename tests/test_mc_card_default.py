"""Technical Audit: the MetroCluster card shows for a selection that holds MetroCluster systems even when the node picked by default is not one (a StorageGRID or standalone
cluster node first in the list hid it); a node the user clicks still scopes the card. Playwright, demo data, state changed in page memory only."""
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

CASE = """() => {
  const ont = state.systems.filter(s => _platformFamily(s) === 'ontap');
  if (ont.length < 2) return { skip: true };
  const mc = ont[0], non = ont[1], was = [mc.isMetroCluster, non.isMetroCluster];
  mc.isMetroCluster = true; non.isMetroCluster = false;
  const card = document.getElementById('tamMetroClusterCard'), o = {};
  try {
    const sel = [non, mc];
    state.activeVisualizerNodeSerial = non.serialNumber; state.activeVisualizerNodeAuto = true;
    card.style.display = 'none'; _syncMetroClusterCard(sel, null); o.auto = card.style.display;
    card.style.display = 'none'; _syncMetroClusterCard(sel, non); o.clickedNonMc = card.style.display;
  } finally { mc.isMetroCluster = was[0]; non.isMetroCluster = was[1]; }
  return o;
}"""


@unittest.skipUnless(sync_playwright, "playwright is not installed")
class T(unittest.TestCase):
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

    def test_default_node_does_not_hide_the_card(self):
        r = self.page.evaluate(CASE)
        if r.get("skip"):
            self.skipTest("the demo fleet has fewer than two ONTAP systems")
        self.assertEqual(r["auto"], "block", r)
        self.assertEqual(r["clickedNonMc"], "none", r)

    def test_the_source_marks_the_default_node(self):
        src = (Path(__file__).parent.parent / "app.js").read_text(encoding="utf-8")
        self.assertIn("state.activeVisualizerNodeAuto ? null :", src)
        self.assertIn("state.activeVisualizerNodeAuto = false;", src)


if __name__ == "__main__":
    unittest.main()
