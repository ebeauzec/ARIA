"""
test_switch_version_colors.py - switch firmware and RCF versions are colour coded in the switch table.
======================================================================================================
Playwright, demo data. Owner request (2026-12-12): in the large tables, a version that is fine is green and a version below the recommended release is red.
  * Firmware: green at or above the baseline AutoTAM keeps for the switch family, red below it, no colour when not assessed.
  * RCF: AutoTAM holds no recommended-RCF list, so a switch is compared only with the newest RCF applied on a switch of the same model in the scope:
    green for the newest, amber (never red: it is not a verdict on the recommended RCF) for an older one, no colour when the model has one RCF version only.
  * The Word table colours a cell by what it says (_dxSentiment); the text form carries the words, so text, deck and Word agree.

Run via: python tests/run_tests.py  (or directly: python tests/test_switch_version_colors.py)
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
class SwitchVersionColorTests(unittest.TestCase):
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

    def test_word_tables_colour_a_current_version_against_its_recommended_one(self):
        # Word table: Current/Recommended pairs of any large table (drive firmware, SANtricity OS, ONTAP upgrades) are coloured by the comparison of the two cells in the row
        r = self.page.evaluate("""() => {
          const xml = _docxTable([['Array', 'SANtricity OS', 'Recommended', 'Note'], ['a1', '11.80.1', '11.90R2', 'x'], ['a2', '11.90R2', '11.90R2', 'x'], ['a3', 'Up to Date', '11.90R2', 'x'], ['a4', '9.12.1P5, 9.13.1', '9.14.1', 'x']], { header: true });
          const row = i => (xml.split('</w:tr>')[i] || '');
          const has = (i, col) => row(i).split('</w:tc>')[1].includes('w:val="' + col + '"');
          return { behind: has(1, 'B91C1C'), atTarget: has(2, '166534'), word: has(3, 'B91C1C'), list: has(4, 'B91C1C') || has(4, '166534') }; }""")
        self.assertTrue(r["behind"], r)
        self.assertTrue(r["atTarget"], r)
        self.assertFalse(r["word"], r)              # a word where a version belongs is never judged as behind
        self.assertFalse(r["list"], r)              # a list of versions is not judged

    def test_excel_sheet_colours_a_version_below_its_recommended_one(self):
        r = self.page.evaluate("""() => {
          const xml = _xlsxSheetXml(['System', 'OS Version', 'Recommended OS'], [['s1', '9.12.1P5', '9.15.1P12'], ['s2', '9.15.1P12', '9.15.1P12'], ['s3', 'Up to Date', '9.15.1P12']]);
          const cell = ref => (xml.match(new RegExp('<c r="' + ref + '"[^>]*>')) || [''])[0];
          return { behind: cell('B2'), ok: cell('B3'), word: cell('B4'), styles: _buildXlsx.toString().includes('FFDCFCE7') }; }""")
        self.assertIn('s="3"', r["behind"], r)
        self.assertIn('s="2"', r["ok"], r)
        self.assertNotIn(' s="', r["word"], r)
        self.assertTrue(r["styles"], r)

    def test_link_and_port_states_are_green_when_up_and_red_when_down_in_word_and_on_screen(self):
        r = self.page.evaluate("""() => {
          const k = (t, h) => { const s = _dxSentiment(t, h || 'Port state'); return s === _DX_SENT.good ? 'good' : s === _DX_SENT.bad ? 'bad' : null; };
          const css = st => _cabStateStyle(st);
          return { word: ['UP', 'online', 'auto-25g_cr-fd-up', 'Link up', 'normal'].map(x => k(x)), wordBad: ['OFFLINE (hard)', 'down', 'auto-unknown-fd-down', 'Link down', 'Disabled', 'failed'].map(x => k(x)),
                   neutral: [k('not reported'), k('Back-up'), k('Follow-up')], screen: [css('UP'), css('auto-1000t-fd-up'), css('OFFLINE (hard)'), css('auto-unknown-fd-down'), css('not reported')] }; }""")
        self.assertEqual(set(r["word"]), {"good"}, r)
        self.assertEqual(set(r["wordBad"]), {"bad"}, r)
        self.assertEqual(r["neutral"], [None, None, None], r)       # a word that only ends in "up" is not a port state
        self.assertIn("status-normal", r["screen"][0]); self.assertIn("status-normal", r["screen"][1])
        self.assertIn("status-critical", r["screen"][2]); self.assertIn("status-critical", r["screen"][3])
        self.assertEqual(r["screen"][4], "")

    def test_excel_colours_a_release_behind_only_for_currency_amber_and_has_a_reason_column(self):
        r = self.page.evaluate("""() => {
          const xml = _xlsxSheetXml(['System', 'OS Version', 'Recommended OS', 'Why Upgrade'], [['s1', '9.18.1P8HF1', '9.18.1P9', "Active IQ's recommended release (currency only); the open findings need configuration changes (3)"], ['s2', '9.12.1P5', '9.15.1P12', 'clears 2 findings (1 critical or high)']]);
          const cell = ref => (xml.match(new RegExp('<c r="' + ref + '"[^>]*>')) || [''])[0];
          return { currency: cell('B2'), findings: cell('B3'), hdr: _buildXlsx.toString().includes('FFFEF3C7') }; }""")
        self.assertIn('s="4"', r["currency"], r)       # amber
        self.assertIn('s="3"', r["findings"], r)       # red
        self.assertTrue(r["hdr"], r)

    def test_rcf_is_compared_only_among_switches_of_one_model(self):
        r = self.page.evaluate("""() => {
          const mk = (model, rcf) => ({ model, rcf });
          const a = mk('N9K-C9336C-FX2', 'RCF NX9336C-FX2 v1.12a 1-CLUSTER'), b = mk('N9K-C9336C-FX2', 'RCF NX9336C-FX2 v1.13 1-CLUSTER'), c = mk('N9K-C9336C-FX2', 'RCF NX9336C-FX2 v1.12 1-CLUSTER'),
                d = mk('NX3232C', 'RCF NX3232C v2.1 1-CLUSTER'), e = mk('NX3232C', ''), f = mk('NX3232C', 'no version');
          const m = _dfSwRcfStates([a, b, c, d, e, f]), g = x => m.has(x) ? m.get(x) : null;
          return { a: g(a), b: g(b), c: g(c), d: g(d), e: g(e), f: g(f) }; }""")
        self.assertEqual(r["b"], {"s": "newest"}, r)
        self.assertEqual(r["a"], {"s": "older", "newest": "v1.13"}, r)
        self.assertEqual(r["c"], {"s": "older", "newest": "v1.13"}, r)
        for k in ("d", "e", "f"):                       # one RCF version on the model, or none that can be read: nothing is claimed
            self.assertIsNone(r[k], r)

    def test_word_colours_a_version_by_what_it_says(self):
        r = self.page.evaluate("""() => { const f = (t) => { const x = _dxSentiment(t, 'Firmware and check'); return x ? x.fill + '/' + x.color : null; };
          return { ok: f('NX-OS 10.3(5): At or above the 9.3(12) baseline'), low: f('NX-OS 9.2(4): Below the 9.3(12) baseline (running 9.2(4))'), na: f('NX-OS 9.3(13): Not assessed: no firmware baseline is held for this switch'),
                   rn: f('RCF NX9336C-FX2 v1.13 1-CLUSTER (newest RCF applied on this model in scope)'), ro: f('RCF NX9336C-FX2 v1.12a 1-CLUSTER (older than RCF v1.13 in scope)'), plain: f('RCF NX9336C-FX2 v1.12a 1-CLUSTER'),
                   good: JSON.stringify(_DX_SENT.good), bad: JSON.stringify(_DX_SENT.bad), cau: JSON.stringify(_DX_SENT.caution) }; }""")
        g, b, c = (self.page.evaluate("() => [_DX_SENT.good, _DX_SENT.bad, _DX_SENT.caution].map(x => x.fill + '/' + x.color)"))
        self.assertEqual(r["ok"], g, r)
        self.assertEqual(r["rn"], g, r)
        self.assertEqual(r["low"], b, r)
        self.assertEqual(r["ro"], c, r)
        self.assertIsNone(r["na"], r)                   # not assessed: no colour
        self.assertIsNone(r["plain"], r)                # an RCF nothing is compared with: no colour

    def test_the_text_form_names_where_each_rcf_stands(self):
        txt = self.page.evaluate("""() => {
          const orig = _dfSwitchInventory; _dfSwitchInventory = () => ({ n: 2, systemsWithSw: 1, mon: 2, disc: 0, conn: 0, behind: [], currentFw: [], notAssessed: [], weak: [], snmpReported: 0, ontapNoSw: 0, expired: [], soon: [], noRcf: [], byModel: {},
            list: [{ name: 'sw-a', vendor: 'Cisco', model: 'N9K-C9336C-FX2', type: 'Cluster Interconnect', fw: 'NX-OS 10.3(5)', check: { status: 'current', text: 'At or above the 9.3(12) baseline' }, rcf: 'RCF NX9336C-FX2 v1.12a 1-CLUSTER', source: 'Monitored (CSHM)', snmpLabel: 'SNMPv2c', clusters: new Set(['c1']), monitored: true },
                   { name: 'sw-b', vendor: 'Cisco', model: 'N9K-C9336C-FX2', type: 'Cluster Interconnect', fw: 'NX-OS 10.5(5)', check: { status: 'current', text: 'At or above the 9.3(12) baseline' }, rcf: 'RCF NX9336C-FX2 v1.13 1-CLUSTER', source: 'Monitored (CSHM)', snmpLabel: 'SNMPv2c', clusters: new Set(['c2']), monitored: true }] });
          try { return _dfSwitchInventoryText([]); } finally { _dfSwitchInventory = orig; } }""")
        self.assertIn("(older than RCF v1.13 in scope)", txt)
        self.assertIn("(newest RCF applied on this model in scope)", txt)


if __name__ == "__main__":
    unittest.main()
