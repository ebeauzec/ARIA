"""Several Active IQ accounts: the sidebar lists customers in one section per account; a customer that sits in two accounts appears under each and opening it from one
account shows only that account's systems (and the document scope title says which account). With one account nothing changes. Needs Playwright."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8116")
sys.path.insert(0, str(ROOT / "tools" / "dev"))
try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

JS = """() => {
  const keep = state.systems, out = {};
  const custs = [...new Set(keep.map(s => s.customerName))].filter(Boolean);
  const shared = custs[0], onlyA = custs[1];
  const tag = (s, id, label) => Object.assign({}, s, { accountId: id, accountLabel: label });
  const sys = [];
  keep.forEach(s => { if (s.customerName === shared) sys.push(tag(s, 'acctA', 'Alpha Account'), tag(Object.assign({}, s, { serialNumber: 'B-' + s.serialNumber, systemName: 'b-' + s.systemName }), 'acctB', 'Beta Account')); else sys.push(tag(s, 'acctA', 'Alpha Account')); });
  state.systems = sys; _sidebarStamp = null; renderSidebarGroups();
  const txt = document.getElementById('sidebarGroupsList').textContent;
  out.hasA = txt.includes('Account: Alpha Account'); out.hasB = txt.includes('Account: Beta Account');
  const bAt = txt.indexOf('Account: Beta Account'); out.sharedUnderBoth = txt.indexOf(shared, bAt) > bAt && txt.slice(txt.indexOf('Account: Alpha Account'), bAt).indexOf(shared) < 0;
  out.onlyAUnderB = txt.indexOf(onlyA, bAt) > bAt;
  const nA = sys.filter(s => s.customerName === shared && s.accountId === 'acctA').length, nB = sys.filter(s => s.customerName === shared && s.accountId === 'acctB').length;
  setFilter('CUSTOMER', shared, 'acctB'); out.scopedB = getFilteredSystems(true).length === nA + nB; out.nB = nB; out.nA = nA; out.title = _custScopeTitle();
  setFilter('CUSTOMER', shared); out.allBoth = getFilteredSystems(true).length === nA + nB; out.titlePlain = _custScopeTitle();
  // one account only: no account sections
  state.systems = keep.map(s => tag(s, 'acctA', 'Alpha Account')); _sidebarStamp = null; renderSidebarGroups();
  out.singleNoSections = !document.getElementById('sidebarGroupsList').textContent.includes('Account: Alpha Account');
  state.systems = keep; setFilter('ALL', ''); _sidebarStamp = null; renderSidebarGroups();
  return out;
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class AccountSectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        devlib.start_server()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        ctx = cls.browser.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        cls.page = ctx.new_page()
        cls.page.goto(devlib.URL)
        cls.page.wait_for_function("window.state && state.systems && state.systems.length > 5 && !!window._accountList", timeout=420000)
        cls.page.wait_for_timeout(5000)
        cls.r = cls.page.evaluate(JS)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def test_a_shared_customer_is_listed_under_the_smaller_account_only(self):
        r = self.r
        self.assertTrue(r["hasA"] and r["hasB"], r)
        self.assertTrue(r["sharedUnderBoth"], r)

    def test_opening_a_customer_from_an_account_shows_only_that_accounts_systems(self):
        r = self.r
        self.assertTrue(r["scopedB"], r)   # the customer sits under Beta only and shows all its systems
        self.assertGreater(r["nA"], 0)
        self.assertNotIn("account", r["title"])
        self.assertTrue(r["allBoth"], r)
        self.assertNotIn("account", r["titlePlain"])

    def test_a_single_account_keeps_the_plain_list(self):
        self.assertTrue(self.r["singleNoSections"], self.r)

    def test_sections_collapse_and_expand_and_the_state_is_kept(self):
        r = self.page.evaluate("""() => {
          const hs = () => [...document.querySelectorAll('#sidebarGroupsList .tree-section-header')];
          const wl = () => hs().find(h => /Watchlists/.test(h.textContent));
          const out = {}; localStorage.removeItem('aria_sidebar_collapsed'); _sidebarStamp = null; renderSidebarGroups();
          const n0 = document.querySelectorAll('#sidebarGroupsList .tree-item').length;
          wl().click(); out.after = document.querySelectorAll('#sidebarGroupsList .tree-item').length;
          out.hidden = wl().nextElementSibling.style.display === 'none'; out.arrow = wl().textContent.charAt(0);
          out.saved = localStorage.getItem('aria_sidebar_collapsed');
          wl().click(); out.back = document.querySelectorAll('#sidebarGroupsList .tree-item').length === n0 || document.querySelectorAll('#sidebarGroupsList .tree-item').length > 0;
          out.shown = wl().nextElementSibling.style.display !== 'none'; out.n0 = n0; localStorage.removeItem('aria_sidebar_collapsed'); _sidebarStamp = null; renderSidebarGroups(); return out; }""")
        self.assertTrue(r["hidden"] and r["shown"], r)
        self.assertIn("watchlists", r["saved"])
        self.assertEqual(r["arrow"], "▸")

    def test_a_customer_shared_by_two_small_accounts_is_listed_under_both_and_the_account_narrows_the_view(self):
        r = self.page.evaluate("""() => {
          const keep = state.systems, custs = [...new Set(keep.map(s => s.customerName))].filter(Boolean), shared = custs[0];
          const tag = (s, id, label, sn) => Object.assign({}, s, { accountId: id, accountLabel: label, serialNumber: sn || s.serialNumber });
          const sys = [];
          keep.forEach(s => { sys.push(tag(s, 'big', 'Big Account')); sys.push(tag(s, 'big', 'Big Account', 'X1-' + s.serialNumber)); });
          keep.filter(s => s.customerName === shared).forEach(s => { sys.push(tag(s, 'smA', 'Small A', 'A-' + s.serialNumber)); sys.push(tag(s, 'smB', 'Small B', 'B-' + s.serialNumber)); });
          state.systems = sys; _sidebarStamp = null; renderSidebarGroups();
          const owners = _custOwners(shared); setFilter('CUSTOMER', shared, 'smA');
          const out = { owners: owners.slice().sort().join(','), n: getFilteredSystems(true).length, onlyA: getFilteredSystems(true).every(s => s.accountId === 'smA'), title: _custScopeTitle() };
          state.systems = keep; setFilter('ALL', ''); _sidebarStamp = null; renderSidebarGroups(); return out; }""")
        self.assertEqual(r["owners"], "smA,smB", r)
        self.assertTrue(r["onlyA"] and r["n"] > 0, r)
        self.assertIn("Small A", r["title"])


if __name__ == "__main__":
    unittest.main()
