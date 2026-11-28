"""A name taken from a finding goes into a procedure's commands only when the finding names exactly one such object; with several the command keeps its placeholder and a
note lists them. Needs Playwright (skipped without it)."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8109")
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

JS = r"""() => {
  const sys0 = state.systems.find(s => typeof _platformFamily === 'function' && _platformFamily(s) === 'ontap');
  _DATA_PLAYBOOKS.push({ id: 'test.multi', status: 'approved', family: 'ontap', match: 'zzobjtest', vars: { volume: '[Vv]olume\\s+([A-Za-z0-9_]+)' },
    steps: ['1. volume show -volume {volume}'], sources: [], cause: 'c', impact: 'i', options: [] });
  const run = d => { const pb = _dataPlaybook({ description: d, riskDetail: '', severity: 'High', category: 'x' }, sys0); return pb ? pb.steps.join(' | ') : null; };
  const out = { one: run('zzobjtest volume volA is full'), several: run('zzobjtest volume volA and volume volB are full') };
  _DATA_PLAYBOOKS.pop();
  return out;
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not available")
class ProcedureObjectTests(unittest.TestCase):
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

    def test_one_object_is_filled_in(self):
        self.assertIn("volume show -volume volA", self.r["one"])

    def test_several_objects_keep_the_placeholder_and_are_listed(self):
        s = self.r["several"]
        self.assertIn("volume show -volume <volume>", s)
        self.assertIn("volA", s)
        self.assertIn("volB", s)
        self.assertNotIn("-volume volA", s)


if __name__ == "__main__":
    unittest.main()
