"""Risk Burn-Down Plan (app.js, _burnModel / _burnMd): counts, the order of the fixes, what is open after each, the monthly pace and the dates.

The burn-down helpers are cut out of app.js and run in node with stubs for the cluster key and the table writer; skipped without node.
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
const a = src.indexOf('// ── Risk Burn-Down Plan'), b = src.indexOf('function _insPrice() {');
const store = {};
const ctx = { console, Math, JSON, Set, Map, Object, Array, Date, Number, String, parseFloat, localStorage: { getItem: k => store[k] == null ? null : store[k], setItem: (k, v) => { store[k] = v; }, removeItem: k => { delete store[k]; } } };
vm.createContext(ctx);
vm.runInContext(`
  const _unitOf = s => ({ key: s.clusterName || s.systemName, name: s.clusterName || s.systemName });
  const _pbBestUpgrade = () => new Map();
  const _wdTable = (h, rows) => '| ' + h.join(' | ') + ' |\\n' + rows.map(r => '| ' + r.join(' | ') + ' |').join('\\n') + '\\n\\n';
  const _dfNotApplicable = () => false; const _riskKeyOf = r => [String(r.description || r.title || '').trim().toLowerCase(), r.advisoryId || '', (r.cveDetails || []).map(c => c && c.id).filter(Boolean).sort().join(',')].join('|');
  const _wdCust = t => t, _dfScopeCountText = s => s.length + ' systems';
` + src.slice(a, b) + '\nthis.__m = _burnModel; this.__md = _burnMd; this.__set = _burnSetRate;', ctx);
const input = JSON.parse(process.argv[3]);
if (input.rate) store['autotam_clusters_per_month'] = String(input.rate);
const m = ctx.__m(input.systems);
console.log(JSON.stringify({ model: m, md: ctx.__md(input.systems, '##') }));
"""


def risk(sev, desc, group=None):
    r = {"severity": sev, "description": desc, "id": desc + sev}
    if group:
        r["hasPlaybook"] = True
        r["remediationPlan"] = {"groupKey": group}
    return r


def months(found, resolved, cf=0, cr=0):
    return {"risks": [{"month": f"2026-0{i + 1}", "totalRisksFoundCount": f, "totalRisksResolvedCount": r, "criticalRisksFoundCount": cf, "criticalRisksResolvedCount": cr}
                      for i, (f, r) in enumerate(zip(found, resolved))]}


SYSTEMS = [
    {"systemName": "c1-01", "clusterName": "c1", "serialNumber": "S1", "risks": [risk("CRITICAL", "Certificate expired: management", None), risk("HIGH", "2 failed drives: 0.0.3, 1.0.3", None),
                                                                              risk("HIGH", "CVE-1", "ONTAP upgrade to 9.16.1P4"), risk("HIGH", "CVE-2", "ONTAP upgrade to 9.16.1P4")], "monthlyStats": months([5, 3, 4], [2, 6, 7], 1, 1)},
    {"systemName": "c2-01", "clusterName": "c2", "serialNumber": "S2", "risks": [risk("HIGH", "4 failed drives: 1.0.1", None), risk("HIGH", "CVE-1", "ONTAP upgrade to 9.16.1P4"), risk("LOW", "Odd finding", None)],
     "monthlyStats": months([1, 1, 1], [1, 2, 2], 0, 0)},
]


def run(rate=None, systems=None):
    if not NODE:
        raise unittest.SkipTest("node not found")
    with tempfile.TemporaryDirectory() as d:
        h = Path(d) / "h.js"
        h.write_text(HARNESS, encoding="utf-8")
        out = subprocess.run([NODE, str(h), str(ROOT / "app.js"), json.dumps({"systems": systems or SYSTEMS, "rate": rate})], capture_output=True, text=True, timeout=60)
        if out.returncode != 0:
            raise AssertionError(out.stderr)
        return json.loads(out.stdout)


class BurnDown(unittest.TestCase):
    def test_counts_order_and_remaining(self):
        r = run()["model"]
        self.assertEqual((r["open"]["all"], r["open"]["CRITICAL"], r["open"]["HIGH"], r["open"]["LOW"]), (7, 1, 5, 1))
        keys = [s["key"] for s in r["steps"]]
        self.assertEqual(keys[0], "Certificate expired")            # the critical fix is first, the detail after the colon is dropped
        self.assertEqual(keys[1], "ONTAP upgrade to 9.16.1P4")      # then the high fix that clears the most (three risks on two clusters)
        self.assertIn("Failed drives", keys)                        # counts removed, so the two clusters share one fix
        self.assertEqual([s["left"]["all"] for s in r["steps"]][-1], 0)
        self.assertEqual(r["steps"][0]["left"]["CRITICAL"], 0)
        self.assertEqual(r["steps"][1]["left"]["all"], 7 - 1 - 3)
        failed = [s for s in r["steps"] if s["key"] == "Failed drives"][0]
        self.assertEqual(failed["units"], ["c1", "c2"])

    def test_pace_and_projection(self):
        r = run()["model"]
        # resolved 3+8+9 over the last three months with activity, found 6+4+5
        self.assertAlmostEqual(r["pace"]["resolved"], (2 + 6 + 7 + 1 + 2 + 2) / 3)
        self.assertAlmostEqual(r["pace"]["found"], (5 + 3 + 4 + 1 + 1 + 1) / 3)
        self.assertEqual(r["pace"]["months"], 3)
        self.assertIsNotNone(r["proj"]["all"])
        self.assertAlmostEqual(r["proj"]["all"], 7 / (r["pace"]["resolved"] - r["pace"]["found"]))
        self.assertIsNone(r["steps"][0]["by"])                      # no pace entered: no dates

    def test_dates_follow_the_entered_rate(self):
        r = run(2)
        steps = r["model"]["steps"]
        self.assertTrue(all(s["by"] for s in steps))
        self.assertEqual(r["model"]["clustersToChange"], 2)
        self.assertIn("Done by", r["md"])
        self.assertIn("2 clusters changed per month", r["md"])



    def test_advisory_risks_are_named_by_their_advisory_id(self):
        d = "AIQUM has been determined to have a version or configuration exposed to a vulnerability. Advisory ID: NTAP-2025-0001."
        sy = [{"systemName": "c1-01", "clusterName": "c1", "serialNumber": "S1", "risks": [{"severity": "MEDIUM", "description": d, "id": "a"}], "monthlyStats": {"risks": []}}]
        keys = [x["key"] for x in run(systems=sy)["model"]["steps"]]
        self.assertEqual(keys, ["Security advisory NTAP-2025-0001"])


if __name__ == "__main__":
    unittest.main()
