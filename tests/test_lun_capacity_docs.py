"""The documents' LUN capacity block (_dfLunCapacityMd) and the growth text, run from the real app.js through node."""
import json, os, shutil, subprocess, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.environ.get('ARIA_APP_JS') or os.path.join(ROOT, 'app.js')
NODE = shutil.which('node')
HARNESS = r"""
const src = require('fs').readFileSync(process.argv[process.argv.length - 1], 'utf8');
const fn = name => { const i = src.indexOf('function ' + name + '('); let d = 0, j = src.indexOf('{', i); for (let k = j; k < src.length; k++) { if (src[k] === '{') d++; else if (src[k] === '}' && --d === 0) return src.slice(i, k + 1); } return ''; };
const code = 'let _lunGrowth = null;' + ['_fmtCap', '_dfPlural', '_lunGrowthOf', '_lunGrowthText', '_dfLunCapacityMd'].map(fn).join('\n') + '\nreturn { md: _dfLunCapacityMd, text: _lunGrowthText, setG: g => { _lunGrowth = g; } };';
const f = new Function(code)();
const G = 1024 * 1024;
const sn = { lunUsedSystems: 2, lunUsedTB: 3, lunProvisionedTB: 5, lunOver90Count: 1, lunOver80Count: 2,
  fullLuns: [{ serial: 'S1', uuid: 'u1', lun: 'lun_a', volume: 'vol_a', systemName: 'sys-a', usableKiB: 100 * G, usedKiB: 97 * G, pct: 97 }, { serial: 'S1', uuid: 'u2', lun: 'lun_b', volume: '', systemName: 'sys-a', usableKiB: 50 * G, usedKiB: 41 * G, pct: 82 }] };
const out = {};
out.noHistory = f.md(sn);                       // growth not loaded yet
f.setG({ days: 30, g: { S1: { u1: [12 * G, 30], u2: [-2 * G, 6] } } });
out.withHistory = f.md(sn);
out.up = f.text(sn.fullLuns[0]); out.down = f.text(sn.fullLuns[1]); out.none = f.text({ serial: 'S1', uuid: 'zz' });
out.empty = f.md({ lunUsedSystems: 0 });
console.log(JSON.stringify(out));
"""
@unittest.skipUnless(NODE, 'node is not installed')
class LunDocs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = subprocess.run([NODE, '-e', HARNESS, '--', APP], capture_output=True, text=True, encoding='utf-8', timeout=60)
        if p.returncode: raise AssertionError(p.stderr[-600:])
        cls.o = json.loads(p.stdout)
    def test_block_has_totals_the_caveat_and_the_fullest_luns(self):
        m = self.o['noHistory']
        self.assertRegex(m, r'3[.,]0 TB of 5[.,]0 TB LUN size is written')
        self.assertIn('1 LUN with 90% or more written, 2 LUNs with 80% or more', m)
        self.assertIn('high-water mark', m)
        self.assertIn('| lun_a | vol_a | sys-a |', m)
        self.assertNotIn('Change (30 days)', m)     # no history yet: no empty column
    def test_growth_column_appears_with_history(self):
        m = self.o['withHistory']
        self.assertIn('Change (30 days)', m)
        self.assertIn('+12.0 GiB in 30 d', m)
        self.assertIn('\u22122.0 GiB in 6 d', m)
        self.assertEqual(self.o['none'], '\u2014')
    def test_no_block_without_lun_data(self):
        self.assertEqual(self.o['empty'], '')
if __name__ == '__main__':
    unittest.main()
