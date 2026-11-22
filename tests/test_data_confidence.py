"""Data confidence (app.js, _confModel / _confSummary): coverage, source and the High/Medium/Low rule, run in node with stubs."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('// ── Data Confidence'), b = src.indexOf('function _insPrice() {');
const ctx = { console, Math, JSON, Set, Map, Object, Array, Date, Number, String, parseFloat };
vm.createContext(ctx);
vm.runInContext(`
  const _unitOf = s => ({ key: s.clusterName || s.systemName, name: s.clusterName || s.systemName });
  const _platformFamily = s => 'ontap';
  const _wdTable = (h, rows) => rows.length + ' rows';
` + src.slice(a, b) + '\nthis.__m = _confModel; this.__s = _confSummary;', ctx);
const sy = JSON.parse(process.argv[3]);
console.log(JSON.stringify({ model: ctx.__m(sy), summary: ctx.__s(sy), empty: ctx.__s([]) }));
"""


def run(systems):
    if not NODE:
        raise unittest.SkipTest("node not found")
    with tempfile.TemporaryDirectory() as d:
        h = Path(d) / "h.js"
        h.write_text(HARNESS, encoding="utf-8")
        out = subprocess.run([NODE, str(h), str(ROOT / "app.js"), json.dumps(systems)], capture_output=True, text=True, timeout=60)
        if out.returncode != 0:
            raise AssertionError(out.stderr)
        return json.loads(out.stdout)


def sysrec(i, **kw):
    r = {"systemName": f"n{i}", "clusterName": f"c{i}", "osVersion": "9.16.1", "latestAsupDate": "2999-01-01", "efficiency": {"rawCapacityTB": 10},
         "contractEndDate": "2030-01-01", "hwEndOfSupport": "2030-01-01"}
    r.update(kw)
    return r


class Confidence(unittest.TestCase):
    def test_levels(self):
        r = run([sysrec(i) for i in range(10)])
        by = {x["measure"]: x for x in r["model"]}
        self.assertEqual(by["Release and platform"]["level"], "High")
        self.assertEqual(by["Capacity in use"]["level"], "Medium")     # derived, held at Medium
        self.assertEqual(by["Hardware end of support"]["level"], "Medium")
        self.assertEqual(by["Contracts and warranty"]["level"], "High")
        self.assertIn("Data confidence for this scope.", r["summary"])
        self.assertEqual(r["empty"], "")

    def test_gaps_lower_the_rating(self):
        s = [sysrec(i) for i in range(10)]
        for i in range(5):
            s[i].pop("contractEndDate")
            s[i]["latestAsupDate"] = "2000-01-01"
        by = {x["measure"]: x for x in run(s)["model"]}
        self.assertEqual(by["Contracts and warranty"]["level"], "Low")
        self.assertEqual(by["Contracts and warranty"]["covers"], "5 of 10")
        self.assertEqual(by["Findings and risks (AutoSupport freshness)"]["level"], "Low")


if __name__ == "__main__":
    unittest.main()
