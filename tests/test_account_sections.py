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
  const bAt = txt.indexOf('Account: Beta Account'); out.sharedUnderBoth = txt.slice(txt.indexOf('Account: Alpha Account'), bAt).indexOf(shared) >= 0 && txt.indexOf(shared, bAt) > bAt;
  out.onlyAUnderB = txt.indexOf(onlyA, bAt) > bAt;
  const nA = sys.filter(s => s.customerName === shared && s.accountId === 'acctA').length, nB = sys.filter(s => s.customerName === shared && s.accountId === 'acctB').length;
  setFilter('CUSTOMER', shared, 'acctB'); out.scopedB = getFilteredSystems(true).length === nB && getFilteredSystems(true).every(s => s.accountId === 'acctB'); out.nB = nB; out.nA = nA; out.title = _custScopeTitle();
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

    def test_one_section_per_account_and_a_shared_customer_appears_under_each(self):
        r = self.r
        self.assertTrue(r["hasA"] and r["hasB"], r)
        self.assertTrue(r["sharedUnderBoth"], r)

    def test_opening_a_customer_from_an_account_shows_only_that_accounts_systems(self):
        r = self.r
        self.assertTrue(r["scopedB"], r)
        self.assertGreater(r["nA"], 0)
        self.assertIn("Beta Account", r["title"])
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

    def test_a_system_merged_from_two_accounts_counts_for_both_by_id_or_by_label(self):
        r = self.page.evaluate("""() => {
          const keep = state.systems, shared = keep.find(s => s.customerName).customerName;
          const mk = (also) => keep.map((s, i) => s.customerName === shared ? Object.assign({}, s, { accountId: 'acct0', accountLabel: 'Big Account', alsoInAccounts: also }) : Object.assign({}, s, { accountId: 'acct0', accountLabel: 'Big Account' }));
          const out = {};
          [['id', ['acct1']], ['label', ['Reseller']]].forEach(([k, also]) => {
            const sys = mk(also).concat([Object.assign({}, keep.find(s => s.customerName !== shared), { serialNumber: 'R-ONLY', customerName: 'Reseller Only Co', accountId: 'acct1', accountLabel: 'Reseller' })]);
            state.systems = sys; _acIdx = null; _sidebarStamp = null; renderSidebarGroups();
            const txt = document.getElementById('sidebarGroupsList').textContent, rAt = txt.indexOf('Account: Reseller');
            out[k] = { sections: _accountList().map(a => a.label).join(','), underReseller: rAt >= 0 && txt.indexOf(shared, rAt) > rAt, owners: _custOwners(shared).slice().sort().join(',') };
          });
          state.systems = keep; _acIdx = null; setFilter('ALL', ''); _sidebarStamp = null; renderSidebarGroups(); return out; }""")
        for k in ("id", "label"):
            self.assertEqual(r[k]["sections"], "Big Account,Reseller", r)
            self.assertTrue(r[k]["underReseller"], r)
            self.assertEqual(r[k]["owners"], "acct0,acct1", r)


if __name__ == "__main__":
    unittest.main()
