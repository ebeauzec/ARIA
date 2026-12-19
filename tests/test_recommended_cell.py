"""
test_recommended_cell.py - the "Recommended" / target column never says 'current' for an unknown release.
=============================================================================================================
Owner, 2026-12-19: spotted a live customer deliverable (Management Summary) showing a cluster with Release
"-" (not reported) and Recommended "current" -- i.e. claiming the installed release needs no change while
not knowing what it is. Five call sites built that cell the same way: `tgt || 'current'` (or
`recText || tgt || 'current'`), which falls back to 'current' whenever Active IQ gives no explicit upgrade
target, with no check that the running release itself was ever reported.

Fixed with one shared helper, `_dfRecCell(rel, tgt)`:
  - tgt set -> tgt (an explicit target always wins)
  - no tgt, rel known -> 'current' (we know the release and it needs no change)
  - no tgt, rel unknown -> 'not reported' (never claim currency for a release we don't have)

Used by app.js's `_dfESeriesText` (E-Series Array Inventory), the 7c E-Series table in the technical-audit
markdown compiler, `compileESeriesReport`, and decks.js's `compileManagementSummary` (both its ONTAP cluster
table and its E-Series table).

This test exercises the real `_dfRecCell` plus the real `_dfESeriesText` (the E-Series Array Inventory's
"Recommended" column) in a node vm sandbox, the same pattern as test_compact_status_tables.py.
"""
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
const fn = n => { const i = src.indexOf('function ' + n + '('); if (i < 0) throw new Error('missing ' + n); const j = src.indexOf('\n}\n', i); return src.slice(i, j + 3); };
const cnst = n => { const i = src.indexOf('const ' + n + ' = ['); const j = src.indexOf('];', i); return src.slice(i, j + 2); };
const obj = n => { const i = src.indexOf('const ' + n + ' = {'); const j = src.indexOf('};', i); return src.slice(i, j + 2); };
const names = ['_dfRecCell', '_dfESeriesText', '_dfESeriesSummaryLine', '_dfApplianceNote', '_dfSummaryWithPointer', '_dfTable', '_dfPlural', '_fmtCap', '_dfMarketingNames', '_marketingModel'];
const code = [cnst('_DF_UNBRAND'), obj('_E_SERIES_NAMES')].concat(names.map(fn)).join('\n');
const ctx = { console, Set, Map, Object, Array, String, Number, parseInt, isNaN, Math, JSON };
vm.createContext(ctx);
vm.runInContext(code + '\nthis.__api = { _dfRecCell, _dfESeriesText };', ctx);
const input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
if (input.mode === 'cell') console.log(JSON.stringify(ctx.__api._dfRecCell(input.rel, input.tgt)));
else console.log(ctx.__api._dfESeriesText(input.v, input.opts || {}));
"""


def arr(name, **extra):
    base = {
        "name": name, "customer": "Cust", "role": "Standalone array", "appliance": False, "grid": "",
        "model": "E2800", "controllers": 2, "rel": "", "tgt": "", "urgency": "",
        "nvsram": "", "nvBehind": False, "nDrives": 24, "behind": 0, "drives": [],
        "totalTB": 100, "allocTB": 40, "freeTB": 60, "allocPct": 40, "health": 100,
        "risks": {"critical": 0, "high": 0, "medium": 0}, "contractEnd": "", "lapsed": False,
        "dMin": None, "eos": "", "eosDays": None, "asup": "on", "hw": None, "findings": [],
    }
    base.update(extra)
    return base


def view(arrays):
    return {
        "arrays": arrays, "findings": [],
        "standalone": sum(1 for a in arrays if not a["appliance"]), "appliance": 0,
        "totals": {
            "controllers": sum(a["controllers"] for a in arrays), "drives": sum(a["nDrives"] for a in arrays),
            "behind": sum(a["behind"] for a in arrays), "allocTB": sum(a["allocTB"] or 0 for a in arrays),
            "totalTB": sum(a["totalTB"] or 0 for a in arrays),
        },
    }


def run(payload):
    with tempfile.TemporaryDirectory() as d:
        h = Path(d) / "h.js"
        h.write_text(HARNESS, encoding="utf-8")
        f = Path(d) / "in.json"
        f.write_text(json.dumps(payload), encoding="utf-8")
        r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), str(f)], capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()


@unittest.skipIf(NODE is None, "node is not installed")
class RecommendedCell(unittest.TestCase):
    def test_unknown_release_and_no_target_is_not_reported_not_current(self):
        self.assertEqual(json.loads(run({"mode": "cell", "rel": "", "tgt": ""})), "not reported")

    def test_known_release_and_no_target_is_current(self):
        self.assertEqual(json.loads(run({"mode": "cell", "rel": "11.70", "tgt": ""})), "current")

    def test_explicit_target_wins_regardless_of_release(self):
        self.assertEqual(json.loads(run({"mode": "cell", "rel": "", "tgt": "11.80"})), "11.80")
        self.assertEqual(json.loads(run({"mode": "cell", "rel": "11.70", "tgt": "11.80"})), "11.80")

    def test_array_inventory_table_does_not_claim_current_for_unreported_release(self):
        out = run({"mode": "text", "v": view([arr("NOREL-01", rel="", tgt="")])})
        inv_section = out.split("E-Series Array Inventory")[1].split("E-Series Array Status")[0]
        self.assertIn("not reported", inv_section)
        self.assertNotIn("current", inv_section)

    def test_array_inventory_table_says_current_when_release_is_known(self):
        out = run({"mode": "text", "v": view([arr("KNOWN-01", rel="11.70", tgt="")])})
        inv_section = out.split("E-Series Array Inventory")[1].split("E-Series Array Status")[0]
        self.assertIn("current", inv_section)


if __name__ == "__main__":
    unittest.main()
