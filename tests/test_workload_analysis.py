"""Workload analysis: server.py _workload_summary reduces one system's volume list; app.js _renderWorkloadAnalysisSection lists every name and ends tables with the total."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
NODE = shutil.which("node")

KB = 1024 * 1024 * 1024        # one TiB in KiB


def _vol(name, wl, used, inactive=0, tier="NONE", snaps=1, arp=True, iops=5, qos=None, ptype="RW", cloud=None, pct=10, state="online"):
    return {"name": name, "isRoot": False, "workloads": [{"name": wl}] if wl else [], "provisioning": {"isThinProvisioned": True, "type": ptype},
            "capacity": {"sizeKB": used * 2, "usedKB": used, "inactiveKB": inactive}, "tieringPolicy": tier, "snapshotCount": snaps, "isARPEnabled": arp,
            "performanceSummary": {"iops": iops}, "qosPolicyGroup": qos, "vserver": {"name": "svm1"}, "usedCapacityPercentage": pct, "state": state,
            "files": {"total": 100, "used": 10}, "aggregate": {"name": "aggr1", "tieredKB": 5 * KB, "isInactiveDataReportingEnabled": True},
            "volumeRecommendations": cloud or []}


class Summary(unittest.TestCase):
    def setUp(self):
        import server
        self.f = server._workload_summary

    def test_production_and_gaps(self):
        vols = [_vol("sap1", "SAP_HANA", 100, snaps=0, arp=False), _vol("t1", "TEST", 50, snaps=0), _vol("u1", None, 10, snaps=0), _vol("dp1", "ORACLE", 10, ptype="DP", snaps=0)]
        w = self.f(vols)
        self.assertEqual(w["vols"], 4)
        self.assertEqual(w["tagged"], 3)
        self.assertEqual(w["prodVols"], 1)
        self.assertEqual(w["prodNoSnapshots"], ["sap1"])
        self.assertEqual(w["prodArpOff"], ["sap1"])

    def test_cold_idle_busy_cloud(self):
        vols = [_vol("c1", "ORACLE", 100, inactive=80), _vol("c2", "ORACLE", 100, inactive=80, tier="AUTO"), _vol("b1", "ORACLE", 10, iops=2000),
                _vol("q1", "ORACLE", 10, iops=2000, qos="p"), _vol("i1", "ORACLE", 10, iops=0.0, cloud=[{"destination": "AWS_S3", "isCloudReady": True}])]
        w = self.f(vols)
        self.assertEqual(w["coldUntiered"], {"vols": 1, "kiB": 80})
        self.assertEqual(w["busyNoQos"], ["b1"])
        self.assertEqual(w["idleVols"], 1)
        self.assertEqual((w["cloudVols"], w["cloudReadyVols"], w["cloud"]), (1, 1, {"AWS_S3": 1}))
        self.assertEqual((w["aggs"], w["tieredKiB"]), (1, 5 * KB))

    def test_performance_is_reduced_from_volume_and_lun_readings(self):
        v = lambda n, iops, lat: dict(_vol(n, "SAP_HANA", KB, iops=iops), performanceSummary={"iops": iops, "averageLatencyMs": lat})
        p = self.f([v("a", 1000, 2.0), v("b", 3000, 6.0), v("idle", 0, 90.0), v("nolat", 50, None)],
                   [{"name": "l1", "svmName": "svm1", "iops": 40.0}, {"name": "l2", "svmName": "svm1", "iops": None}])["perf"]
        self.assertEqual(p["volsMeasured"], 4)
        self.assertEqual(p["volsLatency"], 3)
        self.assertEqual(p["totalIops"], 4050.0)
        self.assertEqual(p["maxIops"], 3000.0)
        self.assertEqual(p["avgLatencyMs"], 5.0)              # (1000*2 + 3000*6) / 4000: the idle volume's 90 ms does not count
        self.assertEqual(p["maxLatencyMs"], 90.0)
        self.assertEqual([x["name"] for x in p["topIops"]], ["b", "a", "nolat"])
        self.assertEqual([x["name"] for x in p["topLatency"]], ["b", "a"])   # slowest among volumes that carry I/O (idle one left out)
        self.assertEqual((p["lunsMeasured"], p["lunTotalIops"], [x["name"] for x in p["lunTop"]]), (1, 40.0, ["l1"]))

    def test_no_performance_reading_gives_no_average(self):
        p = self.f([dict(_vol("a", "SAP_HANA", KB), performanceSummary={})])["perf"]
        self.assertEqual((p["volsMeasured"], p["avgLatencyMs"], p["topIops"]), (0, None, []))

    def test_root_volumes_left_out_and_unreported_flags_not_off(self):
        r = _vol("root", "ORACLE", 10); r["isRoot"] = True
        v = _vol("v1", "ORACLE", 10); v["snapshotCount"] = None; v["isARPEnabled"] = None
        w = self.f([r, v])
        self.assertEqual(w["vols"], 1)
        self.assertEqual((w["prodNoSnapshots"], w["prodArpOff"]), ([], []))


HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('// ── Workload Analysis (TAM view)'), b = src.indexOf('function _renderServiceHistorySection');
const ctx = { console, Math, JSON, Set, Map, Object, Array };
vm.createContext(ctx);
vm.runInContext(`
  const _esc = s => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;');
  const _platformFamily = s => 'ontap';
  function _shTable(heads, rows) { return '<table><tr>' + heads.map(h => '<th>' + h + '</th>').join('') + '</tr>' + rows.map(r => '<tr>' + r.map(c => '<td>' + c + '</td>').join('') + '</tr>').join('') + '</table>'; }
  function _shPct(n, d, digits) { return d > 0 ? (n / d * 100).toFixed(digits == null ? 1 : digits) + '%' : '-'; }
  function _shTile(v, l, s) { return '<div class="tile">' + v + ' ' + l + ' ' + s + '</div>'; }
` + src.slice(a, b) + '\nthis.__r = _renderWorkloadAnalysisSection;', ctx);
console.log(ctx.__r(JSON.parse(process.argv[3])));
"""


