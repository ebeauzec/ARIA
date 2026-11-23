"""Retired (decommissioned, inactive, obsolete) systems are history only: kept by tools/derived_reference.write_retired_systems and listed by _tmRetired (app.js)."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import derived_reference as dr  # noqa: E402
NODE = shutil.which("node")

HARNESS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const grab = n => { const i = src.indexOf('function ' + n + '('); let d = 0; for (let k = src.indexOf('{', i); k < src.length; k++) { if (src[k] === '{') d++; else if (src[k] === '}' && --d === 0) return src.slice(i, k + 1); } };
const state = { retiredSystems: JSON.parse(process.argv[2]) };
const _wdTable = (h, rows) => rows.length + ' rows';
eval(grab('_tmRetired') + '\nglobalThis.f = _tmRetired;');
console.log(JSON.stringify(f(JSON.parse(process.argv[3]))));
"""


class Retired(unittest.TestCase):
    def test_history_keeps_first_seen_and_accumulates(self):
        d = tempfile.mkdtemp()
        dr.write_retired_systems(d, [{"serialNumber": "S1", "systemState": "DECOMMISSIONED"}])
        h = dr.write_retired_systems(d, [{"serialNumber": "S2", "systemState": "OBSOLETE"}])
        self.assertEqual(sorted(x["serialNumber"] for x in h), ["S1", "S2"])   # S1 is no longer reported but stays in the history
        self.assertTrue(all(x["firstSeen"] and x["lastSeen"] for x in h))
        self.assertEqual(len(dr.read_retired_systems(d)), 2)

    def test_listed_only_for_customers_in_scope(self):
        if not NODE:
            self.skipTest("node not found")
        rows = [{"serialNumber": "A", "hostName": "a1", "systemState": "DECOMMISSIONED", "customer": {"name": "C1"}, "hardwareModel": {"name": "FAS8200"}},
                {"serialNumber": "B", "hostName": "b1", "systemState": "INACTIVE", "customer": {"name": "C2"}}]
        o = subprocess.run([NODE, "-e", HARNESS, str(ROOT / "app.js"), json.dumps(rows), json.dumps([{"customerName": "C1"}])], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(o.returncode, 0, o.stderr)
        got = json.loads(o.stdout)
        self.assertEqual([(r["serial"], r["state"], r["model"]) for r in got], [("A", "decommissioned", "FAS8200")])


if __name__ == "__main__":
    unittest.main()
