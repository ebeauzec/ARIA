"""Capacity reconciliation (app.js, _capReconcile): the unit accounting always tallies and Active IQ figures that cannot all be true are named.

The capacity helpers are cut out of app.js and run in node with a stub for the cluster key; skipped without node.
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
const a = src.indexOf('// Used and total capacity of one system'), b = src.indexOf('function renderCharts() {');
const ctx = { console, Math, JSON, Set, Map, Object, Array };
vm.createContext(ctx);
vm.runInContext(`
  const _fmtCap = (v, d) => (+v).toFixed(d == null ? 0 : d) + ' TB';
  const _unitOf = s => ({ key: s.clusterName || s.systemName });
  const _dfCapacityUniqueSystems = l => l;
  const computeFleetCapacitySummary = list => { let totalPhysTB = 0, overTB = 0, totalReportedPhysTB = 0; _capUnits(list, 'raw').forEach(u => { totalPhysTB += u.used; overTB += u.over; totalReportedPhysTB += u.reported; }); return { totalPhysTB, overTB, totalReportedPhysTB }; };
` + src.slice(a, b) + '\nthis.__r = _capReconcile; this.__u = _capUnits;', ctx);
const systems = JSON.parse(process.argv[3]);
console.log(JSON.stringify(ctx.__r(systems)));
"""


def _run(systems):
    with tempfile.TemporaryDirectory() as d:
        h = Path(d) / "h.js"
        h.write_text(HARNESS, encoding="utf-8")
        r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), json.dumps(systems)], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)


def _sys(name, cluster, used, usable, raw, pct=None, logical=None, saved=None, fp=False, tier=0):
    e = {"physicalUsedTB": used, "usableCapacityTB": usable, "rawCapacityTB": raw, "fabricPoolTieredTB": tier}
    if logical is not None:
        e["logicalUsedTB"] = logical
    if saved is not None:
        e["spaceSavedTB"] = saved
    s = {"systemName": name, "clusterName": cluster, "efficiency": e, "clusterCapacityUtilPct": pct}
    if fp:
        s["isFabricPool"] = True
    return s


@unittest.skipUnless(NODE, "node is not installed")
class CapacityReconcile(unittest.TestCase):
    def test_clean_fleet_tallies_with_no_issues(self):
        r = _run([_sys("a", "c1", 50, 100, 120, 50, 80, 30), _sys("b", "c2", 10, 100, 120, 10)])
        self.assertTrue(r["tally"]["ok"], r["tally"])
        self.assertEqual(r["issues"], [])

    def test_identical_node_figures_are_not_merged(self):
        # eight nodes of the same hardware report the same usable figure each; their usable capacity adds up
        r = _run([_sys("n%d" % i, "c", 20 + i, 138, 159, 17) for i in range(8)])
        self.assertTrue(r["tally"]["ok"], r["tally"])
        self.assertEqual(r["issues"], [])

    def test_used_above_raw_is_named(self):
        r = _run([_sys("x", "c", 272, 196, 226, 82)])
        self.assertTrue(r["tally"]["ok"], r["tally"])
        self.assertEqual([i["kind"] for i in r["issues"]], ["used-above-raw"])
        self.assertEqual(r["issues"][0]["name"], "x")

    def test_fabricpool_excess_is_explained_not_an_issue(self):
        r = _run([_sys("f", "c", 400, 150, 180, 70, fp=True)])
        self.assertTrue(r["tally"]["ok"], r["tally"])
        self.assertEqual(r["issues"], [])

    def test_logical_must_be_physical_plus_saved(self):
        r = _run([_sys("l", "c", 50, 100, 120, 50, 200, 30)])
        self.assertEqual([i["kind"] for i in r["issues"]], ["logical-mismatch"])

    def test_usable_above_raw_is_named(self):
        r = _run([_sys("u", "c", 10, 150, 120, 7)])
        self.assertIn("usable-above-raw", [i["kind"] for i in r["issues"]])

    def test_repeated_cluster_used_figure_is_counted_once_and_tallies(self):
        nodes = [_sys("n%d" % i, "c", 217 + i, 125, 155, 45) for i in range(4)]   # each node reports the cluster's use
        r = _run(nodes)
        self.assertTrue(r["tally"]["ok"], r["tally"])

    def test_systems_without_capacity_and_stale_readings_are_listed(self):
        none = _sys("cvo-1", "c9", 0, 0, 0)
        none["latestAsupDate"] = "2025-03-16T04:03:31.000Z"
        old = _sys("old", "c8", 10, 100, 120, 10)
        old["clusterCapacityReportedOn"] = "2020-01-01"
        ok = _sys("ok", "c7", 10, 100, 120, 10)
        r = _run([none, old, ok])
        self.assertEqual([c["name"] for c in r["coverage"]["none"]], ["cvo-1"])
        self.assertIn("days ago", r["coverage"]["none"][0]["why"])
        self.assertEqual([c["name"] for c in r["coverage"]["stale"]], ["old"])
        self.assertTrue(r["tally"]["ok"], r["tally"])

    def test_replaced_node_is_left_out_of_the_totals_and_named(self):
        import datetime
        now = datetime.datetime.now(datetime.timezone.utc)
        iso = lambda d: (now - datetime.timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        old = _sys("old-head", "c", 0, 549, 722, 0)
        old["latestAsupDate"] = iso(297)
        new = _sys("new-head", "c", 40, 126, 146, 30)
        new["latestAsupDate"] = iso(1)
        alone = _sys("alone", "d", 5, 100, 120, 5)
        alone["latestAsupDate"] = iso(400)
        r = _run([old, new, alone])
        self.assertEqual([c["name"] for c in r["coverage"]["superseded"]], ["old-head"])
        self.assertTrue(r["tally"]["ok"], r["tally"])
        self.assertEqual(r["checked"], 2)   # the replaced node is not a unit; a lone old system still is


if __name__ == "__main__":
    unittest.main()
