"""direct_adapter.js: Active IQ's records are always kept; a directly read system is added only when Active IQ does not list it (same serial number, or same cluster of the same customer). Dark site mode replaces Active IQ's list."""
import json
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCRIPT = r"""
global.window = global; global.state = { systems: [], selectedSystem: null };
global.enrichSystemTelemetry = s => Object.assign({}, s, { enriched: true });
const DD = require(process.argv[1]); window.DirectDocs = DD;
const entries = JSON.parse(process.argv[2]);
window.DirectFleet = { loaded: true, dark: false, forCustomers: () => DD.dedupe(entries) };
require(process.argv[3]);
const A = window.DirectAdapter, out = {};
state.systems = [{ serialNumber: 'AIQ-1' }];
out.withAiq = [A.merge(), state.systems.length];
state.systems = []; A.lastSig = '';
out.empty = [A.merge(), state.systems.length];
out.recs = state.systems.map(s => ({ n: s.systemName, c: s.clusterName, v: s.ontapVersion, pt: s.platformType, d: s._direct, src: s._source, r: (s.risks || []).length, cust: s.customerName, sn: s.serialNumber }));
out.again = A.merge();
state.systems = state.systems.concat([{ serialNumber: 'AIQ-2' }]);
out.aiqArrives = [A.merge(), state.systems.length, state.systems.filter(s => s._direct).length];
state.systems = [{ serialNumber: 'S1', customerName: 'Acme', clusterName: 'cl1' }]; A.lastSig = '';
out.overlap = [A.merge(), state.systems.filter(s => s._direct).map(s => s.systemName).sort()];
state.systems = [{ serialNumber: 'S1', customerName: 'Acme', clusterName: 'cl1', osVersion: '9.99.9', risks: [{ description: 't' }] }]; A.lastSig = '';
A.merge(); const hit = state.systems.find(s => s.serialNumber === 'S1');
out.fill = { os: hit.osVersion, filled: Object.keys(hit._directFilled || {}).sort(), risks: (hit.risks || []).length, src: (hit.risks || []).map(r => r.source || ''), matched: hit._directMatched === true };
Object.defineProperty(window.DirectFleet, 'dark', { get: () => true });
state.systems = [{ serialNumber: 'AIQ-3' }]; A.lastSig = '';
out.dark = [A.merge(), state.systems.length, state.systems.every(s => s._direct)];
console.log(JSON.stringify(out));
"""


def entry(facts, customer="Acme"):
    return {"source": {"id": 1, "label": "x", "customer": customer, "site": "Hq"}, "collected_at": "2026-10-20T10:00:00Z", "facts": facts, "history": []}


class AdapterTests(unittest.TestCase):
    def run_js(self, entries):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, "-e", SCRIPT, os.path.join(ROOT, "direct_docs.js"), json.dumps(entries), os.path.join(ROOT, "direct_adapter.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_direct_read_fills_only_what_active_iq_leaves_empty(self):
        ontap = {"identity": {"product": "ONTAP", "name": "cl1", "os_version": "NetApp Release 9.16.1", "models": ["AFF-A30"]}, "nodes": [{"name": "cl1-01", "serial": "S1", "model": "AFF-A30", "version": "9.16.1", "uptime_days": 3}],
                 "capacity": {"aggregates": [{"size_tb": 10, "used_tb": 4}]}, "findings": [{"id": "x", "severity": "high", "title": "Different direct finding"}]}
        out = self.run_js([entry(ontap)])
        f = out["fill"]
        self.assertEqual(f["os"], "9.99.9")                      # Active IQ's own value is never replaced
        self.assertIn("lastRebootTime", f["filled"])             # an empty field is taken from the direct read
        self.assertNotIn("osVersion", f["filled"])
        self.assertEqual(f["risks"], 2)                          # Active IQ's finding plus the one the system itself shows
        self.assertEqual(f["src"], ["", "direct"])
        self.assertTrue(f["matched"])

    def test_records_are_added_only_without_active_iq(self):
        ontap = {"identity": {"product": "ONTAP", "name": "cl1", "os_version": "NetApp Release 9.16.1", "models": ["AFF-A30"]}, "nodes": [{"name": "cl1-01", "serial": "S1", "model": "AFF-A30", "version": "NetApp Release 9.16.1"}, {"name": "cl1-02", "serial": "S2", "model": "AFF-A30", "version": "NetApp Release 9.16.1"}],
                 "capacity": {"aggregates": [{"size_tb": 10, "used_tb": 4}]}, "findings": [{"id": "x", "severity": "high", "title": "t"}]}
        es = {"identity": {"product": "E-Series", "name": "es1", "serial": "E1", "model": "EF600", "os_version": "08.90.00.00"}, "capacity": {"total_tb": 50, "used_tb": 20}}
        fa = {"identity": {"product": "FlashArray", "name": "fa1", "id": "fa-1", "model": "FA-X", "os_version": "6.7.2"}, "capacity": {"capacity_tb": 100, "used_tb": 40}}
        out = self.run_js([entry(ontap), entry(es), entry(fa)])
        self.assertEqual(out["withAiq"], [True, 5])              # Active IQ's system stays and the four direct ones are added
        self.assertEqual(out["empty"], [True, 4])                # two ONTAP nodes, one array, one array
        by = {r["n"]: r for r in out["recs"]}
        self.assertEqual(by["cl1-01"]["c"], "cl1")
        self.assertEqual(by["cl1-01"]["v"], "9.16.1")
        self.assertEqual(by["cl1-01"]["r"], 1)
        self.assertEqual(by["es1"]["pt"], "E-SERIES")
        self.assertEqual(by["fa1"]["pt"], "FLASHARRAY")
        self.assertTrue(all(r["d"] and r["src"] == "direct" and r["cust"] == "Acme" for r in out["recs"]))
        self.assertFalse(out["again"])                           # unchanged reads: no rebuild
        self.assertEqual(out["aiqArrives"], [False, 5, 4])        # Active IQ's list gained a system: the direct ones stay
        self.assertEqual(out["overlap"], [True, ["es1", "fa1"]]) # Active IQ lists cluster cl1 (by serial and by name): its direct nodes are dropped
        self.assertEqual(out["dark"], [True, 4, True])           # dark site mode: Active IQ's systems are replaced by the direct ones


if __name__ == "__main__":
    unittest.main()
