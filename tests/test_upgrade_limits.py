"""Hardware that a release no longer supports (controller model, shelf module, cluster switch) holds the ONTAP target of the cluster below that release,
in the one decision record every screen and document reads. Playwright, demo data, the fleet is changed in page memory only."""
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

CASE = """(setup) => {
  const cases = {};
  const pick = () => state.systems.find(s => s.clusterName && _platformFamily(s) === 'ontap' && s.model && s.ontapVersion);
  const run = (name, mut) => {
    const s = pick(); const keepSerial = s.serialNumber;
    const sib = state.systems.filter(x => x !== s && x.customerName === s.customerName && x.clusterName === s.clusterName);
    sib.forEach(x => { x.__hold = x.clusterName; x.clusterName = x.clusterName + '-other'; });
    try {
      s.ontapVersion = s.osVersion = '9.11.1P10'; s.recommendedOSVersion = '9.19.1P5'; s.upgrades = Object.assign({}, s.upgrades, { targetVersion: '9.19.1P5' }); s.shelves = []; s.switches = []; s.swEndOfLimitedSupport = '2020-01-01';
      s.serialNumber = 'T-' + name; mut(s); _dfLimitMemo = null;
      const d = _sysDecisionRaw(s);
      cases[name] = { ceiling: d.ceiling && d.ceiling.text, target: d.target && d.target.text, blocked: d.blockedTarget && d.blockedTarget.text, past: !!d.pastCeiling, limits: (d.limits || []).map(l => l.kind + ':' + l.from) };
    } finally { s.serialNumber = keepSerial; sib.forEach(x => { x.clusterName = x.__hold; delete x.__hold; }); }
  };
  run('platform', s => { s.model = 'FAS8200'; });
  run('shelf', s => { s.model = 'AFF A800'; s.shelves = [{ moduleHardwareModel: { name: 'IOM6' }, hardwareModel: { name: 'DS2246' } }]; });
  run('switch', s => { s.model = 'AFF A800'; s.switches = [{ type: 'Cluster Interconnect', model: 'NX3132V' }]; });
  run('mgmtSwitchIgnored', s => { s.model = 'AFF A800'; s.switches = [{ type: 'Management', model: 'NX3132V' }]; });
  run('past', s => { s.model = 'FAS8200'; s.ontapVersion = s.osVersion = '9.17.1P2'; });
  run('clean', s => { s.model = 'AFF A800'; });
  return cases;
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class UpgradeLimits(unittest.TestCase):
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
        cls.r = cls.page.evaluate("(s) => eval('(' + s + ')')()", CASE)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def test_platform_holds_the_target_below_its_ceiling(self):
        c = self.r["platform"]
        self.assertEqual(c["ceiling"], "9.17.1", c)
        self.assertEqual(c["blocked"], "9.19.1P5", c)
        self.assertNotEqual(c["target"], "9.19.1P5", c)
        self.assertIn("platform:9.17.1", c["limits"])

    def test_shelf_module_and_switch(self):
        self.assertEqual(self.r["shelf"]["ceiling"], "9.16.1", self.r["shelf"])
        self.assertEqual(self.r["shelf"]["blocked"], "9.19.1P5")
        self.assertEqual(self.r["switch"]["ceiling"], "9.18.1", self.r["switch"])
        self.assertEqual(self.r["mgmtSwitchIgnored"]["limits"], [], self.r["mgmtSwitchIgnored"])

    def test_already_past_the_ceiling_has_no_target(self):
        c = self.r["past"]
        self.assertTrue(c["past"], c)
        self.assertIsNone(c["target"], c)

    def test_the_audit_flags_a_target_above_the_hardware_limit(self):
        r = self.page.evaluate("""() => {
          const s = state.systems.find(x => x.clusterName && _platformFamily(x) === 'ontap' && x.model && x.ontapVersion);
          const keep = [s.model, s.serialNumber]; const real = window._sysDecision;
          try {
            s.model = 'FAS8200'; s.serialNumber = 'T-audit'; _dfLimitMemo = null;
            const ok = _dfConsistencyAudit([s]).filter(b => b.rule === 'target-above-hardware-limit').length;
            window._sysDecision = x => Object.assign({}, real(x), { target: _dfVerParse('9.19.1P5') });
            const bad = _dfConsistencyAudit([s]).filter(b => b.rule === 'target-above-hardware-limit').length;
            return { ok, bad };
          } finally { window._sysDecision = real; s.model = keep[0]; s.serialNumber = keep[1]; _dfLimitMemo = null; }
        }""")
        self.assertEqual(r["ok"], 0, r)
        self.assertGreaterEqual(r["bad"], 1, r)

    def test_roadmap_never_names_a_release_the_hardware_cannot_run(self):
        r = self.page.evaluate("""() => {
          const s = state.systems.find(x => x.clusterName && _platformFamily(x) === 'ontap' && x.model && x.ontapVersion);
          const realD0 = window._sysDecision; const keep = [s.model, s.serialNumber, s.ontapVersion, s.osVersion, s.upgrades, s.shelves, s.recommendedOSVersion, s.switches, s.swEndOfLimitedSupport];
          try {
            s.model = 'FAS2650'; s.serialNumber = 'T-roadmap'; s.ontapVersion = s.osVersion = '9.11.1P10'; s.recommendedOSVersion = '9.15.1P20'; s.shelves = []; s.switches = []; s.swEndOfLimitedSupport = '2020-01-01'; _dfLimitMemo = null;
            s.upgrades = Object.assign({}, s.upgrades, { targetVersion: '9.15.1P20' });
            const realD = window._sysDecision; window._sysDecision = x => Object.assign({}, realD(x), { target: _dfVerParse('9.11.1P20') });
            const u = _dfHeldUpgrade(s, { targetVersion: '9.15.1P20', benefits: 'x' }, '9.11.1P10');
            const ok = _dfHeldUpgrade(Object.assign({}, s, { model: 'AFF A800', serialNumber: 'T-roadmap-2', clusterName: 'T-other-cluster' }), { targetVersion: '9.15.1P20' }, '9.11.1P10');
            s.model = 'FAS8200'; s.ontapVersion = s.osVersion = '9.17.1P2'; _dfLimitMemo = null;
            const past = _dfHeldUpgrade(s, { targetVersion: '9.17.1P5', benefits: 'x' }, '9.17.1P2'), pastLatest = getLatestSupportedVersion(s.platform, s);
            const dd = _sysDecision(s); return { pastHeld: past && past.heldVersion, pastTarget: past && past.targetVersion, pastLatest, dec: dd.target && dd.target.text, lim: _dfUpgradeLimits(s).length, held: u && u.heldVersion, target: u && u.targetVersion, note: u && u.benefits, free: ok && ok.targetVersion };
          } finally { window._sysDecision = realD0; s.model = keep[0]; s.serialNumber = keep[1]; s.ontapVersion = keep[2]; s.osVersion = keep[3]; s.upgrades = keep[4]; s.shelves = keep[5]; s.recommendedOSVersion = keep[6]; s.switches = keep[7]; s.swEndOfLimitedSupport = keep[8]; _dfLimitMemo = null; }
        }""")
        self.assertEqual(r["held"], "9.15.1P20", r)
        self.assertNotEqual(r["target"], "9.15.1P20", r)
        self.assertIn("FAS2650", r["note"], r)
        self.assertEqual(r["free"], "9.15.1P20", r)
        self.assertIsNone(r["pastHeld"], r)                                            # already past the limit: a patch of its own line is allowed
        self.assertEqual(r["pastTarget"], "9.17.1P5", r)
        self.assertTrue(r["pastLatest"].startswith("patches of ONTAP 9.17.1"), r)

    def test_change_plan_words_the_hardware_limit_per_cluster(self):
        r = self.page.evaluate("""() => {
          const P = _dfVerParse, real = window._fleetChangePlan;
          const hw = { ceiling: '9.16.1', text: 'IOM6 x', limits: [{ from: '9.16.1', what: 'IOM6 shelf modules' }, { from: '9.19.1', what: 'AFF A700 controllers' }] };
          const rem = (why) => [{ title: 'CVE test finding', sev: 'medium', fixAt: '9.16.1P9', why }];
          const cl = (name, hwv, why, cur) => ({ name, customer: 'X', nodes: 2, product: 'ONTAP', current: P(cur || '9.12.1P11'), target: P('9.15.1P21'), leaves: false, leaveNote: '', interim: null, openOnInterim: [], oos: false,
            steps: [{ n: 1, kind: 'upgrade', label: 'Upgrade ONTAP to 9.15.1P21', count: 1, sev: {}, items: [], disruptive: false }], remaining: rem(why), clearAt: P('9.16.1P9'), clearCount: 1, recommended: P('9.16.1P16HF2'), recClears: [], hw: hwv, cleared: 1 });
          window._fleetChangePlan = () => [cl('free-cluster', null, 'its fix (9.16.1P9) is above the target release', '9.17.1P1'), cl('held-cluster', hw, 'clearing it needs a release at or above ONTAP 9.16.1, which the hardware of this system does not support: x')];
          try {
            const t = compileChangePlan(state.systems.slice(0, 2), 'Customer A');
            const blocks = t.split('\\n\\n'), opt = blocks.map((l, i) => l.startsWith('**Option for ') ? blocks.slice(i, i + 3).join(' ') : '').filter(Boolean), row = t.split('\\n').find(l => l.includes('CVE test finding'));
            return { optFree: opt.find(l => l.includes('free-cluster')), optHeld: opt.find(l => l.includes('held-cluster')), row, note: _dfHwNoteFor(null, '9.17.1'), below: _dfHwNoteFor(hw, '9.15.1P21') };
          } finally { window._fleetChangePlan = real; }
        }""")
        self.assertNotIn("does not support", r["optFree"], r)
        self.assertNotIn("version parity", r["optHeld"], r)                             # a release the hardware cannot run is no parity target
        self.assertIn("recommended release in Active IQ is 9.16.1P16HF2 (the hardware of this system does not support it", r["optHeld"], r)
        self.assertIn("cannot be installed on this system", r["optHeld"], r)
        self.assertNotIn("AFF A700", r["optHeld"], r)                                   # only the limit that blocks the named release is worded
        self.assertIn("on held-cluster: clearing it needs a release at or above ONTAP 9.16.1", r["row"], r)   # the merged row keeps the reason of the cluster it is true for
        self.assertIn("above the target release", r["row"], r)
        self.assertEqual(r["note"], "", r)
        self.assertEqual(r["below"], "", r)

    def test_no_fix_floor_without_a_finding_that_drives_it(self):
        r = self.page.evaluate("""() => {
          const s = state.systems.find(x => _platformFamily(x) === 'ontap'), real = window._sysFixTarget;
          try {
            window._sysFixTarget = () => ({ product: 'ONTAP', vtext: '9.18.1P9', drivers: [] });
            const none = _dfCriticalHighFixFloor(s);
            window._sysFixTarget = () => ({ product: 'ONTAP', vtext: '9.18.1P9', drivers: [{ advisoryId: 'ntap-20260101-0001' }] });
            const one = _dfCriticalHighFixFloor(s);
            return { none, one: one && one.cveIds.length };
          } finally { window._sysFixTarget = real; }
        }""")
        self.assertIsNone(r["none"], r)       # the card said "0 critical/high CVEs need at least 9.18.1P9"
        self.assertEqual(r["one"], 1, r)

    def test_clean_system_is_untouched(self):
        c = self.r["clean"]
        self.assertEqual(c["limits"], [], c)
        self.assertEqual(c["target"], "9.19.1P5", c)


if __name__ == "__main__":
    unittest.main()
