import json, shutil, subprocess, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
H = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('// ── One estate, one set of rules'), b = src.indexOf('// ── Estate Insights (TAM view');
const ctx = { console, String, Set, Map, Number, Date, Object, Array, JSON, isFinite, _platformFamily: s => 'ontap' };
vm.createContext(ctx);
vm.runInContext(src.slice(a, b) + '\nthis.__r = _normaliseEstate(__sys);', Object.assign(ctx, { __sys: JSON.parse(process.argv[3]) }));
console.log(JSON.stringify({ r: ctx.__r, sys: ctx.__sys }));
"""


@unittest.skipUnless(NODE, "node not installed")
class EstateCheck(unittest.TestCase):
    def test_same_rules_for_both_sources(self):
        sys_ = [{"systemName": " a ", "serialNumber": "1", "systemState": "online", "capacityUsedKB": "100", "hwEndOfSupport": "2027-03-01T00:00:00Z", "osVersion": "9.14.1P3"},
                {"systemName": "b", "serialNumber": "2", "_direct": True, "clusterCapacityUtilPct": 140, "hwEndOfAvailability": "March 5, 2027", "hwEndOfSupport": "2027-03-01", "osVersion": "weird"},
                {"systemName": "c", "serialNumber": "1"}]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "h.js"; p.write_text(H, encoding="utf-8")
            r = subprocess.run([NODE, str(p), str(ROOT / "app.js"), json.dumps(sys_)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        o = json.loads(r.stdout); c = o["r"]; s = o["sys"]
        self.assertEqual(c["checked"], 3)
        self.assertEqual(s[0]["systemName"], "a"); self.assertEqual(s[0]["systemState"], "ONLINE"); self.assertEqual(s[0]["capacityUsedKB"], 100)
        self.assertTrue(s[1]["hwEndOfAvailability"].startswith("2027-03-0"))
        fields = {(i["system"], i["field"]) for i in c["issues"]}
        self.assertIn(("b", "clusterCapacityUtilPct"), fields)
        self.assertIn(("b", "osVersion"), fields)
        self.assertIn(("c", "serialNumber"), fields)       # listed twice
        self.assertEqual(c["bySource"]["direct"], 1)


if __name__ == "__main__":
    unittest.main()
