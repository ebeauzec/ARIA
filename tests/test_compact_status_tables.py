"""
test_compact_status_tables.py - status/health tables in deliverables list only the components with an issue.
==============================================================================================================
Owner, 2026-12-19: "in the documentation and deliverables, focus on the components that have issues wherever
possible, and unless it's an inventory view, only focus on the problematic points ... to keep the documents
more compact." A survey of every per-system/per-component table builder in app.js (82 _dfTable call sites)
found this already done almost everywhere; the two places it was missing were:

  * compileSvmLifInventoryText's "PER-SYSTEM SUMMARY" table (SVM/LIF health) -- fixed earlier this session.
  * _dfESeriesText's "E-Series Array Status" table -- fixed by this test's subject.

Both now list only the rows with a real issue, note how many clean/healthy rows were left out, and collapse
to a one-line "all clean" sentence when nothing is wrong. Genuine inventory views (As-Built Document, the
StorageGRID/E-Series roster tables, Logistics & Health, Account Intelligence, etc.) are untouched by design --
the survey classified them separately and this test does not touch them.

Runs the real _dfESeriesText (and its small dependency chain) in node via a vm sandbox, the same pattern as
test_cabling_representation.py, so this exercises the actual app.js source, not a reimplementation of it.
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
vm.runInContext(code + '\nthis.__api = { _dfESeriesText };', ctx);
const input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
console.log(ctx.__api._dfESeriesText(input.v, input.opts || {}));
"""


def arr(name, findings=None, **extra):
    base = {
        "name": name, "customer": "Cust", "role": "Standalone array", "appliance": False, "grid": "",
        "model": "E2800", "controllers": 2, "rel": "11.70", "tgt": "", "urgency": "",
        "nvsram": "", "nvBehind": False, "nDrives": 24, "behind": 0, "drives": [],
        "totalTB": 100, "allocTB": 40, "freeTB": 60, "allocPct": 40, "health": 100,
        "risks": {"critical": 0, "high": 0, "medium": 0}, "contractEnd": "", "lapsed": False,
        "dMin": None, "eos": "", "eosDays": None, "asup": "on", "hw": None, "findings": findings or [],
    }
    base.update(extra)
    return base


def view(arrays):
    findings = []
    for a in arrays:
        for f in a["findings"]:
            findings.append({**f, "array": a["name"], "customer": a["customer"], "appliance": a["appliance"]})
    return {
        "arrays": arrays, "findings": findings,
        "standalone": sum(1 for a in arrays if not a["appliance"]), "appliance": sum(1 for a in arrays if a["appliance"]),
        "totals": {
            "controllers": sum(a["controllers"] for a in arrays), "drives": sum(a["nDrives"] for a in arrays),
            "behind": sum(a["behind"] for a in arrays), "allocTB": sum(a["allocTB"] or 0 for a in arrays),
            "totalTB": sum(a["totalTB"] or 0 for a in arrays),
        },
    }


def run(v):
    with tempfile.TemporaryDirectory() as d:
        h = Path(d) / "h.js"
        h.write_text(HARNESS, encoding="utf-8")
        f = Path(d) / "in.json"
        f.write_text(json.dumps({"v": v}), encoding="utf-8")
        r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), str(f)], capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr
        return r.stdout


@unittest.skipIf(NODE is None, "node is not installed")
class ESeriesArrayStatusCompaction(unittest.TestCase):
    def test_clean_array_is_dropped_from_the_status_table(self):
        clean = arr("CLEAN-01")
        flagged = arr("BAD-01", findings=[{"severity": "high", "title": "Controller not Optimal", "detail": "x", "recommendation": "y"}])
        out = run(view([clean, flagged]))
        self.assertIn("BAD-01", out)
        # CLEAN-01 legitimately still appears in the separate Inventory/Capacity tables (those are
        # untouched -- they're rosters, not status checks); only the Array Status section itself is filtered
        status_section = out.split("E-Series Array Status")[1].split("Capacity by Array")[0]
        self.assertNotIn("CLEAN-01", status_section)
        self.assertIn("BAD-01", status_section)
        self.assertIn("1 clean array not shown", status_section)

    def test_all_clean_collapses_to_one_line_with_no_table(self):
        out = run(view([arr("CLEAN-01"), arr("CLEAN-02")]))
        self.assertIn("all 2 arrays clean -- no table shown", out)
        self.assertNotIn("E-Series Array Status\n", out)

    def test_all_flagged_shows_no_not_shown_note(self):
        a = arr("BAD-01", findings=[{"severity": "high", "title": "Controller not Optimal", "detail": "x", "recommendation": "y"}])
        out = run(view([a]))
        self.assertIn("E-Series Array Status (1 array with a finding)", out)
        self.assertNotIn("not shown", out)


if __name__ == "__main__":
    unittest.main()
