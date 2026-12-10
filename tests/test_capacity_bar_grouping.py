"""Storage Capacity by System: the nodes of one cluster sit side by side, clusters are ranked by their total physical used and taken whole.
Helper cut out of app.js and run in node (skipped without it). ARIA_APP_JS replaces the source file for mutation checks."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
APP = os.environ.get("ARIA_APP_JS") or str(ROOT / "app.js")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const fn = n => { const i = src.indexOf('function ' + n + '('); if (i < 0) throw new Error('missing ' + n); return src.slice(i, src.indexOf('\n}\n', i) + 3); };
const ctx = { console, Set, Map, Array, String, _unitOf: s => ({ key: String(s.clusterName).toLowerCase() }) };
vm.createContext(ctx);
vm.runInContext(fn('_capBarSystems') + '\nthis.f = _capBarSystems;', ctx);
const d = JSON.parse(process.argv[3]);
console.log(JSON.stringify(ctx.f(d.systems.map(s => ({ systemName: s.n, clusterName: s.c, efficiency: { physicalUsedTB: s.u } })), d.max).map(s => s.systemName)));
"""


def run(systems, max_=15):
    if not NODE:
        raise unittest.SkipTest("node not available")
    d = tempfile.mkdtemp()
    h = Path(d) / "h.js"
    h.write_text(HARNESS, encoding="utf-8")
    out = subprocess.run([NODE, str(h), APP, json.dumps({"systems": systems, "max": max_})], capture_output=True, text=True, encoding="utf-8")
    shutil.rmtree(d, ignore_errors=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


class CapacityBarGrouping(unittest.TestCase):
    def test_nodes_of_a_cluster_are_adjacent(self):
        s = [{"n": "A-1", "c": "CA", "u": 50}, {"n": "B-1", "c": "CB", "u": 40}, {"n": "A-2", "c": "CA", "u": 10}, {"n": "B-2", "c": "CB", "u": 30}]
        self.assertEqual(run(s), ["B-1", "B-2", "A-1", "A-2"])   # CB 70 TB beats CA 60 TB; nodes in name order

    def test_a_cluster_is_never_cut(self):
        s = [{"n": "X-%d" % i, "c": "CX", "u": 5} for i in range(1, 4)] + [{"n": "Y-1", "c": "CY", "u": 1}, {"n": "Y-2", "c": "CY", "u": 1}]
        self.assertEqual(run(s, 4), ["X-1", "X-2", "X-3"])   # 3 + 2 > 4: the smaller cluster does not fit and is left out whole

    def test_a_smaller_cluster_fills_the_space(self):
        s = [{"n": "A-1", "c": "CA", "u": 9}, {"n": "A-2", "c": "CA", "u": 9}, {"n": "A-3", "c": "CA", "u": 9}, {"n": "B-1", "c": "CB", "u": 5}, {"n": "B-2", "c": "CB", "u": 5}, {"n": "C-1", "c": "CC", "u": 1}]
        self.assertEqual(run(s, 4), ["A-1", "A-2", "A-3", "C-1"])   # CB (2 nodes) does not fit after CA (3); CC (1) does

    def test_systems_without_data_are_left_out_and_numbers_sort_naturally(self):
        s = [{"n": "N-10", "c": "CN", "u": 5}, {"n": "N-2", "c": "CN", "u": 5}, {"n": "Z-1", "c": "CZ", "u": 0}]
        self.assertEqual(run(s), ["N-2", "N-10"])


if __name__ == "__main__":
    unittest.main()
