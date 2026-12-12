"""The deck's ONTAP upgrade plan colours the Running release: red when it is below the release the cluster is to be upgraded to, green at or above it, no colour when the target is not a release number (run through node on the real decks.js)."""
import json, os, shutil, subprocess, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECKS = os.environ.get('ARIA_DECKS_JS') or os.path.join(ROOT, 'decks.js')
NODE = shutil.which('node')
HARNESS = r"""
const src = require('fs').readFileSync(process.argv[process.argv.length - 1], 'utf8');
const a = src.indexOf('const _vn ='), b = src.indexOf('\n', src.indexOf('const _runTone ='));
if (a < 0 || b < 0) { console.log(JSON.stringify({ missing: true })); process.exit(0); }
const f = new Function('const ver = c => String([...c.vers][0] || "");' + src.slice(a, b) + '; return _runTone;')();
const t = (v, target) => f({ vers: new Set([v]), target });
const why = src.indexOf('Recommended | Why upgrade | Capacity used') > 0 && src.indexOf('_dfUpgradeWhy(_fp.get(') > 0;
const esWhy = src.indexOf('SANtricity OS | Recommended | Why upgrade | Allocated') > 0;
const grid = src.indexOf("bold: k === 0 || !!(r.tones && r.tones[k])") > 0 && src.indexOf("_dkCol(r.tones[k])") > 0;
console.log(JSON.stringify({ why, esWhy, behind: t('9.12.1P5', '9.15.1P12'), same: t('9.15.1P12', '9.15.1P12'), ahead: t('9.16.1', '9.15.1P12'), word: t('9.12.1P5', 'Latest on its line'), latest: t('9.12.1P5', 'Latest 9.15.1 patch'), grid }));
"""
@unittest.skipUnless(NODE, 'node is not installed')
class DeckVersionTones(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = subprocess.run([NODE, '-e', HARNESS, '--', DECKS], capture_output=True, text=True, encoding='utf-8', timeout=60)
        if p.returncode: raise AssertionError(p.stderr[-500:])
        cls.o = json.loads(p.stdout)
    def test_running_release_is_red_below_the_target_and_green_at_or_above(self):
        self.assertFalse(self.o.get('missing'), self.o)
        self.assertEqual((self.o['behind'], self.o['same'], self.o['ahead']), ('bad', 'good', 'good'), self.o)
    def test_no_colour_when_the_target_is_not_a_release_number(self):
        self.assertIsNone(self.o['word'])
        self.assertIsNone(self.o['latest'])
    def test_the_ontap_section_table_has_a_why_upgrade_column(self):
        self.assertTrue(self.o['why'])
    def test_the_eseries_section_table_has_a_why_upgrade_column(self):
        self.assertTrue(self.o['esWhy'])
    def test_the_grid_draws_a_tone_when_the_row_has_one(self):
        self.assertTrue(self.o['grid'])
if __name__ == '__main__':
    unittest.main()
