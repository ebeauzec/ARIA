import json, shutil, subprocess, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
H = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('// Drive inventory per cluster.'), b = src.indexOf('// The standalone Estate Insights document');
if (a < 0 || b < 0) { console.error('markers'); process.exit(2); }
const ctx = { console, String, Set, Map, Math, Object, Array, JSON };
ctx._unitOf = s => ({ key: s.cluster, name: s.cluster }); ctx._wdTable = (h, r) => h.join('|') + '\n' + r.map(x => x.join('|')).join('\n') + '\n';
vm.createContext(ctx);
vm.runInContext(src.slice(a, b) + '\nthis.__i = _driveInventory(__sys); this.__t = _driveEstateMd(__sys);', Object.assign(ctx, { __sys: JSON.parse(process.argv[3]) }));
console.log(JSON.stringify({ i: ctx.__i, t: ctx.__t }));
"""


@unittest.skipUnless(NODE, "node not installed")
class DriveInventory(unittest.TestCase):
    def test_one_count_per_cluster(self):
        internal = {"serial": "I1", "internal": True, "drives": 12, "modes": {"SHARED": 12}, "firmware": {"NA01": 12}, "noSecondPath": 12, "hoursN": 12, "hoursSum": 12 * 8766, "maxHours": 8766, "over5": 0}
        ext = {"serial": "E1", "internal": False, "drives": 24, "modes": {"SHARED": 22, "SPARE": 2}, "firmware": {"NA02": 24}, "noSecondPath": 1, "hoursN": 24, "hoursSum": 24 * 8766 * 6, "maxHours": 8766 * 7, "over5": 24}
        node = lambda: {"cluster": "c1", "driveDetail": {"shelves": [internal, ext]}}
        sys_ = [node(), node()]                      # two HA nodes list the same shelves
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "h.js"; p.write_text(H, encoding="utf-8")
            r = subprocess.run([NODE, str(p), str(ROOT / "app.js"), json.dumps(sys_)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        o = json.loads(r.stdout); i = o["i"]
        self.assertEqual(len(i), 1)
        self.assertEqual((i[0]["intDrives"], i[0]["extDrives"], i[0]["total"]), (12, 24, 36))
        self.assertEqual(i[0]["noSecondExt"], 1)     # the internal drives' single path is not counted
        self.assertEqual(i[0]["oldestYears"], 7.0)
        self.assertIn("12 in 1 internal bay(s)", o["t"])


if __name__ == "__main__":
    unittest.main()
