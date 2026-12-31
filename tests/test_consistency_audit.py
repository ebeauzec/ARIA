"""The consistency audit (_dfConsistencyAudit in app.js) finds no statement that contradicts its evidence or another screen on the demo data, and its rules do fire on a
constructed contradiction (a rule that cannot fire is not a check). Also: the nodes of one cluster take one release, and the rollback text does not break a sentence over lines.
Needs Playwright (skipped without it)."""
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8112")
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

JS_DEMO = "async () => { await _ensureDataPlaybooks(); if (typeof _stageEnsure === 'function') await _stageEnsure(null); return _dfConsistencyAudit(state.systems).filter(b => b.rule !== 'fabricpool-unevidenced'); }"
# two nodes of one cluster on different lines, one of them on a line a finding says must be left: both must name the same release
JS_CLUSTER = """async () => { await _ensureDataPlaybooks(); if (typeof _stageEnsure === 'function') await _stageEnsure(null);
  const base = state.systems.find(s => _platformFamily(s) === 'ontap'); if (!base) return null;
  const mk = (name, ver) => Object.assign(JSON.parse(JSON.stringify(base)), { systemName: name, serialNumber: name, ontapVersion: ver, osVersion: ver, customerName: 'ConsistencyTest', clusterName: 'ctest-cluster', cluster: 'ctest-cluster' });
  const read = () => { const a = mk('ctest-01', '9.11.1P7'), b = mk('ctest-02', '9.12.1P6'); state.systems.push(a, b);
    try { const da = _sysDecision(a), db = _sysDecision(b); return { a: da.target && da.target.text, b: db.target && db.target.text, same: _unitOf(a).name === _unitOf(b).name }; } finally { state.systems.pop(); state.systems.pop(); } };
  // the advisory data finishes loading in idle slices: on a busy machine the first read can come before it, so read again until both nodes have a target (at most 60 s)
  let r = read();
  for (let i = 0; i < 120 && !(r.a && r.b); i++) { await new Promise(res => setTimeout(res, 500)); r = read(); }
  return r;
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not available")
class ConsistencyAuditTests(unittest.TestCase):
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

    def test_no_contradiction_on_the_demo_data(self):
        bad = self.page.evaluate(JS_DEMO)
        self.assertEqual(bad, [], bad[:5])

    def test_the_nodes_of_one_cluster_take_one_release(self):
        r = self.page.evaluate(JS_CLUSTER)
        if r is None:
            self.skipTest("no ONTAP demo system")
        self.assertTrue(r["same"])
        self.assertEqual(r["a"], r["b"], r)

    def test_the_audit_has_every_rule(self):
        src = (ROOT / "app.js").read_text(encoding="utf-8")
        body = src[src.index("function _dfConsistencyAudit"):src.index("function _dfEngineAudit")]
        for rule in ("plan-names-other-release", "eseries-plan-other-release", "eseries-procedure-other-release", "storagegrid-plan-other-release", "storagegrid-procedure-other-release", "appliance-own-santricity-plan", "appliance-own-santricity-procedure", "finding-in-two-places", "cleared-above-target", "reason-contradicts-resolution", "release-finding-left-open",
                     "unparsed-fix-release", "cluster-nodes-differ", "fabricpool-unevidenced", "html-in-text", "other-product-in-text", "other-product-source", "finding-category-disagrees-with-platform"):
            self.assertIn("'" + rule + "'", body, rule)

    def test_finding_category_disagrees_with_platform_is_flagged(self):
        # an ONTAP system's own finding categorised as StorageGRID or E-Series/SANtricity has no legitimate explanation: _dataPlaybook's category
        # override (docs/PLAYBOOKS.md "family") and the system's own model-code classification (_platformFamily) disagree with nothing to excuse it
        r = self.page.evaluate("""() => {
          const s = { systemName: 'ctest-ontap-1', platformType: 'ONTAP', platform: 'ONTAP', model: 'AFF A400', ontapVersion: '9.13.1', osVersion: '9.13.1', customerName: 'ConsistencyTest',
            risks: [{ description: 'Disk failed in the grid', category: 'StorageGRID' }] };
          return _dfConsistencyAudit([s]).filter(b => b.rule === 'finding-category-disagrees-with-platform');
        }""")
        self.assertEqual(len(r), 1, r)
        self.assertIn("StorageGRID", r[0]["detail"])

    def test_a_storagegrid_appliances_array_record_keeps_its_grid_category_unflagged(self):
        # Active IQ files a StorageGRID hardware appliance's storage controller as an E-Series system (_eseriesRole: kind 'appliance'); its grid's own
        # findings are pushed onto that same array record with category 'StorageGRID' (applyStorageGridRisks) -- the one legitimate disagreement
        r = self.page.evaluate("""() => {
          const s = { systemName: 'sg-demo-s1', model: 'SG6060', platformType: 'E-SERIES', santricityVersion: '11.70.2', osVersion: '11.70.2', customerName: 'ConsistencyTest',
            platformExtras: { parentGrid: 'GRID1' }, risks: [{ description: 'Fewer than 3 storage nodes', category: 'StorageGRID' }] };
          return _dfConsistencyAudit([s]).filter(b => b.rule === 'finding-category-disagrees-with-platform');
        }""")
        self.assertEqual(r, [], r)

    def test_an_appliance_controller_gets_no_santricity_upgrade_of_its_own(self):
        r = self.page.evaluate("""() => {
          const s = { systemName: 'sg-demo-s1', model: 'SG6060', platformType: 'E-SERIES', santricityVersion: '11.70.2', osVersion: '11.70.2', customerName: 'X', risks: [], upgrades: { targetVersion: '11.90R7', urgency: 'High' } };
          s.platformExtras = { parentGrid: 'GRID1' };
          _unifyUpgradeTargets([s]);
          const rk = { description: 'SANtricity OS has a vulnerability', fixAction: 'OS_UPGRADE', severity: 'high', fixedVersions: [{ displayName: '11.90R7' }] };
          const res = _riskResolution(s, rk), d = _sysDecisionRaw(s);
          return { gm: _gridManagedSan(s), tv: s.upgrades.targetVersion, kind: res.kind, sum: res.summary, dt: d.target };
        }""")
        self.assertTrue(r["gm"])
        self.assertEqual(r["tv"], "Up to Date")
        self.assertNotEqual(r["kind"], "upgrade")
        # NetApp's page for appliance storage controllers: its own Grid Manager procedure, separate from the StorageGRID software upgrade, not at the same time as one
        self.assertIn("separate Grid Manager procedure for appliance storage controllers", r["sum"])
        self.assertIn("separate from the StorageGRID software upgrade", r["sum"])
        self.assertIsNone(r["dt"])
        r2 = self.page.evaluate("""() => { const s = { systemName: 'sg-demo-s1', model: 'SG6060', platformType: 'E-SERIES', santricityVersion: '11.70.2', customerName: 'X', platformExtras: { parentGrid: 'GRID1' }, risks: [] };
          const rk = { description: 'StorageGRID appliance is not running correct E-Series NVSRAM firmware', riskDetail: 'incorrect NVSRAM firmware', severity: 'medium' };
          return { pb: _DATA_PLAYBOOKS.length ? !!_dataPlaybook(rk, s) : null }; }""")
        self.assertIn(r2["pb"], (False, None))

    def test_an_appliance_controller_keeps_every_finding_including_its_santricity_ones(self):
        # NetApp's Grid Manager procedure for appliance storage controllers fixes the SANtricity OS and NVSRAM findings, so they stay findings of the controller (totals, plan); none is set aside
        r = self.page.evaluate("""() => {
          const s = { systemName: 'sg-demo-s1', model: 'SG6060', platformType: 'E-SERIES', santricityVersion: '11.70.2', customerName: 'X', platformExtras: { parentGrid: 'GRID1' },
            risks: [{ description: 'SANtricity OS vulnerability', severity: 'high', fixAction: 'OS_UPGRADE' }, { description: 'Drive failed in pool 1', severity: 'high' }, { description: 'Incorrect NVSRAM firmware', severity: 'medium' }], securityBulletins: [] };
          _applyAdvisoryApplicability([s]); _applyAdvisoryApplicability([s]);
          return { kept: s.risks.map(x => x.description), held: (s.risksGridManaged || []).map(x => x.description) };
        }""")
        self.assertEqual(r["kept"], ["SANtricity OS vulnerability", "Drive failed in pool 1", "Incorrect NVSRAM firmware"])
        self.assertEqual(r["held"], [])

    def test_the_rollback_text_keeps_a_sentence_on_one_line(self):
        # a continuation line that starts with a command word (cluster, storage, volume) is read as a command and set in code type, which cut a sentence in two
        src = (ROOT / "app.js").read_text(encoding="utf-8")
        block = src[src.index("Rollback: if health alerts increase"):]
        block = block[:block.index("`;")]
        for line in block.splitlines()[1:]:
            self.assertFalse(re.match(r"^\s+(cluster|storage|volume|network|vserver|system)\s+(without|that|with|and|or|is|are|can|so)\b", line), line)
        self.assertIn("-from backup -backup <backup-name>", block)


if __name__ == "__main__":
    unittest.main()
