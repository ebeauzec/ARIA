"""The home page opens with "Start here" (clusters ranked act now / soon / plan, with the definition of each tier and the one release per line), and the Action Planner has one
Documents page that lists every document and deck by reader. Needs Playwright (skipped without it)."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8108")
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright is not available")
class StartHereDocumentsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        devlib.start_server()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        ctx = cls.browser.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        cls.page = ctx.new_page()
        cls.errors = []
        cls.page.on("pageerror", lambda e: cls.errors.append(str(e)[:200]))
        cls.page.goto(devlib.URL)
        cls.page.wait_for_function("window.state && state.systems && state.systems.length > 5", timeout=420000)
        cls.page.wait_for_timeout(4000)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def test_the_home_page_starts_with_the_ranked_clusters(self):
        self.page.evaluate("() => switchTab('overview')")
        self.page.wait_for_function("document.querySelector('#overviewStartHereCard .ix-tally')", timeout=30000)
        self.page.wait_for_function("document.querySelectorAll('#overviewStartHereCard .ix-row').length >= 1", timeout=60000)   # the ranked rows are filled in after the first paint while the rest of the fleet is prepared
        text = self.page.inner_text("#overviewStartHereCard")
        for word in ("What comes first", "Act now", "Soon", "Plan", "known exploited vulnerability", "One release per line"):
            self.assertIn(word.lower(), text.replace("\n", " ").lower())
        self.assertGreaterEqual(self.page.evaluate("document.querySelectorAll('#overviewStartHereCard .ix-row').length"), 1)

    def test_the_documents_page_lists_every_document_under_a_reader(self):
        html = self.page.evaluate("() => _renderDocumentsByReader()")
        for name in ("Change Plan", "Estate Intelligence", "Management Summary", "CLI Runbook", "Handover Brief", "Security Brief"):
            self.assertIn(name, html)
        self.assertEqual(html.count('class="ix-part"'), 6)
        self.assertGreaterEqual(html.count("ix-doc"), 24)

    def test_change_plan_follows_the_sidebar_customer_not_a_stale_planner_pick(self):
        r = self.page.evaluate("""() => {
          const custs = [...new Set(state.systems.map(s => s.customerName))];
          if (custs.length < 2) return null;
          const [a, b] = custs;
          populateActionPlanSelector();
          document.getElementById('planTargetSelect').value = 'CUST:' + b;
          setFilter('CUSTOMER', a); switchTab('overview');
          document.getElementById('planTargetSelect').value = 'CUST:' + b;   // a stale pick, as left by an earlier visit to the planner
          const sc = _planScopeSystems();
          return { a, title: sc.title, customers: [...new Set(sc.systems.map(s => s.customerName))] };
        }""")
        self.assertIsNotNone(r)
        self.assertEqual(r["customers"], [r["a"]])
        self.assertIn(r["a"], r["title"])

    def test_every_download_scope_follows_the_sidebar_outside_the_planner(self):
        r = self.page.evaluate("""() => {
          const custs = [...new Set(state.systems.map(s => s.customerName))];
          if (custs.length < 2) return null;
          const [a, b] = custs;
          populateActionPlanSelector();
          setFilter('CUSTOMER', a); switchTab('overview');
          document.getElementById('planTargetSelect').value = 'CUST:' + b;
          return { a, pick: _planPick(), title: _planAllTitle(), cust: _plannerCustomerScope(), set: _plannerSetScope(), current: _planBodyIsCurrent() };
        }""")
        self.assertIsNotNone(r)
        self.assertEqual(r["pick"], "ALL")
        self.assertIn(r["a"], r["title"])
        self.assertIsNone(r["cust"])
        self.assertIsNone(r["set"])

    def test_a_stale_planner_pick_on_the_planner_tab_does_not_override_the_sidebar(self):
        r = self.page.evaluate("""() => {
          const custs = [...new Set(state.systems.map(s => s.customerName))];
          if (custs.length < 2) return null;
          const [a, b] = custs;
          populateActionPlanSelector();
          switchTab('plan');
          state.activeFilterType = 'CUSTOMER'; state.activeFilterValue = a;   // a sidebar change that did not reset the picker
          document.getElementById('planTargetSelect').value = 'CUST:' + b;
          const sc = _planScopeSystems();
          return { a, customers: [...new Set(sc.systems.map(s => s.customerName))], shown: document.getElementById('planTargetSelect').value };
        }""")
        self.assertIsNotNone(r)
        self.assertEqual(r["customers"], [r["a"]])
        self.assertEqual(r["shown"], "ALL")

    def test_no_page_errors(self):
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
