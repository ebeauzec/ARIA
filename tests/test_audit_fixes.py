"""Fixes from the all-customer audit (5.6.918): StorageGRID appliance controllers stay out of E-Series tables, the E-Series table is omitted when only
appliance controllers are present, the fact check knows the upgrade history, a StorageGRID-only advisory mitigation is not advice for an E-Series system,
and the planning horizon keeps the event in its heading. Needs Playwright (skipped without it)."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8137")
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright is not available")
class AuditFixTests(unittest.TestCase):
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
        cls.page.wait_for_timeout(4000)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def test_inventory_omits_the_table_when_only_appliance_controllers(self):
        r = self.page.evaluate("""() => { const v = { arrays: [{ name: 'SG-CTRL-1', customer: 'X', role: 'StorageGRID appliance controller', model: 'SG5712', rel: '11.90R7', recText: 'With the StorageGRID upgrade', appliance: true, controllers: 2, drives: [], risks: {critical:0,high:0}, nDrives: 0, behind: 0 }], findings: [], standalone: 0, appliance: 1, totals: { controllers: 2, drives: 0, behind: 0, allocTB: 0, totalTB: 0 } };
          const t = _dfESeriesText(v); return { t, inv: t.includes('E-Series Array Inventory'), note: t.includes('1 StorageGRID appliance controller is not listed') }; }""")
        self.assertFalse(r["inv"], r["t"][:300])
        self.assertTrue(r["note"], r["t"][:300])

    def test_inventory_lists_only_true_arrays(self):
        r = self.page.evaluate("""() => { const mk = (n, ap) => ({ name: n, customer: 'X', role: ap ? 'StorageGRID appliance controller' : 'Standalone array', model: 'E5700', rel: '11.90R5', tgt: '', recText: ap ? 'With the StorageGRID upgrade' : '', appliance: ap, controllers: 2, drives: [], risks: {critical:0,high:0}, nDrives: 0, behind: 0 });
          const v = { arrays: [mk('ARRAY-A', false), mk('GRIDCTRL-B', true)], findings: [], standalone: 1, appliance: 1, totals: { controllers: 4, drives: 0, behind: 0, allocTB: 0, totalTB: 0 } };
          const t = _dfESeriesText(v), i = t.indexOf('E-Series Array Inventory'), j = t.indexOf('E-Series Array Status'); return t.slice(i, j); }""")
        self.assertIn("ARRAY-A", r)
        self.assertNotIn("GRIDCTRL-B", r.split("Note:")[0])

    def test_fact_check_accepts_a_release_from_the_upgrade_history(self):
        r = self.page.evaluate("""() => { const s = state.systems[0], keep = s.platformExtras; s.platformExtras = Object.assign({}, keep || {}, { upgradeHistory: [{ date: '2025-01-01', from: '9.98.1P7', to: '9.99.1P3' }] });
          window._factProv = null; try { return _dfFactScan('Last upgrade 9.98.1P7 to 9.99.1P3'); } finally { s.platformExtras = keep; window._factProv = null; } }""")
        self.assertEqual(r, [])

    def test_no_placeholder_in_the_change_plan(self):
        r = self.page.evaluate("() => { const t = compileChangePlan(state.systems, 'All'); return /undefined|NaN|\\[object/.test(t); }")
        self.assertFalse(r)

    def test_risk_measures_read_critical_first(self):
        r = self.page.evaluate("() => ['Medium risks (per node record)', 'Critical risks (per node record)', 'Low risks (per node record)', 'High risks (per node record)'].map(l => ({ label: l })).sort((a, b) => _tmSev(a) - _tmSev(b)).map(m => m.label.split(' ')[0])")
        self.assertEqual(r, ["Critical", "High", "Medium", "Low"])

    def test_appliance_note_does_not_claim_a_section_of_the_same_document(self):
        r = self.page.evaluate("() => _dfApplianceNote({ arrays: [{ appliance: true }, { appliance: true }] })")
        self.assertIn("2 StorageGRID appliance controllers are not listed in this table", r)
        self.assertIn("StorageGRID assessment, not in this document", r)
        self.assertNotIn("covered in the StorageGRID section", r)

    def test_unmatched_appliance_controllers_are_listed_in_the_storagegrid_assessment(self):
        r = self.page.evaluate("""() => { const x = { systemName: 'StorageGRID-ORPHAN01', serialNumber: '100000000001', customerName: 'Test Customer', platformType: 'E-SERIES', model: '2806', santricityVersion: '11.90R7', risks: [] };
          const v = _dfStorageGridView([x]); return { unm: v.unmatchedControllers.map(c => c.name), md: String(compileStorageGridReport([x], 'Test Customer')) }; }""")
        self.assertEqual(r["unm"], ["StorageGRID-ORPHAN01"])
        self.assertIn("StorageGRID-ORPHAN01", r["md"])


if __name__ == "__main__":
    unittest.main()
