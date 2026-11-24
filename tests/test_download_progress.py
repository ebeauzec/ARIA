"""A long download (Download All, a tab's zip) shows a progress panel: the file being made, how many are done, the elapsed time and a bar. It is gone when the zip
is ready (the Save panel takes its place) or when the run fails. Needs Playwright (skipped without it)."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8103")
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

JS = """async () => {
  const seen = [], wait = ms => new Promise(r => setTimeout(r, ms));
  const jobs = ['RISK_ONE', 'deck exec', 'planner section 6'].map(l => ({ label: l, run: () => { const p = document.getElementById('dlProgressPanel'); seen.push(p ? p.innerText : null);
    window.__dlCollect.push({ name: l.replace(/\\W+/g, '_') + '.txt', blob: new Blob(['x']) }); } }));
  window.__dlFmtOverride = 'docx';
  const p = _downloadBatchZip(jobs, 'Test Download.zip');
  await wait(20);
  const early = document.getElementById('dlProgressPanel') ? document.getElementById('dlProgressPanel').innerText : null;
  await p;
  return { seen, early, after: !!document.getElementById('dlProgressPanel'), ready: !!document.getElementById('dlReadyPanel') };
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class DownloadProgressTests(unittest.TestCase):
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

    def test_panel_names_each_file_while_it_is_made(self):
        seen = self.r["seen"]
        self.assertEqual(len(seen), 3)
        for i, text in enumerate(seen):
            self.assertIsNotNone(text)
            self.assertIn("Making file %d of 3" % (i + 1), text)
        self.assertIn("Deck exec", seen[1])
        self.assertIn("Planner section 6", seen[2])

    def test_panel_is_shown_at_once_and_replaced_by_the_save_panel(self):
        self.assertIn("Preparing Test Download", self.r["early"])
        self.assertFalse(self.r["after"])
        self.assertTrue(self.r["ready"])


if __name__ == "__main__":
    unittest.main()
