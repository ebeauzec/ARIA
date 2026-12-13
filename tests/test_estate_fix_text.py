"""
test_estate_fix_text.py - the ranked-cluster table never presents an upgrade that clears nothing as "the change that helps".
==========================================================================================================================
Owner (2026-12-12): a Leadership Brief row read "Upgrade ONTAP to 9.18.1P9 (addresses 0 findings)" for a cluster with two high findings. A planned release move whose count is 0
(the open fixes are on another release line, or none is published) is named as the planned release and the row says what it does not do; a step that does clear findings leads.

Run via: python tests/run_tests.py  (or directly: python tests/test_estate_fix_text.py)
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
class EstateFixTextTests(unittest.TestCase):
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

    def fx(self, plan):
        return self.page.evaluate("p => _eiFixText(p)", plan)

    def test_an_upgrade_that_clears_findings_is_the_change_that_helps(self):
        t = self.fx({"steps": [{"kind": "upgrade", "label": "Upgrade ONTAP to 9.18.1P9", "count": 3}], "remaining": []})
        self.assertEqual(t, "Upgrade ONTAP to 9.18.1P9 (addresses 3 findings)")

    def test_an_upgrade_that_clears_nothing_is_not_presented_as_helping(self):
        t = self.fx({"steps": [{"kind": "upgrade", "label": "Upgrade ONTAP to 9.18.1P9", "count": 0}], "remaining": [{"title": "a"}, {"title": "b"}]})
        self.assertNotIn("addresses 0", t)
        self.assertIn("the planned release", t)
        self.assertIn("clears none of the 2 open findings", t)
        self.assertIn("no change in the plan does", t)

    def test_a_step_that_clears_findings_leads_when_the_upgrade_clears_none(self):
        t = self.fx({"steps": [{"kind": "upgrade", "label": "Upgrade ONTAP to 9.18.1P9", "count": 0}, {"kind": "config", "label": "Configuration changes", "count": 2}], "remaining": []})
        self.assertTrue(t.startswith("Configuration changes (addresses 2 findings); "), t)
        self.assertNotIn("addresses 0", t)
        self.assertNotIn("no change in the plan does", t)

    def test_firmware_flashed_with_the_upgrade_counts_as_what_the_upgrade_clears(self):
        # the firmware ships with the OS (owner rule): an upgrade whose only findings are firmware ones does help, and says so
        t = self.fx({"steps": [{"kind": "upgrade", "label": "Upgrade ONTAP to 9.18.1P9", "count": 0}, {"kind": "firmware", "label": "Update drive firmware to the current release (flashed with the OS upgrade)", "count": 4}], "remaining": []})
        self.assertEqual(t, "Upgrade ONTAP to 9.18.1P9 (addresses 4 findings, all firmware flashed with it)")
        t2 = self.fx({"steps": [{"kind": "upgrade", "label": "Upgrade ONTAP to 9.18.1P9", "count": 2}, {"kind": "firmware", "label": "f", "count": 1}], "remaining": []})
        self.assertEqual(t2, "Upgrade ONTAP to 9.18.1P9 (addresses 3 findings, 1 of them firmware flashed with it)")

    def test_the_fleet_plan_names_firmware_flashed_with_the_upgrade_once(self):
        # a system's own plan puts the suffix on its firmware step when an upgrade is planned; the fleet plan must not put it on again
        r = self.page.evaluate("""() => { const orig = _sysChangePlan, out = [];
          window._sysChangePlan = function (sys) { const p = orig(sys); if (p.steps.some(s => s.kind === 'upgrade') && !p.steps.some(s => s.kind === 'firmware')) p.steps.push({ n: 9, kind: 'firmware', label: 'Update drive firmware to the current release (flashed with the OS upgrade)', count: 1, sev: {}, items: [{ title: 'fw', sev: 'high' }], disruptive: false, why: '' }); return p; };
          try { _fleetChangePlan(state.systems.filter(s => !s.archived)).forEach(c => c.steps.forEach(s => { if (s.kind === 'firmware') out.push(s.label); })); } finally { window._sysChangePlan = orig; }
          return out; }""")
        self.assertTrue(r, "no cluster of the demo fleet has an upgrade planned")
        for lab in r:
            self.assertEqual(lab.count("flashed with the OS upgrade"), 1, lab)

    def test_the_reason_for_an_upgrade_recommendation_is_stated(self):
        why = lambda p: self.page.evaluate("p => _dfUpgradeWhy(p)", p)
        up = lambda n, items=(): {"kind": "upgrade", "count": n, "items": list(items)}
        self.assertEqual(why({"steps": [up(2, [{"sev": "high"}, {"sev": "medium"}])], "oos": False}), "clears 2 findings (1 critical or high)")
        self.assertEqual(why({"steps": [up(0), {"kind": "firmware", "count": 3, "items": []}], "oos": False}), "clears 3 findings")
        self.assertEqual(why({"steps": [up(0)], "oos": True}), "release out of support")
        self.assertEqual(why({"steps": [up(1, [{"sev": "critical"}])], "oos": True}), "release out of support; clears 1 finding (1 critical or high)")
        self.assertEqual(why({"steps": [up(0)], "oos": False}), "Active IQ's recommended release (currency only); no open finding to clear")
        self.assertEqual(why({"steps": [up(0), {"kind": "config", "count": 29, "label": "Configuration changes"}, {"kind": "hardware", "count": 4, "label": "Hardware action"}, {"kind": "workaround", "count": 1, "label": "w"}], "remaining": [{}, {}]}),
                         "Active IQ's recommended release (currency only); the open findings need configuration changes (29), hardware action (4), an interim workaround (1), 2 with no fix at this release")
        self.assertEqual(why(None), "")

    def test_a_release_behind_only_for_currency_is_amber_not_red(self):
        r = self.page.evaluate("""() => {
          const col = why => { const xml = _docxTable([['Cluster', 'Release', 'Recommended', 'Why upgrade'], ['c1', '9.18.1P8HF1', '9.18.1P9', why]], { header: true }); const row = xml.split('</w:tr>')[1]; return row.split('</w:tc>')[1]; };
          return { currency: col("Active IQ's recommended release (currency only); the open findings need configuration changes (3)"), findings: col('clears 2 findings (1 critical or high)') }; }""")
        self.assertIn('92400E', r['currency'])      # amber
        self.assertNotIn('B91C1C', r['currency'])
        self.assertIn('B91C1C', r['findings'])      # red: the upgrade clears findings

    def test_the_drive_firmware_count_in_the_wellness_text_counts_systems_not_drives(self):
        # "N of M systems have downrev HDD/SSD firmware": N is systems with a drive behind (3 here), never the drives behind (30)
        r = self.page.evaluate("""() => { const orig = computeFleetFirmwareSummary;
          window.computeFleetFirmwareSummary = () => ({ driveFwBehind: 30, perSystem: [{ drives: { behind: 5 } }, { drives: { behind: 0 } }, { drives: { behind: 10 } }, { drives: { behind: 15 } }] });
          try { return _realRecommendationCount('DISK_FIRMWARE', []); } finally { window.computeFleetFirmwareSummary = orig; } }""")
        self.assertEqual(r, 3)

    def test_a_ticket_for_an_upgrade_with_no_published_fix_does_not_say_it_closes_zero_findings(self):
        src = self.page.evaluate("() => fetch('/app.js').then(r => r.text())")
        i = src.index("one upgrade that closes several findings")
        block = src[i:i + 3000]
        self.assertIn("moves the system to the planned release;", block)
        self.assertIn("_tkFixed.length ? `closes", block)

    def test_the_systems_of_a_procedure_come_before_why_it_matters_and_the_steps(self):
        # Owner (2026-12-13): "Applies to: 3 systems (listed below)" is followed by the list of systems, then "Why it matters", then the steps
        r = self.page.evaluate("""() => {
          const src = _dfAppendProcedures.toString(), a = src.indexOf("Applies to"), tbl = src.indexOf("'Customer', 'Nodes'"), why = src.indexOf("Why it matters");
          const out = _dfAppendProcedures('DOC\\n', state.systems.filter(s => !s.archived), 'full', true);
          const bad = out.split(/\\nApplies to/).slice(1).filter(b => /\\(listed below\\)/.test(b.split('\\n')[0]) && b.includes('Why it matters') && b.indexOf('| System |') > b.indexOf('Why it matters') && b.indexOf('| System |') >= 0).length;
          return { a, tbl, why, bad }; }""")
        self.assertTrue(0 < r["a"] < r["tbl"] < r["why"], r)
        self.assertEqual(r["bad"], 0, r)

    def test_why_it_matters_is_never_empty_and_step_one_does_not_point_below(self):
        # two demo-named clusters, each with one finding fixed by the same upgrade: the procedure for it must not print an empty "Why it matters"
        r = self.page.evaluate("""() => {
          const mk = n => ({ systemName: n, clusterName: n, serialNumber: 'SN' + n, platform: 'AFF A400', ontapVersion: '9.12.1P5', customerName: 'Demo Customer', nodes: [], risks: [
            { description: 'Demo advisory', severity: 'high', hasPlaybook: true, remediationPlan: { groupKey: 'ONTAP upgrade to 9.15.1P21', steps: ['1. a', '2. b', '3. c'], fullSteps: ['1. a', '2. b', '3. c'], impact: '', advisoryRef: 'CVE-2000-0001' } }] });
          const out = _dfAppendProcedures('DOC\\n', [mk('demoA'), mk('demoB')], 'full', true);
          const i = out.indexOf('Applies to');
          return { out: out.slice(i, i + 1500), has: i >= 0, empty: /Why it matters\\**: *\\n/.test(out), below: /listed per system below/.test(out), order: out.indexOf('| System |') > i && out.indexOf('| System |') < out.indexOf('Why it matters') }; }""")
        self.assertTrue(r["has"], r)
        self.assertFalse(r["empty"], r["out"])
        self.assertFalse(r["below"], r["out"])
        self.assertTrue(r["order"], r["out"])

    def test_no_plan_gives_no_text(self):
        self.assertEqual(self.fx(None), "")
        self.assertEqual(self.fx({"steps": []}), "")


if __name__ == "__main__":
    unittest.main()
