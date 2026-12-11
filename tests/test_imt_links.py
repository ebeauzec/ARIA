"""IMT links name an ONTAP release only when one is known (none is made up), and a field action with no status says so (run through node on the real app.js)."""
import json, os, re, shutil, subprocess, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.environ.get('ARIA_APP_JS') or os.path.join(ROOT, 'app.js')
NODE = shutil.which('node')
HARNESS = r"""
const src = require('fs').readFileSync(process.argv[process.argv.length - 1], 'utf8');
const i = src.indexOf('function getSwitchIMTLink'), j = src.indexOf('// ── buildIMTUrl'), k = src.indexOf('function buildIMTUrl'), l = src.indexOf('\n}\n', k) + 3;
const f = new Function(src.slice(i, j) + src.slice(k, l) + '; return { getSwitchIMTLink, buildIMTUrl };')();
console.log(JSON.stringify({ a: f.getSwitchIMTLink(''), b: f.getSwitchIMTLink('9.14.1P2'), c: f.buildIMTUrl('vmware', ''), d: f.buildIMTUrl('vmware', '9.15.1'), fa: /fa\.status \|\| 'Not reported'/.test(src) }));
"""
@unittest.skipUnless(NODE, 'node is not installed')
class ImtLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = subprocess.run([NODE, '-e', HARNESS, '--', APP], capture_output=True, text=True, timeout=60)
        if p.returncode: raise AssertionError(p.stderr[-500:])
        cls.o = json.loads(p.stdout)
    def test_no_release_is_made_up(self):
        self.assertNotIn('9.16.1', self.o['a']); self.assertNotIn('userSelectedTargetProductList', self.o['a'])
        self.assertNotIn('9.16.1', self.o['c'])
    def test_known_release_is_used(self):
        self.assertIn('ONTAP+9.14.1P2', self.o['b']); self.assertIn('ONTAP+9.15.1', self.o['d'])
    def test_field_action_without_status(self):
        self.assertTrue(self.o['fa'])
if __name__ == '__main__':
    unittest.main()
