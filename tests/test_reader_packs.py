"""Reader packs: severity setting, systems with no findings are never documented, large estates split by severity, grid never gets a null list.
Needs Playwright (skipped without it)."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8109")
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright is not available")
class ReaderPackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        devlib.start_server()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        ctx = cls.browser.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        cls.page = ctx.new_page()
        cls.errors = []
        cls.page.on("pageerror", lambda e: cls.errors.append(str(e)[:200]))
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

    def test_severity_setting_defaults_to_every_level_and_keeps_one(self):
        r = self.page.evaluate("""() => { localStorage.removeItem('aria_pack_sev'); const a = _packSevGet().join();
          _packSevSet('medium', true); _packSevSet('low', true); _packSevSet('low', false); const b = _packSevGet().join();
          ['critical', 'high', 'medium', 'low'].forEach(v => _packSevSet(v, false)); const c = _packSevGet().join();
          localStorage.removeItem('aria_pack_sev'); return [a, b, c]; }""")
        self.assertEqual(r[0], "critical,high")   # default: critical and high
        self.assertEqual(r[1], "critical,high,medium")
        self.assertEqual(r[2], "critical")   # at least one level always stays on

    def test_worst_level_of_a_system(self):
        r = self.page.evaluate("""() => [_packWorst({ risks: [] }), _packWorst({ risks: [{ severity: 'Low' }, { severity: 'High' }] }),
          _packWorst({ risks: [{ severity: 'medium' }] }), _packWorst({ risks: [], upgrades: { targetVersion: '9.16.1P4' } }), _packWorst({ risks: [], upgrades: { targetVersion: 'Up to Date' } })]""")
        self.assertEqual(r, [None, 1, 2, 3, None])

    def test_groups_run_from_most_to_least_severe_and_keep_clusters_whole(self):
        r = self.page.evaluate("""() => { const mk = (c, sevs) => ({ clusterName: c, customerName: 'X', platformType: 'ONTAP', model: 'AFF', risks: sevs.map(s => ({ severity: s })) });
          const S = []; for (let i = 0; i < 100; i++) S.push(mk('c' + String(i).padStart(3, '0'), i === 57 ? ['critical'] : i < 30 ? ['medium'] : ['high']));
          const g = _packGroups(S, 'T', true); return { n: g.length, firstWorst: g[0].band.worst, firstHas: g[0].clusters.includes('c057'), lastMed: g[g.length - 1].band.counts[2], firstMed: g[0].band.counts[2],
            whole: g.every(x => x.systems.every(s => x.clusters.includes(s.clusterName))), total: g.reduce((a, x) => a + x.systems.length, 0) }; }""")
        self.assertEqual(r["firstWorst"], "critical")
        self.assertTrue(r["firstHas"])
        self.assertGreater(r["lastMed"], r["firstMed"])   # medium findings sink to the last group
        self.assertTrue(r["whole"])
        self.assertEqual(r["total"], 100)

    def test_cover_states_what_was_left_out_and_never_builds_a_null_grid(self):
        r = self.page.evaluate("""() => { window._dlBlob = () => {}; const p = { id: 'X', name: 'Test Pack', who: 'w', purpose: 'p', parts: [['A', 'Part A', 'About A']] };
          const caps = [{ part: p.parts[0], title: 'T', text: '# Part A\\n\\nSomething here.\\n' }];
          const d = _packAssemble(p, caps, 'Cust', { systems: [], clusters: null, skipNone: ['n1'], skipBelow: ['b1', 'b2'], levels: ['critical', 'high'], lastGroup: true, lowRows: [['Medium', 'F', '2', 'b1, b2']] });
          return d.blocks.map(b => b.t + ':' + String(b.text || '').slice(0, 60)); }""")
        joined = "\n".join(r)
        self.assertIn("Checked, nothing to remediate", joined)
        self.assertIn("Below the reporting level", joined)
        self.assertIn("Findings Below the Reporting Level".lower(), joined.lower())

    def test_documents_page_offers_the_severity_choice(self):
        html = self.page.evaluate("() => _renderDocumentsByReader()")
        self.assertIn("Remediate", html)
        self.assertEqual(html.count("_packSevSet("), 4)
        self.assertIsNotNone(self.page.query_selector("#planSevBox"))
        self.page.evaluate("() => { _packSevBox(); }")
        self.assertEqual(self.page.evaluate("() => document.querySelectorAll('#planSevBox input').length"), 4)
        self.assertEqual(self.page.evaluate("() => [...document.querySelectorAll('#planSevBox input:checked')].map(c => c.dataset.sev).join()"), "critical,high")

    def test_floor_note_says_the_recommended_release_is_a_floor_when_other_clusters_run_a_newer_line(self):
        r = self.page.evaluate("""() => [
          _dfFloorNote([{ release: '9.8P21 / 9.12.1P19', target: '9.15.1P21' }, { release: '9.15.1P17', target: '9.15.1P21' }, { release: '9.19.1P4', target: '' }]),
          _dfFloorNote([{ release: '9.15.1P17', target: '9.15.1P21' }, { release: '9.15.1P20', target: '9.15.1P21' }]),
          _dfFloorNote([{ release: '9.19.1P4', target: '' }])]""")
        self.assertIn("fix floor", r[0])
        self.assertIn("not a ceiling", r[0])
        self.assertIn("9.15.1P21", r[0])
        self.assertIn("9.19.1P4", r[0])
        self.assertIn("Interoperability Matrix", r[0])
        self.assertEqual(r[1], "")   # nothing newer is running, nothing to say
        self.assertEqual(r[2], "")

    def test_appliance_controller_rows_say_the_upgrade_is_a_separate_grid_manager_procedure(self):
        r = self.page.evaluate("""() => { const v = { arrays: [{ name: 'a1', appliance: true, role: 'StorageGRID appliance controller', model: 'SG5712', rel: '11.40.3', tgt: '', recText: 'With the StorageGRID upgrade', nvsram: 'x' }, { name: 'a2', appliance: false, role: 'Standalone array', model: 'E2800', rel: '11.90R3', tgt: '', recText: '', nvsram: 'y' }], findings: [] };
          return [_dfApplianceNote(v), _dfApplianceNote({ arrays: [v.arrays[1]] })]; }""")
        # NetApp's page for appliance storage controllers: its own Grid Manager procedure, not part of the StorageGRID software upgrade, and not at the same time as one
        self.assertIn("separate Grid Manager procedure for appliance storage controllers", r[0])
        self.assertNotIn("as part of the StorageGRID upgrade", r[0])
        self.assertIn("not during a StorageGRID upgrade", r[0])
        self.assertEqual(r[1], "")


if __name__ == "__main__":
    unittest.main()