@unittest.skipUnless(NODE, "node not installed")
class Renderer(unittest.TestCase):
    def _html(self, systems):
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / "h.js"
            h.write_text(HARNESS, encoding="utf-8")
            r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), json.dumps(systems)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout

    def test_every_name_listed_and_total_last(self):
        import server
        names = ["sap_%02d" % i for i in range(25)]
        vols = [_vol(n, "SAP_HANA", KB, snaps=0, arp=False) for n in names] + [_vol("o1", "ORACLE", KB, inactive=KB)]
        sysd = {"systemName": "cl1-01", "customerName": "Cust A", "lunVolumeSummary": {"workload": server._workload_summary(vols)}}
        h = self._html([sysd])
        for n in names:
            self.assertIn(n, h)
        self.assertNotRegex(h, r"and \d+ more")
        i = h.index("What the storage is used for")
        tbl = h[i:h.index("</table>", i)]
        rows = tbl.split("<tr>")
        self.assertIn("Total", rows[-1])
        self.assertIn("Cust A", h)

    def test_performance_section_lists_the_numbers_and_says_what_is_not_published(self):
        import server
        v = lambda n, iops, lat: dict(_vol(n, "SAP_HANA", KB, iops=iops), performanceSummary={"iops": iops, "averageLatencyMs": lat})
        sysd = {"systemName": "cl1-01", "lunVolumeSummary": {"workload": server._workload_summary([v("fast_vol", 1000, 2.0), v("slow_vol", 3000, 6.5)])}}
        h = self._html([sysd])
        i = h.index("Performance reported by Active IQ")
        sec = h[i:h.index("Cloud readiness", i)]
        for t in ("fast_vol", "slow_vol", "no node CPU, throughput or headroom", "Busiest volumes", "Slowest volumes"):
            self.assertIn(t, sec)
        self.assertRegex(sec, r"6[.,]5 ms")          # the number format follows the browser's locale
        self.assertRegex(sec, r"4\D{0,3}000<")

    def test_performance_section_adds_the_systems_of_a_cluster_and_explains_the_gap(self):
        import server
        v = lambda n, iops, lat: dict(_vol(n, "SAP_HANA", KB, iops=iops), performanceSummary={"iops": iops, "averageLatencyMs": lat})
        mk = lambda name, vols: {"systemName": name, "clusterName": "clu-a", "lunVolumeSummary": {"workload": server._workload_summary(vols)}}
        h = self._html([mk("clu-a-01", [v("a1", 1000, 2.0), _vol("noread", "SAP_HANA", KB, iops=None)]), mk("clu-a-02", [v("b1", 3000, 6.0)])])
        i = h.index("Per cluster: all systems of the cluster added together")
        sec = h[i:h.index("Cloud readiness", i)]
        self.assertIn("<td>clu-a</td>", sec)
        self.assertRegex(sec, r"<td>2</td>")                            # two systems
        self.assertRegex(sec, r"4\D{0,3}000")                           # 1,000 + 3,000 volume peak IOPS
        self.assertRegex(sec, r"2 \(67%\)|2 \(66%\)")                  # 2 of 3 volumes carry a reading
        self.assertIn("far below the cluster IOPS", h)
        self.assertIn("never added to it", h)

    def test_performance_section_without_data_says_when_it_arrives(self):
        import server
        sysd = {"systemName": "cl1-01", "lunVolumeSummary": {"workload": server._workload_summary([_vol("a", "SAP_HANA", KB)])}}
        sysd["lunVolumeSummary"]["workload"].pop("perf")
        self.assertIn("arrive with the next full harvest", self._html([sysd]))

    def test_no_data_says_so(self):
        self.assertIn("No workload data", self._html([{"systemName": "x", "lunVolumeSummary": {}}]))


MGMT_HARNESS = HARNESS.replace("// ── Workload Analysis (TAM view)", "// ── Management Software (TAM view)").replace("_renderWorkloadAnalysisSection", "_renderMgmtSoftwareSection")


@unittest.skipUnless(NODE, "node not installed")
class MgmtRenderer(unittest.TestCase):
    def _html(self, systems):
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / "h.js"
            h.write_text(MGMT_HARNESS, encoding="utf-8")
            r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), json.dumps(systems)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout

    def test_versions_stale_checkins_and_clusters_without_software(self):
        def s(cl, apps):
            return {"systemName": cl + "-01", "clusterName": cl, "customerName": "Cust A", "clusterMgmt": {"apps": apps, "vmware": True, "blueXp": False}}
        old = {"name": "OCUM", "version": "9.7P1", "url": "https://um.example.test:443", "lastCheckin": "2024-01-15"}
        new = {"name": "OCUM", "version": "9.18P3", "url": "https://um2.example.test:443", "lastCheckin": "2099-01-01"}
        h = self._html([s("c1", [old]), s("c2", [new]), s("c3", [])] + [s("c%d" % i, [new]) for i in range(4, 7)])
        self.assertIn("Newest seen in this fleet", h)
        self.assertIn("Older than 9.18P3", h)
        self.assertIn("um.example.test", h)          # the instance that stopped reporting is listed with its address
        self.assertNotIn("um2.example.test", h)      # the one that checks in is not a stale row
        self.assertIn("c3", h)                       # the cluster with nothing registered is named
        self.assertNotRegex(h, r"and \d+ more")
        self.assertIn("No management software data", self._html([{"systemName": "x"}]))


if __name__ == "__main__":
    unittest.main()
