"""Used above usable capacity is split by cause from Active IQ's own fields: MetroCluster partner-site aggregates, aggregates of a decommissioned node (app.js _capOverKind / _capOverParts)."""
import json, shutil, subprocess, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[1], 'utf8');
const a = src.indexOf('const _capNorm'), b = src.indexOf('function _capHasFabricPool(');
const ctx = { console, String, Math, Object, Array, Map, state: { retiredSystems: [{ hostName: 'NODE-B06', customer: { name: 'Acme' } }] } };
vm.createContext(ctx);
vm.runInContext(src.slice(a, b) + '\nthis.k = _capOverKind; this.p = _capOverParts;', ctx);
const f = names => ({ forecasts: names.map(n => ({ name: n })) });
const mc = { customerName: 'Acme', systemName: 'ecc-nas5', mcConfigType: 'EIGHT_NODE_FABRIC', mcDrClusterName: 'CDC', aggregateDetail: f(['cdcnas5_aggr1', 'eccnas5_aggr1']) };
const gone = { customerName: 'Acme', systemName: 'node-a05', aggregateDetail: f(['aggr6_sas_NODE-B06', 'aggr5_sas_node-a05']) };
const plain = { customerName: 'Acme', systemName: 'x1', mcConfigType: 'EIGHT_NODE_FABRIC', mcDrClusterName: 'CDC', aggregateDetail: f(['aggr1_n1', 'aggr2_n1']) };
const plain0 = { customerName: 'Acme', systemName: 'y1', aggregateDetail: f(['aggr1_y1']) };
const other = { customerName: 'Other', systemName: 'node-a05', aggregateDetail: f(['aggr6_sas_NODE-B06']) };
console.log(JSON.stringify([ctx.k(mc), ctx.k(gone), ctx.k(plain), ctx.k(other), ctx.p({ over: 100, tier: 0, fp: false, nodes: [mc] }), ctx.p({ over: 100, tier: 30, fp: true, nodes: [gone] }), ctx.p({ over: 911, total: 7.6, tier: 0, fp: false, nodes: [plain0] }), ctx.p({ over: 50, total: 40, tier: 0, fp: false, nodes: [plain0] })]));
"""


class CapSlices(unittest.TestCase):
    def test_kinds_and_parts(self):
        if not NODE:
            self.skipTest("node not found")
        out = subprocess.run([NODE, "-e", HARNESS, str(ROOT / "app.js")], capture_output=True, text=True, encoding="utf-8")
        r = json.loads(out.stdout)
        self.assertEqual(r[:4], ["mc", "gone", "", ""])   # names alone prove nothing for other systems or other customers
        self.assertEqual(r[4], {"fp": 0, "mc": 100, "gone": 0, "inc": 0, "other": 0})
        self.assertEqual(r[5], {"fp": 30, "mc": 0, "gone": 70, "inc": 0, "other": 0})
        self.assertEqual(r[6], {"fp": 0, "mc": 0, "gone": 0, "inc": 911, "other": 0})      # excess above ten times the usable capacity listed: shown apart
        self.assertEqual(r[7], {"fp": 0, "mc": 0, "gone": 0, "inc": 0, "other": 50})       # a modest excess stays "over usable"


if __name__ == "__main__":
    unittest.main()
