"""
test_audit_fixes_full.py - four problems found by the full audit of the interface, data and deliverables on the real fleet.
  * a StorageGRID node has no ONTAP release: the upgrade list showed "null -> 11.9.0"; its own release (osVersion) is shown;
  * Active IQ's placeholder cluster name UNNAMED is no cluster: two nodes of one customer with that name are two units;
  * a warranty start of 9999-01-01 or 1900-01-01 is no date and is not printed;
  * the app updater's status route answers (test_app_update_routes.py).
"""
import json, shutil, subprocess, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const fn = n => { const i = src.indexOf('function ' + n + '('); if (i < 0) throw new Error('missing ' + n); const j = src.indexOf('\n}\n', i); const k = src.indexOf('\n', i); return src.slice(i, (src.slice(i, k).trim().endsWith('}') ? k : j + 3)); };
const ctx = { console, WeakMap, Map, Set, String, Object, _unitMemo: new WeakMap(), _sgMap: null, _sgMapN: -1, state: { systems: [] }, _platformFamily: () => 'ontap', _eseriesRole: () => ({}), _sgGridNameOf: () => '' };
vm.createContext(ctx);
vm.runInContext(['_currentReleaseOf', '_realDateText', '_unitOf'].map(fn).join('\n') + '\nthis.__a = { _currentReleaseOf, _realDateText, _unitOf };', ctx);
const a = ctx.__a, o = {};
o.sg = a._currentReleaseOf({ osVersion: '11.9.0.13' });
o.ontap = a._currentReleaseOf({ ontapVersion: '9.16.1', osVersion: 'x' });
o.eseries = a._currentReleaseOf({ santricityVersion: '11.80', ontapVersion: '9.1' });
o.none = a._currentReleaseOf({});
o.d1 = a._realDateText('9999-01-01T00:00:00.000Z'); o.d2 = a._realDateText('1900-01-01T00:00:00.000Z'); o.d3 = a._realDateText('2028-06-30T00:00:00.000Z'); o.d4 = a._realDateText(null);
const n1 = { customerName: 'C', clusterName: 'UNNAMED', serialNumber: '111' }, n2 = { customerName: 'C', clusterName: 'UNNAMED', serialNumber: '222' };
o.unnamedSame = a._unitOf(n1).key === a._unitOf(n2).key;
const c1 = { customerName: 'C', clusterName: 'Clus1', serialNumber: '1' }, c2 = { customerName: 'C', clusterName: 'clus1', serialNumber: '2' };
o.namedSame = a._unitOf(c1).key === a._unitOf(c2).key;
console.log(JSON.stringify(o));
"""
@unittest.skipUnless(NODE, "node is not installed")
class AuditFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = Path(tempfile.mkdtemp()) / "h.js"; f.write_text(HARNESS, encoding="utf-8")
        r = subprocess.run([NODE, str(f), str(ROOT / "app.js")], capture_output=True, encoding="utf-8")
        assert r.returncode == 0, r.stderr
        cls.o = json.loads(r.stdout.strip().splitlines()[-1])
    def test_storagegrid_release_is_shown(self):
        self.assertEqual(self.o["sg"], "11.9.0.13"); self.assertEqual(self.o["ontap"], "9.16.1"); self.assertEqual(self.o["eseries"], "11.80"); self.assertEqual(self.o["none"], "Unknown")
    def test_sentinel_dates_are_no_dates(self):
        self.assertEqual((self.o["d1"], self.o["d2"], self.o["d4"]), ("", "", "")); self.assertEqual(self.o["d3"], "2028-06-30")
    def test_unnamed_cluster_is_not_merged(self):
        self.assertFalse(self.o["unnamedSame"]); self.assertTrue(self.o["namedSame"])
if __name__ == "__main__":
    unittest.main()
