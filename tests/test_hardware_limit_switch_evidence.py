"""
test_hardware_limit_switch_evidence.py - a switch-model "Hardware limit" claim names the device it came from.
================================================================================================================
Owner, 2026-12-20, looking at a real OS Upgrade Roadmap card for a customer: "how do i know that this switch
is in fact deployed/installed, if i have no switch information collected?" The card said "Hardware
limit: Cisco Nexus 5596 switches (ONTAP 9.11.1 and later do not support them)" with nothing to check it
against -- unlike a controller (the system itself) or a shelf module (listed in that system's own shelf
inventory), a switch is a separate box the reader cannot otherwise confirm anywhere else in the app.

`_dfUpgradeLimits` (app.js) already reads this from real harvested data (`x.switches`, Active IQ's own
cluster.switches field -- see the comment above its switch-matching line), so the claim was never a guess; the
bug was that the evidence it was built from (which device, whether Active IQ's switch health monitor (CSHM)
actually confirms it) was discarded before it reached the card. Fixed by carrying a `devices` list on each
'switch'-kind limit item and having `_dfLimitsText` (the one shared computation every document and card reads)
append it as "confirmed by: <device> (CSHM monitored|not CSHM monitored[, S/N ...])" -- so a reader can go
check that exact device in the Cabling & Shelves switch roster instead of taking the model name on faith.

Runs the real `_dfUpgradeLimits` and `_dfLimitsText` in a node vm sandbox (the same pattern as
test_recommended_cell.py). `_platformFamily` is stubbed to a trivial `() => 'ontap'` rather than extracting its
whole dependency tree, since this test only exercises ONTAP systems and platform detection is not what's under
test here.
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
const names = ['_dfLimitModelKey', '_dfUpgradeLimits', '_dfUpgradeCeiling', '_dfLimitsBlock', '_dfLimitsText', '_dfVerParse', '_dfVerCmp'];
const code = [cnst('_UPG_LIMIT_PLATFORM'), cnst('_UPG_LIMIT_SHELF'), cnst('_UPG_LIMIT_SWITCH')].concat(names.map(fn)).join('\n');
const input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const ctx = {
  console, Set, Map, WeakMap, Object, Array, String, Number, parseInt, isNaN, Math, JSON,
  state: { systems: input.systems },
  _platformFamily: () => 'ontap',
  _UPG_LIMIT_SOURCE: 'https://docs.netapp.com/us-en/ontap-systems/eoa-hardware.html',
  _dfLimitMemo: null,
};
vm.createContext(ctx);
vm.runInContext(code + '\nthis.__api = { _dfUpgradeLimits, _dfLimitsText };', ctx);
const sys = input.systems.find(s => s.serialNumber === input.target);
const limits = ctx.__api._dfUpgradeLimits(sys);
console.log(JSON.stringify({ limits, text: ctx.__api._dfLimitsText(limits) }));
"""


def ontap_system(serial, switches):
    return {
        "serialNumber": serial, "customerName": "Customer A", "clusterName": "cluster-01",
        "systemName": serial, "model": "AFF C190", "ontapVersion": "9.16.1P16HF1", "osVersion": "9.16.1P16HF1",
        "shelves": [], "switches": switches, "risks": [],
    }


def run(systems, target):
    with tempfile.TemporaryDirectory() as d:
        h = Path(d) / "h.js"
        h.write_text(HARNESS, encoding="utf-8")
        f = Path(d) / "in.json"
        f.write_text(json.dumps({"systems": systems, "target": target}), encoding="utf-8")
        r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), str(f)], capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)


@unittest.skipIf(NODE is None, "node is not installed")
class SwitchHardwareLimitEvidence(unittest.TestCase):
    def test_monitored_switch_device_is_named_in_the_text(self):
        sys_ = ontap_system("S1", [{"type": "Cluster Interconnect", "model": "Nexus 5596", "deviceName": "sw-1", "isMonitored": True, "serialNumber": "FOC12345"}])
        out = run([sys_], "S1")
        self.assertEqual(len(out["limits"]), 1)
        self.assertEqual(out["limits"][0]["devices"], ["sw-1 (CSHM monitored, S/N FOC12345)"])
        self.assertIn("confirmed by: sw-1 (CSHM monitored, S/N FOC12345)", out["text"])

    def test_unmonitored_switch_is_marked_as_such(self):
        sys_ = ontap_system("S2", [{"type": "Cluster Interconnect", "model": "Nexus 5596", "deviceName": "sw-2", "isMonitored": False}])
        out = run([sys_], "S2")
        self.assertIn("not CSHM monitored", out["text"])

    def test_switch_with_no_real_serial_shows_no_sn(self):
        # server.py sets serialNumber to the literal "Not available" when Active IQ reports none --
        # that placeholder must not be printed as if it were a real S/N.
        sys_ = ontap_system("S5", [{"type": "Cluster Interconnect", "model": "Nexus 5596", "deviceName": "sw-5", "isMonitored": True, "serialNumber": "Not available"}])
        out = run([sys_], "S5")
        self.assertEqual(out["limits"][0]["devices"], ["sw-5 (CSHM monitored)"])
        self.assertNotIn("S/N", out["text"])

    def test_management_switch_is_ignored_and_leaves_no_evidence(self):
        sys_ = ontap_system("S3", [{"type": "Management", "model": "Nexus 5596", "deviceName": "mgmt-sw"}])
        out = run([sys_], "S3")
        self.assertEqual(out["limits"], [])

    def test_two_matching_switches_both_named(self):
        sys_ = ontap_system("S4", [
            {"type": "Cluster Interconnect", "model": "Nexus 5596", "deviceName": "sw-a", "isMonitored": True},
            {"type": "Cluster Interconnect", "model": "Nexus 5596", "deviceName": "sw-b", "isMonitored": False},
        ])
        out = run([sys_], "S4")
        self.assertEqual(len(out["limits"]), 1)
        self.assertEqual(set(out["limits"][0]["devices"]), {"sw-a (CSHM monitored)", "sw-b (not CSHM monitored)"})


if __name__ == "__main__":
    unittest.main()
