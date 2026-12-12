"""
test_plan_fold_upgrade.py - Decisions Needed: a finding that an OS upgrade fixes is named in the upgrade item, not remediated a second time.
=========================================================================
Playwright, demo data. The plan listed "Remediate the critical and high E-Series risks" (CVEs that Active IQ says are fixed by an OS upgrade) in 8-30 days
and, as a separate item, "Update SANtricity OS to the recommended release" in 31-90 days: the same work twice, with two dates. The findings whose fix
is an OS upgrade now join the upgrade item of the same unit, which takes the earlier date; findings with another fix (drive firmware) stay in the
remediation item; with no upgrade item nothing moves.

Run via: python tests/run_tests.py  (or directly: python tests/test_plan_fold_upgrade.py)
"""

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


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class PlanFoldUpgradeTests(unittest.TestCase):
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
        cls.page.wait_for_function('() => typeof _stagePending === "undefined" || _stagePending === 0', timeout=300000, polling=1000)   # the staged advisory pass changes what a finding resolves to: wait for it
        cls.page.wait_for_timeout(3000)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def _es(self, behind, third=('HIGH', 'New ESERIES Drive firmware Risk', 'FIRMWARE_UPGRADE')):
        r = self.page.evaluate("""([behind, third]) => {
          const [fwSev, fwTitle, fwAct] = third;
          const alone = state.systems.find(s => _platformFamily(s) === 'eseries' && _eseriesRole(s).kind === 'standalone');
          if (!alone) return { none: true };
          const c = JSON.parse(JSON.stringify(alone)); const tag = (behind ? 'ESFOLDA' : 'ESFOLDB') + fwSev + fwAct.slice(0, 2); c.systemName = c.clusterName = c.hostName = tag; c.serialNumber = tag + 'SN';   // a different name per case: the cluster list is cached by name
          c.customerName = 'Demo Fold Customer'; c.eseriesCapacity = null;
          c.upgrades = behind ? { targetVersion: '11.90R2' } : { targetVersion: 'Up to Date' };
          const mk = (id, sev, desc, act) => ({ riskId: id, severity: sev, description: desc, riskDetail: desc, fixAction: act, fixActionSub: act === 'FIRMWARE_UPGRADE' ? 'DISK' : 'NONE', fixCategory: 'NON_DISRUPTIVE', systemName: c.systemName, serialNumber: c.serialNumber, cveDetails: [], impactArea: 'Security', category: 'Security' });
          c.risks = [mk('F1', 'CRITICAL', 'CVE-2099-0001 Linux Kernel Vulnerability in NetApp Products', 'OS_UPGRADE'), mk('F2', 'HIGH', 'CVE-2099-0002 OpenSSL Vulnerability in NetApp Products', 'OS_UPGRADE'),
                     mk('F3', fwSev, fwTitle, fwAct)];
          const inp = _apDocInputs([c]), plan = _dfActionPlan([c], inp.risks, inp.openCases);
          return { plan: plan.map(p => ({ action: p.action, why: p.why, when: p.when, sev: p.sev, whyItems: p.whyItems || null, whyLead: p.whyLead || '' })) };
        }""", [behind, list(third)])
        if r.get("none"):
            self.skipTest("no standalone E-Series array in the demo data")
        return r["plan"]

    def test_os_and_firmware_findings_move_into_the_upgrade_item_and_it_takes_the_earlier_date(self):
        plan = self._es(True)
        rem = [p for p in plan if p["action"].startswith("Remediate the") and "E-Series" in p["action"]]
        up = [p for p in plan if p["action"].startswith("Update SANtricity OS")]
        self.assertEqual(len(up), 1, plan)
        # firmware ships with the OS and is flashed with the upgrade: no separate remediation step is left for these three findings
        self.assertEqual(rem, [], plan)
        self.assertIn("CVE-2099-0001 Linux Kernel Vulnerability", up[0]["why"])
        self.assertIn("CVE-2099-0002 OpenSSL Vulnerability", up[0]["why"])
        self.assertIn("flashed with the upgrade: New ESERIES Drive firmware Risk", up[0]["why"])
        self.assertEqual(up[0]["when"], "8-30 days")
        self.assertEqual(up[0]["sev"], 1)
        # the findings come as a bullet list for the documents (one long sentence made a run-on paragraph), the full sentence stays in `why`
        self.assertEqual(up[0]["whyItems"][:2], ["CVE-2099-0001 Linux Kernel Vulnerability", "CVE-2099-0002 OpenSSL Vulnerability"], up[0])
        self.assertTrue(up[0]["whyItems"][2].endswith("(firmware, flashed with the upgrade)"), up[0])
        self.assertIn("Active IQ gives this upgrade as the fix for 3 critical and high findings:", up[0]["whyLead"])

    def test_the_upgrade_goes_before_the_other_steps_of_the_same_priority(self):
        plan = self._es(True, third=('CRITICAL', 'A critical configuration risk', 'SW_CONFIG_CHANGE'))   # a critical finding no upgrade fixes: both steps are priority 1
        acts = [p["action"] for p in plan]
        up = next(i for i, a in enumerate(acts) if a.startswith("Update SANtricity OS"))
        rem = next(i for i, a in enumerate(acts) if a.startswith("Remediate the") and "E-Series" in a)
        self.assertEqual(plan[up]["sev"], plan[rem]["sev"])
        self.assertLess(up, rem, acts)

    def _ontap_waves(self, fix_action, tag):
        r = self.page.evaluate("""([fixAction, tag]) => {
          const base = state.systems.find(s => _platformFamily(s) === 'ontap');
          const c = JSON.parse(JSON.stringify(base)); c.systemName = c.clusterName = c.hostName = tag; c.serialNumber = tag + 'SN'; c.customerName = 'Demo Wave Customer';
          c.ontapVersion = c.osVersion = '9.14.1P3'; c.upgrades = { targetVersion: '9.14.1P12' }; c.recommendedOSVersion = '9.14.1P12'; c.swRecMin = '9.14.1P12'; c.swEndOfFullSupport = c.swEndOfLimitedSupport = '2099-01-01'; c.isMetroCluster = false;
          c.risks = [{ riskId: 'H1', severity: 'HIGH', description: 'A high finding in NetApp Products', riskDetail: 'x', fixAction, fixActionSub: 'NONE', fixCategory: 'NON_DISRUPTIVE', systemName: tag, serialNumber: c.serialNumber, cveDetails: [] }];
          const w = _dfUpgradeWaves([c]);
          return { w1: w.wave1.map(x => [x.name, x.reasons]), w2: w.wave2.map(x => x.name) };
        }""", [fix_action, tag])
        return r

    def test_a_cluster_whose_high_finding_the_upgrade_fixes_goes_in_the_first_wave(self):
        r = self._ontap_waves("OS_UPGRADE", "ONWAVEA")
        self.assertEqual([x[0] for x in r["w1"]], ["ONWAVEA"], r)
        self.assertTrue(any("high finding" in t for t in r["w1"][0][1]), r)

    def test_a_high_finding_with_another_fix_does_not_move_the_cluster(self):
        r = self._ontap_waves("SW_CONFIG_CHANGE", "ONWAVEB")
        self.assertEqual(r["w1"], [], r)
        self.assertEqual(r["w2"], ["ONWAVEB"], r)

    def test_a_cloud_volumes_ontap_upgrade_says_console_only_and_a_physical_cluster_does_not(self):
        r = self.page.evaluate("""() => {
          const base = state.systems.find(s => _platformFamily(s) === 'ontap' && !_isCvoSystem(s));
          const mk = (tag, cvo) => { const c = JSON.parse(JSON.stringify(base)); c.systemName = c.clusterName = c.hostName = tag; c.serialNumber = tag + 'SN'; c.customerName = 'Demo Cvo Customer ' + tag;
            if (cvo) { c.platform = c.model = 'CDvM200'; c.hardwareModel = 'CDvM200'; }
            c.ontapVersion = c.osVersion = '9.14.1P3'; c.upgrades = { targetVersion: '9.14.1P12' }; c.recommendedOSVersion = '9.14.1P12'; c.swRecMin = '9.14.1P12'; c.swEndOfFullSupport = c.swEndOfLimitedSupport = '2099-01-01'; c.isMetroCluster = false; c.nodes = undefined;
            c.risks = [{ riskId: 'H1', severity: 'CRITICAL', description: 'A critical finding in NetApp Products', riskDetail: 'x', fixAction: 'OS_UPGRADE', fixActionSub: 'NONE', fixCategory: 'NON_DISRUPTIVE', systemName: tag, serialNumber: c.serialNumber, cveDetails: [] }];
            const inp = _apDocInputs([c]), plan = _dfActionPlan([c], inp.risks, inp.openCases), up = plan.find(p => /^Upgrade the highest-risk ONTAP/.test(p.action));
            const cp = _sysChangePlan(c).steps.find(x => x.kind === 'upgrade');
            return { cvo: _isCvoSystem(c), why: up ? up.why : null, step: cp ? cp.label : null }; };
          return { cvo: mk('CVOA', true), phys: mk('CVOB', false) }; }""")
        self.assertTrue(r["cvo"]["cvo"] and not r["phys"]["cvo"], r)
        self.assertIn("must be upgraded from the NetApp Console only", r["cvo"]["why"] or "", r)
        self.assertIn("System Manager or the ONTAP CLI might affect system stability", r["cvo"]["why"] or "", r)
        self.assertTrue((r["cvo"]["step"] or "").endswith("(from the NetApp Console only)"), r)
        self.assertNotIn("Console", r["phys"]["why"] or "", r)
        self.assertNotIn("Console", r["phys"]["step"] or "", r)

    def test_the_appliance_controller_step_names_the_separate_grid_manager_procedure_and_its_order(self):
        # NetApp's page "Upgrade the SANtricity OS on SG6000 storage controllers with Grid Manager": its own procedure, not during a StorageGRID upgrade or hotfix, the latest hotfix first
        r = self.page.evaluate("""() => {
          const base = state.systems.find(s => _platformFamily(s) === 'eseries' && _eseriesRole(s).kind === 'standalone');
          const c = JSON.parse(JSON.stringify(base)); const t = 'SGAPPCTL1'; c.systemName = c.clusterName = c.hostName = t; c.serialNumber = t + 'SN'; c.customerName = 'Demo Appliance Customer'; c.eseriesCapacity = null;
          c.platformExtras = { parentGrid: 'DEMO-GRID' }; c.upgrades = { targetVersion: 'Up to Date' };
          c.risks = [{ riskId: 'A1', severity: 'CRITICAL', description: 'CVE-2099-0003 Linux Kernel Vulnerability in NetApp Products', riskDetail: 'x', fixAction: 'OS_UPGRADE', fixActionSub: 'NONE', fixCategory: 'NON_DISRUPTIVE', systemName: t, serialNumber: c.serialNumber, cveDetails: [], impactArea: 'Security', category: 'Security' }];
          const inp = _apDocInputs([c]), plan = _dfActionPlan([c], inp.risks, inp.openCases), it = plan.find(p => /appliance controllers/.test(p.action));
          return { role: _eseriesRole(c).kind, why: it ? it.why : null, summary: _rrBase(c, c.risks[0]).summary || '' }; }""")
        self.assertEqual(r["role"], "appliance", r)
        self.assertIn("separate Grid Manager procedure for these controllers", r["why"] or "", r)
        self.assertIn("cannot run during a StorageGRID upgrade or hotfix", r["why"] or "", r)
        self.assertIn("apply the latest StorageGRID hotfix before it", r["why"] or "", r)
        self.assertNotIn("only as part of the StorageGRID upgrade", r["summary"], r)
        self.assertIn("CVE-2099-0003", r["why"] or "", r)   # the SANtricity finding is part of the controller step, not set aside
        self.assertNotIn("choose a StorageGRID release whose release notes", r["summary"], r)   # not on NetApp's page

    def _docs(self, facts):
        return self.page.evaluate("""(facts) => {
          const orig = _dfUpgradeFacts; _dfUpgradeFacts = () => facts;
          try {
            const sys = state.systems.filter(s => _platformFamily(s) === 'ontap').slice(0, 6), risks = [], ups = [], contracts = [];
            _dfUnitInputs(sys, risks, ups, contracts);
            const docs = compileExtendedDeliverables(sys, risks, ups, contracts, [], 'Demo');
            const out = {}; Object.keys(docs).forEach(k => { if (typeof docs[k] === 'string') out[k] = docs[k]; });
            return out;
          } finally { _dfUpgradeFacts = orig; }
        }""", facts)

    FACTS = {"units": 3, "critCleared": 4, "highCleared": 2, "clears": "4 critical and 2 high findings", "critRest": 5, "text": "the OS upgrade of 3 systems, which clears 4 critical and 2 high findings"}

    def test_the_phase_lists_and_checklists_put_the_upgrade_first(self):
        docs = self._docs(self.FACTS)
        text = "\n".join(docs.values())
        # risk remediation brief and solution proposal: phase 1 names the upgrade and counts the remaining critical risks without it
        self.assertIn("Plan and approve the OS upgrade of 3 systems, which clears 4 critical and 2 high findings; 5 other critical risk remediation", text)
        self.assertIn("then the plan for the OS upgrade of 3 systems, which clears 4 critical and 2 high findings, and 5 other critical risk remediation", text)
        self.assertIn("Run the OS upgrade (rolling, one cluster at a time)", text)
        # service report checklist: the upgrade is the first objective, the other critical findings follow, and the old last line is gone
        a, b = text.find("□ Plan the OS upgrade of 3 systems"), text.find("□ Resolve the 5 other critical findings")
        self.assertTrue(0 <= a < b, (a, b))
        self.assertNotIn("Resolve 5 critical finding", text)
        self.assertNotIn("□ Plan OS upgrades for", text)

    def test_without_upgrade_facts_the_phase_lists_are_as_before(self):
        text = "\n".join(self._docs(None).values())
        self.assertIn("Critical risk remediation", text)
        self.assertNotIn("other critical risk remediation", text)
        self.assertIn("□ Plan OS upgrades for", text)

    def test_the_consistency_audit_flags_a_finding_listed_twice_and_an_upgrade_dated_late(self):
        r = self.page.evaluate("""() => {
          const alone = state.systems.find(s => _platformFamily(s) === 'eseries' && _eseriesRole(s).kind === 'standalone');
          if (!alone) return { none: true };
          const c = JSON.parse(JSON.stringify(alone)); const tag = 'ESAUDIT'; c.systemName = c.clusterName = c.hostName = tag; c.serialNumber = tag + 'SN'; c.customerName = 'Demo Audit Customer'; c.eseriesCapacity = null;
          c.upgrades = { targetVersion: '11.90R2' };
          c.risks = [{ riskId: 'A1', severity: 'CRITICAL', description: 'CVE-2099-0001 Linux Kernel Vulnerability in NetApp Products', riskDetail: 'x', fixAction: 'OS_UPGRADE', fixActionSub: 'NONE', fixCategory: 'NON_DISRUPTIVE', systemName: tag, serialNumber: c.serialNumber, cveDetails: [], category: 'Security' }];
          const real = _dfConsistencyAudit([c]).filter(x => /^plan-/.test(x.rule));
          const orig = _dfActionPlan;
          _dfActionPlan = () => [{ lead: true, action: 'Update SANtricity OS to the recommended release', when: '31-90 days', sev: 1, why: 'x. Active IQ gives this upgrade as the fix for 1 critical or high finding: CVE-2099-0001 Linux Kernel Vulnerability.' },
                                 { action: 'Remediate the critical and high E-Series risks', when: '8-30 days', sev: 1, why: '1 finding: CVE-2099-0001 Linux Kernel Vulnerability.' }];
          let stub; try { stub = _dfConsistencyAudit([c]).filter(x => /^plan-/.test(x.rule)); } finally { _dfActionPlan = orig; }
          return { real: real.map(x => x.rule), stub: stub.map(x => x.rule) };
        }""")
        if r.get("none"):
            self.skipTest("no standalone E-Series array in the demo data")
        self.assertEqual(r["real"], [], r)
        self.assertEqual(sorted(r["stub"]), ["plan-finding-listed-twice", "plan-upgrade-after-its-finding"], r)

    def _change_plan(self, tag, target):
        return self.page.evaluate("""([tag, target]) => {
          const base = state.systems.find(s => _platformFamily(s) === 'ontap');
          const c = JSON.parse(JSON.stringify(base)); c.systemName = c.clusterName = c.hostName = tag; c.serialNumber = tag + 'SN'; c.customerName = 'Demo CP Customer';
          c.ontapVersion = c.osVersion = target ? '9.14.1P3' : '9.99.1'; c.swRecMin = target ? '9.14.1P3' : '9.99.1'; c.recommendedOSVersion = target || '9.99.1'; c.upgrades = { targetVersion: target || 'Up to Date' }; c.swEndOfFullSupport = c.swEndOfLimitedSupport = '2099-01-01';   // no target: a release newer than any the reference data lists, so nothing plans a move
          c.risks = [{ riskId: 'FW1', severity: 'HIGH', description: 'Disk firmware is behind', riskDetail: 'x', fixAction: 'FIRMWARE_UPGRADE', fixActionSub: 'DISK', fixCategory: 'NON_DISRUPTIVE', systemName: tag, serialNumber: c.serialNumber, cveDetails: [] }];
          const p = _sysChangePlan(c);
          return p.steps.map(x => [x.kind, x.label]);
        }""", [tag, target])

    def test_the_change_plan_flashes_firmware_with_the_upgrade_and_keeps_a_firmware_only_issue_alone(self):
        with_up = self._change_plan("ONCPA", "9.14.1P12")
        kinds = [k for k, _ in with_up]
        self.assertEqual(kinds[:2], ["upgrade", "firmware"], with_up)      # the upgrade first, the firmware flashed with it
        self.assertTrue(with_up[1][1].endswith("(flashed with the OS upgrade)"), with_up)
        alone = self._change_plan("ONCPB", None)
        self.assertEqual([k for k, _ in alone], ["firmware"], alone)       # a firmware-only issue: the firmware update alone, no OS upgrade step
        self.assertNotIn("flashed", alone[0][1])

    def test_without_an_upgrade_item_nothing_moves(self):
        plan = self._es(False)
        rem = [p for p in plan if p["action"].startswith("Remediate the") and "E-Series" in p["action"]]
        self.assertEqual(len(rem), 1, plan)
        for t in ("Linux Kernel", "OpenSSL", "Drive firmware"):
            self.assertIn(t, rem[0]["why"])
        self.assertFalse([p for p in plan if p["action"].startswith("Update SANtricity OS")], plan)


if __name__ == "__main__":
    unittest.main()
