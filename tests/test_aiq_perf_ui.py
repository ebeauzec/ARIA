"""Active IQ performance report on screen: the peak and throughput tables, the charts, and the match with a system's cluster name. Placeholder names only."""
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
const a = src.indexOf('let _AIQPERF ='), b = src.indexOf('async function _aiqPerfRender');
const ctx = { console, Math, JSON, Set, Map, Object, Array };
vm.createContext(ctx);
vm.runInContext(`
  const _esc = s => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;');
  function _shTable(heads, rows) { return '<table><tr>' + heads.map(h => '<th>' + h + '</th>').join('') + '</tr>' + rows.map(r => '<tr>' + r.map(c => '<td>' + c + '</td>').join('') + '</tr>').join('') + '</table>'; }
` + src.slice(a, b) + '\nthis.__t = _aiqPerfTables; this.__c = _aiqPerfChart; this.__f = _aiqPerfFor; this.__set = v => { _AIQPERF = v; };', ctx);
const d = JSON.parse(process.argv[3]);
ctx.__set({ clusters: d.clusters });
console.log(JSON.stringify({ tables: ctx.__t(d.clusters, d.fleet), chart: ctx.__c(d.clusters[0].rows, [1], ['red'], ['IOPS'], 'ops'), flat: ctx.__c([['2026-12-07T02:00:00', 0, 0, 0, 0]], [1], ['red'], ['x'], 'u'),
  m1: (ctx.__f(d.fleet[0]) || {}).cluster || null, m2: (ctx.__f({ clusterName: 'nope' }) || {}).cluster || null }));
"""

C = {"cluster": "cluster-a", "customer": "Customer A", "hours": 3, "start": "2026-12-07T02:00:00", "end": "2026-12-07T04:00:00",
     "peakIops": {"value": 4000.0, "at": "2026-12-07T03:00:00"}, "avgIops": 2333.3, "p95Iops": 4000.0, "atPeakIops": {"inMBs": 200.0, "outMBs": 600.0, "totalMBs": 800.0, "latMs": None},
     "peakInMBs": {"value": 900.0, "at": "2026-12-07T04:00:00"}, "peakOutMBs": {"value": 600.0, "at": "2026-12-07T03:00:00"}, "peakTotalMBs": {"value": 1000.0, "at": "2026-12-07T04:00:00"},
     "avgTotalMBs": 733.33, "atPeakThroughput": {"iops": 2000.0, "latMs": None}, "avgIoSizeKiB": 330.0, "ioSizeAtPeakIopsKiB": 204.8,
     "rows": [["2026-12-07T02:00:00", 1000, 100, 300, None], ["2026-12-07T03:00:00", 4000, 200, 600, None], ["2026-12-07T04:00:00", 2000, 900, 100, None]]}


@unittest.skipUnless(NODE, "node not installed")
class AiqPerfUi(unittest.TestCase):
    def _run(self, clusters, fleet):
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / "h.js"
            h.write_text(HARNESS, encoding="utf-8")
            r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), json.dumps({"clusters": clusters, "fleet": fleet})], capture_output=True, text=True, timeout=60, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            return json.loads(r.stdout.strip().splitlines()[-1])

    def test_tables_show_peaks_throughput_and_the_io_size_at_the_peak(self):
        r = self._run([C], [{"clusterName": "CLUSTER-A"}])
        t = r["tables"]
        for x in ("cluster-a", "Customer A", "Peak IOPS", "Peak total (MB/s)", "Total MB/s in that hour", "Average I/O size then (KiB)", "204", "Peaks in the same hour", "2026-12-07 03:00", "2026-12-07 04:00"):
            self.assertIn(x, t)
        self.assertIn("<td>No</td>", t)                       # the IOPS peak and the throughput peak are in different hours
        self.assertIn("<td>Yes</td>", t)                      # the cluster name matches a system whatever its case
        self.assertNotIn("Average latency (ms)", t)           # this report has no latency column
        self.assertEqual((r["m1"], r["m2"]), ("cluster-a", None))

    def test_latency_columns_appear_when_the_report_has_latency(self):
        c = dict(C, latency={"avgMs": 3.5, "p95Ms": 6, "maxMs": 90.0, "maxAt": "2026-12-07T04:00:00", "iopsWeightedMs": 5})
        t = self._run([c], [])["tables"]
        self.assertIn("Average latency (ms)", t)
        self.assertIn("Highest latency (ms)", t)

    def test_charts_draw_the_series_and_say_nothing_for_a_flat_or_single_point(self):
        r = self._run([C], [])
        self.assertIn("<polyline", r["chart"])
        self.assertIn("top of the chart 4", r["chart"])
        self.assertEqual(r["flat"], "")


if __name__ == "__main__":
    unittest.main()
