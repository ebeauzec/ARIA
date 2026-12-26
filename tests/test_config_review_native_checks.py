"""test_config_review_native_checks.py - the Configuration Review's 11 native Active IQ checks never fired, for
any customer, fleet-wide.
===========================================================================================================
Owner asked why the Configuration Review deliverable was completely empty for one real customer (an all-ONTAP
shop) and not for others. Investigated against the live harvest cache: that customer genuinely has none of the
three AutoTAM-derived checks this review also runs (symmetric HA pairs, uniform broadcast-domain MTUs, AutoSupport
over HTTPS everywhere, no card-firmware known issues, no E-Series/StorageGRID units) -- so their empty review is
correct on its own. But that investigation also turned up a separate, real, fleet-wide bug: `_cfgReview` (app.js)
matches its 11 native Active-IQ-sourced checks (unsupported slot, shelf cabling, unowned drives, takeover not
possible, auto giveback off, duplicate cluster LIFs, offline cluster port, weak intercluster LIFs, Service
Processor unconfigured, SMTP AutoSupport, MetroCluster mediator/switchover) against `risk.description` and
`risk.title` -- fields that do not exist anywhere on a real Active IQ risk object (confirmed against the live
harvest cache: the real fields are `shortName` and `riskDetail`, the same fallback every other risk-text read in
app.js already uses). So none of those 11 checks had ever matched a real finding, for any customer -- confirmed
live: a fleet-wide scan of the real harvest cache for text matching those 11 patterns in the real `shortName`/
`riskDetail` fields found genuine hits for 35 customers whose Configuration Reviews were silently missing them.

Runs the real `_cfgReview` and `_CFG_CHECKS` in a node vm sandbox (the same pattern as
test_hardware_limit_switch_evidence.py / test_recommended_cell.py). `getClusters` is stubbed to return one
hand-built unit (kind 'array', so the test exercises only the native-check loop, not the HA/MTU/AutoSupport
checks that need their own adapter/network-port fixtures) carrying one real-shaped risk: `shortName`/`riskDetail`
text that matches the 'unowned drives' check's pattern, and no `description`/`title` field at all, matching a
real Active IQ risk record.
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
const cnst = n => { const i = src.indexOf('const ' + n + ' = ['); if (i < 0) throw new Error('missing ' + n); const j = src.indexOf('\n];', i); return src.slice(i, j + 3); };
const line = n => { const i = src.indexOf('const ' + n + ' = '); if (i < 0) throw new Error('missing ' + n); const j = src.indexOf('\n', i); return src.slice(i, j); };
const code = [line('_UNOWNED_CMD'), cnst('_CFG_CHECKS'), line('_spClip'), fn('_cfgReview')].join('\n');
const input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const ctx = {
  console, Set, Map, Object, Array, String, Number, Math, JSON, Infinity, isNaN, Date,
  getClusters: () => input.units,
  _dfHardeningRows: () => ({ rows: [], evaluated: 0 }),
};
vm.createContext(ctx);
vm.runInContext(code + '\nthis.__api = { _cfgReview };', ctx);
console.log(JSON.stringify(ctx.__api._cfgReview(input.units)));
"""


def unit_with_risk(risk):
    return {
        "key": "u1", "name": "cluster-01", "kind": "array", "customer": "Customer A", "nodeCount": 2,
        "nodes": [{"serialNumber": "S1", "systemName": "node1"}, {"serialNumber": "S2", "systemName": "node2"}],
        "risks": [{"risk": risk, "serials": ["S1"], "nodeSpecific": False}],
    }


class ConfigReviewNativeAiqChecks(unittest.TestCase):
    def setUp(self):
        if not NODE:
            self.skipTest("node not on PATH")

    def _run(self, units):
        with tempfile.TemporaryDirectory() as d:
            harness = Path(d) / "harness.js"
            harness.write_text(HARNESS, encoding="utf-8")
            input_path = Path(d) / "input.json"
            input_path.write_text(json.dumps({"units": units}), encoding="utf-8")
            out = subprocess.run(
                [NODE, str(harness), str(ROOT / "app.js"), str(input_path)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(out.returncode, 0, out.stderr)
            return json.loads(out.stdout)

    def test_real_shaped_risk_with_no_description_or_title_field_is_matched(self):
        # a real Active IQ risk object: shortName/riskDetail only, no description, no title
        risk = {
            "severity": "medium", "shortName": "Unowned drives or partitions found",
            "riskDetail": "Cluster cluster-01 has unowned drives or partitions found on it.",
            "riskId": "1", "ack": False,
        }
        v = self._run([unit_with_risk(risk)])
        self.assertEqual(len(v["rows"]), 1)
        self.assertEqual(v["rows"][0]["id"], "unowned")

    def test_no_matching_text_anywhere_yields_no_row(self):
        risk = {"severity": "medium", "shortName": "Something unrelated", "riskDetail": "Nothing to see here.", "riskId": "2", "ack": False}
        v = self._run([unit_with_risk(risk)])
        self.assertEqual(len(v["rows"]), 0)


if __name__ == "__main__":
    unittest.main()
