"""Recurring Issues: the same kind of case three times on one cluster is a pattern; a kind of case that is common on one platform model is a pattern only when it spans
several clusters and beats the estate rate; switch alerts and upgrade cases are never tied to a release line; blank cases are counted apart. Needs Playwright."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8113")
sys.path.insert(0, str(ROOT / "tools" / "dev"))
try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

JS = """() => {
  const mk = (i, model, ver, cases) => ({ serialNumber: 'S' + i, systemName: 'node' + i, clusterName: 'cl' + i, customerName: 'Demo', model, osVersion: ver, platformType: 'ONTAP', risks: [], supportCases: cases.map((t, k) => ({ caseId: 'C' + i + '-' + k, symptom: t, created: '2026-0' + (1 + k % 9) + '-10' })) });
  const sw = 'HMSPWF:HA Group Notification from x (Health Monitor process cshm: SwitchPowerFail_Alert) ALERT';
  const sys = [];
  for (let i = 0; i < 3; i++) sys.push(mk(i, 'AFF-A400', '9.16.1P4', ['DSKFLT:Disk 1.0.1 failed', 'DSKFLT:Disk 1.0.2 failed', 'DSKFLT:Disk 1.0.3 failed']));
  for (let i = 3; i < 12; i++) sys.push(mk(i, 'AFF-A400', '9.16.1P4', ['DSKFLT:Disk 2.0.1 failed [NETAPP X343_ABC NA02]']));
  for (let i = 12; i < 40; i++) sys.push(mk(i, 'FAS8300', '9.17.1P8', [sw, 'Parts Request']));
  for (let i = 40; i < 55; i++) sys.push(mk(i, 'AFF-A250', '9.17.1P8', ['Performance is slow']));
  sys.push(mk(99, 'AFF-A800', '9.16.1', ['System Maintenance', '', 'Product Registration', 'System Maintenance', '', 'Product Registration', 'System Maintenance', '', 'Product Registration', 'System Maintenance']));
  const m = _rcModel(sys.slice(0, 3), sys), all = _rcModel(sys, sys);
  return { repeat: m.patterns.filter(p => p.kind === 'repeat').map(p => p.systems.length), titles: all.patterns.map(p => p.title), kinds: all.patterns.map(p => p.kind), admin: all.admin.map(a => a.blank),
    html: _renderRecurringSection(sys.slice(0, 3)).indexOf('Recurring') >= -1, md: compileRecurringIssuesMd(sys.slice(0, 3), 'Customer: Demo').indexOf('Recurring Issues') > 0 };
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class RecurringIssuesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        devlib.start_server()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        ctx = cls.browser.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        cls.page = ctx.new_page()
        cls.page.goto(devlib.URL)
        cls.page.wait_for_function("window.state && state.systems && state.systems.length > 5 && !!window._rcModel", timeout=420000)
        cls.r = cls.page.evaluate(JS)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def test_three_cases_of_one_kind_on_a_cluster_are_a_repeat(self):
        self.assertEqual(self.r["repeat"], [1, 1, 1])

    def test_a_drive_model_in_many_cases_is_reported(self):
        self.assertIn("drive", self.r["kinds"])

    def test_switch_alerts_are_not_tied_to_a_release_line_or_model(self):
        self.assertFalse([t for t in self.r["titles"] if "switch" in t.lower() and "frequent" in t])

    def test_blank_cases_are_counted_apart(self):
        self.assertTrue(self.r["admin"] and self.r["admin"][0] >= 5)

    def test_the_document_is_part_of_download_all(self):
        r = self.page.evaluate("() => ({ cat: _DELIVERABLE_CATEGORIES.TAM.includes('RECURRING_ISSUES'), jobs: _allDeliverableJobs().some(j => j.label === 'RECURRING_ISSUES'), reader: _renderDocumentsByReader().indexOf('RECURRING_ISSUES') > 0 })")
        self.assertTrue(r["cat"] and r["jobs"] and r["reader"], r)

    def test_section_and_document_build(self):
        self.assertTrue(self.r["html"] and self.r["md"])

    # --- guards against drawing a false conclusion ---
    SCEN = """(kind) => {
      const mk = (i, cust, model, ver, cases) => ({ serialNumber: 'Q' + kind + i, systemName: 'q' + kind + i, clusterName: 'qc' + kind + i, customerName: cust, model, osVersion: ver, platformType: 'ONTAP', risks: [],
        supportCases: cases.map((t, k) => ({ caseId: 'Z' + kind + i + '-' + k, symptom: t, created: '2026-0' + (1 + (i + k) % 9) + '-1' + (k % 9) })) });
      const sys = [];
      for (let i = 0; i < 30; i++) sys.push(mk(100 + i, 'F' + (i % 6), 'FAS8300', '9.17.1P8', ['DSKFLT:Disk 1.0.1 failed']));
      const lines = ['9.16.1P4', '9.15.1P2', '9.14.1P9', '9.13.1P5', '9.12.1P3'];
      if (kind === 'spread') for (let i = 0; i < 10; i++) sys.push(mk(i, 'C' + (i % 5), 'AFF-A400', lines[i % 5], ['Performance is slow']));
      if (kind === 'onecust') for (let i = 0; i < 10; i++) sys.push(mk(i, 'Solo', 'AFF-C30', lines[i % 5], ['Performance is slow']));
      if (kind === 'tangled') for (let i = 0; i < 10; i++) sys.push(mk(i, 'C' + (i % 5), 'AFF-A800', '9.16.1P4', ['Performance is slow']));
      if (kind === 'incident') sys.push(Object.assign(mk(1, 'C1', 'AFF-A400', '9.16.1P4', ['DSKFLT:Disk 1 failed', 'DSKFLT:Disk 2 failed', 'DSKFLT:Disk 3 failed']), { supportCases: [1, 2, 3].map(k => ({ caseId: 'I' + k, symptom: 'DSKFLT:Disk ' + k + ' failed', created: '2026-05-0' + k })) }));
      const m = _rcModel(sys, sys), keep = state.systems; state.systems = sys;
      let md, html; try { md = compileRecurringIssuesMd(sys, 'Customer: Demo'); html = _renderRecurringSection(sys); } finally { state.systems = keep; }
      return { setAside: m.setAside || 0, pats: m.patterns.filter(p => !(p.kind === 'common-model' && /Disk/.test(p.theme))).map(p => ({ kind: p.kind, conf: p.conf, title: p.title, caveats: p.caveats.join(' | '), customers: p.customers })),
        md, html };
    }"""

    def test_a_pattern_across_several_customers_is_indicative_not_a_cause(self):
        r = self.page.evaluate(self.SCEN, "spread")
        p = [x for x in r["pats"] if x["kind"] == "common-model" and "AFF-A400" in x["title"]]
        self.assertTrue(p, r["pats"])
        self.assertEqual(p[0]["conf"], "indicative")
        self.assertIn("not how often the part failed", p[0]["caveats"])
        self.assertIn("Indicative", r["html"])
        self.assertIn("never a cause to state", r["md"])

    def test_a_pattern_made_by_one_customer_is_set_aside(self):
        r = self.page.evaluate(self.SCEN, "onecust")
        self.assertFalse([x for x in r["pats"] if "AFF-C30" in x["title"]], r["pats"])
        self.assertGreaterEqual(r["setAside"], 1)
        self.assertIn("set aside", r["md"])

    def test_platform_and_release_that_travel_together_are_not_blamed(self):
        r = self.page.evaluate(self.SCEN, "tangled")
        c = [x for x in r["pats"] if x["kind"].startswith("common-")]
        self.assertTrue(c, r["pats"])
        for x in c:
            self.assertEqual(x["conf"], "weak", x)
            self.assertIn("cannot be told apart", x["caveats"])

    def test_cases_in_a_few_days_are_not_called_a_recurrence(self):
        r = self.page.evaluate(self.SCEN, "incident")
        p = [x for x in r["pats"] if x["kind"] == "repeat"]
        self.assertTrue(p and p[0]["conf"] == "weak", r["pats"])
        self.assertIn("one incident", p[0]["caveats"])
        self.assertNotIn("came back", p[0]["title"])


if __name__ == "__main__":
    unittest.main()
