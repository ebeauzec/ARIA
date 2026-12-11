"""Deck tables and charts shorten a system, cluster or aggregate name in the middle, so two names that differ only at the end stay different (run through node on the real decks.js)."""
import json, os, shutil, subprocess, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECKS = os.environ.get('ARIA_DECKS_JS') or os.path.join(ROOT, 'decks.js')
NODE = shutil.which('node')
HARNESS = r"""
const src = require('fs').readFileSync(process.argv[process.argv.length - 1], 'utf8');
const c = src.indexOf('const _dkClip ='), d = src.indexOf('const _dkN =');
const f = new Function('const _dkTxt = x => String(x == null ? "" : x);' + src.slice(c, d) + '; return { _dkClip, _dkClipName: typeof _dkClipName === "undefined" ? null : _dkClipName };')();
const n1 = 'autodrive-cluster-01_aggr1_n1', n2 = 'autodrive-cluster-01_aggr1_n2';
console.log(JSON.stringify({ hasFn: !!f._dkClipName, a: f._dkClipName ? f._dkClipName(n1, 22) : f._dkClip(n1, 22), b: f._dkClipName ? f._dkClipName(n2, 22) : f._dkClip(n2, 22), short: f._dkClipName ? f._dkClipName('node-01', 22) : '', prose: f._dkClipName ? f._dkClipName('Replace the failed power supply in shelf three now', 20) : '' }));
"""
@unittest.skipUnless(NODE, 'node is not installed')
class DeckNameClip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = subprocess.run([NODE, '-e', HARNESS, '--', DECKS], capture_output=True, text=True, encoding='utf-8', timeout=60)
        if p.returncode: raise AssertionError(p.stderr[-500:])
        cls.o = json.loads(p.stdout)
    def test_names_stay_different_and_within_the_width(self):
        self.assertTrue(self.o['hasFn'])
        self.assertNotEqual(self.o['a'], self.o['b'])
        self.assertLessEqual(len(self.o['a']), 22)
        self.assertTrue(self.o['a'].endswith('n1') and self.o['b'].endswith('n2'))
    def test_short_names_and_sentences_unchanged_in_kind(self):
        self.assertEqual(self.o['short'], 'node-01')
        self.assertNotIn('…' + 'ow', self.o['prose'])
if __name__ == '__main__':
    unittest.main()
