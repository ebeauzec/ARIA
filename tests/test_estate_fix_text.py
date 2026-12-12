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

    def test_no_plan_gives_no_text(self):
        self.assertEqual(self.fx(None), "")
        self.assertEqual(self.fx({"steps": []}), "")


if __name__ == "__main__":
    unittest.main()
