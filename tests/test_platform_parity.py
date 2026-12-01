"""In a scope with ONTAP clusters, StorageGRID grids and E-Series arrays, no platform is left to the general tables: each has its own section in the Management Summary, its
findings reach the priority actions, its configuration checks are in the Configuration Review, the Operational Guidelines say how to upgrade and verify it, and the
E-Series arrays have an assessment report of their own (as the grids do). An ONTAP-only scope is unchanged. Needs Playwright (skipped without it)."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8102")
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

JS = """() => {
  const fam = s => _platformFamily(s) === 'eseries' && _eseriesRole(s).kind === 'appliance' ? 'sg' : _platformFamily(s) === 'storagegrid' ? 'sg' : _platformFamily(s) === 'eseries' ? 'es' : _platformFamily(s) === 'ontap' ? 'on' : 'x';
  const by = {}; state.systems.forEach(s => { const c = by[s.customerName] = by[s.customerName] || { on: 0, sg: 0, es: 0, x: 0, list: [] }; c[fam(s)]++; c.list.push(s); });
  const mixed = Object.keys(by).filter(k => by[k].on && by[k].sg && by[k].es), onlyOn = Object.keys(by).filter(k => by[k].on && !by[k].sg && !by[k].es);
  if (!mixed.length) return { none: true };
  const sys = by[mixed[0]].list.filter(s => fam(s) !== 'x'), inp = _apDocInputs(sys), plan = _dfActionPlan(sys, inp.risks, inp.openCases);
  const ev = _dfESeriesView(sys), gv = _dfStorageGridView(sys), pure = onlyOn.length ? by[onlyOn[0]].list.filter(s => fam(s) === 'on') : [];
  return { summary: compileManagementSummary(sys, 'Mixed'), steps: compileNextStepsMd(sys, 'Mixed'), config: compileConfigReviewMd(sys, 'Mixed'), report: compileESeriesReport(sys, 'Mixed'),
    plan: plan.map(p => p.action), arrays: ev.arrays.map(a => a.name), grids: gv.grids.map(g => g.gridName), onlyOntap: pure.length ? compileManagementSummary(pure, 'Ontap') : '' };
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class PlatformParityTests(unittest.TestCase):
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
        cls.page.wait_for_function("state.systems.some(s => s.storagegridTopology)", timeout=120000)
        cls.r = cls.page.evaluate(JS)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def setUp(self):
        if self.r.get("none"):
            self.skipTest("the demo data has no customer with ONTAP, StorageGRID and E-Series")

    def test_management_summary_has_a_section_for_each_platform(self):
        for h in ("BLOCK AND FILE STORAGE (ONTAP)", "OBJECT STORAGE (STORAGEGRID)", "BLOCK STORAGE (E-SERIES)"):
            self.assertIn(h, self.r["summary"])
        for name in self.r["arrays"] + self.r["grids"]:
            self.assertIn(name, self.r["summary"])

    def test_priority_actions_cover_every_platform(self):
        text = " | ".join(self.r["plan"])
        self.assertIn("StorageGRID", text)
        self.assertIn("E-Series", text)
        self.assertNotIn("No corrective action is required", self.r["steps"].split("## 2.")[0])

    def test_configuration_review_has_a_group_for_each_non_ontap_platform(self):
        self.assertIn("### StorageGRID", self.r["config"])
        self.assertIn("### E-Series", self.r["config"])
        self.assertIn("Where to do it", self.r["config"])

    def test_operational_guidelines_cover_grids_and_arrays_beside_ontap(self):
        self.assertIn("ONTAP upgrade order", self.r["steps"])
        self.assertIn("StorageGRID and E-Series upgrade order", self.r["steps"])
        self.assertIn("Grid Manager", self.r["steps"])
        self.assertIn("SANtricity", self.r["steps"])

    def test_eseries_has_an_assessment_report_with_every_array(self):
        self.assertIn("E-Series Assessment", self.r["report"])
        for name in self.r["arrays"]:
            self.assertIn(name, self.r["report"])

    def test_the_same_array_finding_is_listed_once_and_appliance_capacity_is_the_grids(self):
        r = self.page.evaluate("""() => {
          const alone = state.systems.find(s => _platformFamily(s) === 'eseries' && _eseriesRole(s).kind === 'standalone');
          if (!alone) return { none: true };
          const mk = (tag, i, grid) => { const c = JSON.parse(JSON.stringify(alone)); c.systemName = c.clusterName = c.hostName = tag + i; c.serialNumber = tag + 'SN' + i; c.eseriesCapacity = null; c.clusterCapacityUtilPct = 93.6;
            if (grid) c.platformExtras = Object.assign({}, c.platformExtras, { parentGrid: 'GRID-ONE' }); return c; };
          const run = l => { const inp = _apDocInputs(l), plan = _dfActionPlan(l, inp.risks, inp.openCases); return { plan: plan.filter(p => /E-Series|appliance controller/.test(p.action)).map(p => p.why), titles: _dfESeriesView(l).findings.map(f => f.title) }; };
          return { arrays: run([1, 2, 3].map(i => mk('ESARR', i, false))), appliances: run([1, 2, 3].map(i => mk('SGAPP', i, true))) };
        }""")
        if r.get("none"):
            self.skipTest("no standalone E-Series array in the demo data")
        why = " ".join(r["arrays"]["plan"])
        self.assertEqual(why.count("Allocated capacity above 85%"), 1, why)
        for n in ("ESARR1", "ESARR2", "ESARR3"):
            self.assertNotIn(n, why)   # the Systems row of the decision table names the arrays; the reason does not repeat them after every finding
        self.assertNotIn("Allocated capacity above", " ".join(r["appliances"]["titles"]))

    def test_appliance_controllers_are_counted_apart_from_true_e_series(self):
        r = self.page.evaluate("""() => {
          const alone = state.systems.find(s => _platformFamily(s) === 'eseries' && _eseriesRole(s).kind === 'standalone');
          if (!alone) return { none: true };
          const mk = (tag, i, grid) => { const c = JSON.parse(JSON.stringify(alone)); c.systemName = c.clusterName = c.hostName = tag + i; c.serialNumber = tag + 'SN' + i;
            if (grid) c.platformExtras = Object.assign({}, c.platformExtras, { parentGrid: 'GRID-ONE' }); return c; };
          const l = [mk('ESARR', 1, false), mk('ESARR', 2, false), mk('SGAPP', 1, true), mk('SGAPP', 2, true), mk('SGAPP', 3, true)];
          return { count: _dfScopeCountText(l), badge: getClusters(l).map(u => _unitBadge(u)), label: _dfModelLabel(l[2]) };
        }""")
        if r.get("none"):
            self.skipTest("no standalone E-Series array in the demo data")
        self.assertIn("2 E-Series arrays", r["count"])
        self.assertIn("3 StorageGRID appliance controllers", r["count"])
        self.assertEqual(r["badge"].count("StorageGRID appliance controller"), 3)
        self.assertIn("StorageGRID appliance controller", r["label"])

    def test_active_iq_platform_type_decides_the_family(self):
        r = self.page.evaluate("""() => {
          const base = { systemName: 'X1', serialNumber: 'S1', customerName: 'C', model: 'SG6060' };
          return { es: _platformFamily(Object.assign({}, base, { platformType: 'E-SERIES' })), sg: _platformFamily(Object.assign({}, base, { platformType: 'STORAGEGRID' })),
            esRole: _eseriesRole(Object.assign({}, base, { platformType: 'E-SERIES' })).kind,
            sgSantricity: _platformFamily({ systemName: 'a-sg-st01', serialNumber: 'S2', model: '2806', platformType: 'STORAGEGRID', santricityVersion: '11.90' }),
            sgSantricityRole: _eseriesRole({ systemName: 'a-sg-st01', serialNumber: 'S2', model: '2806', platformType: 'STORAGEGRID', santricityVersion: '11.90' }).kind,
            plain: _eseriesRole({ systemName: 'demo-es-01', serialNumber: 'S3', model: '5700', platformType: 'E-SERIES' }).kind }; }""")
        self.assertEqual(r["es"], "eseries")          # an SG6060 storage controller filed as E-SERIES is not a grid node
        self.assertEqual(r["esRole"], "appliance")
        self.assertEqual(r["sg"], "storagegrid")
        self.assertEqual(r["sgSantricity"], "eseries")  # runs SANtricity on an E-Series model: the appliance's storage controller
        self.assertEqual(r["sgSantricityRole"], "appliance")
        self.assertEqual(r["plain"], "standalone")

    def test_an_ontap_only_scope_is_unchanged(self):
        if not self.r["onlyOntap"]:
            self.skipTest("no ONTAP-only customer in the demo data")
        for h in ("BLOCK AND FILE STORAGE (ONTAP)", "OBJECT STORAGE", "BLOCK STORAGE (E-SERIES)"):
            self.assertNotIn(h, self.r["onlyOntap"])


if __name__ == "__main__":
    unittest.main()
