"""Directly read ONTAP systems get shelf, service processor and drive firmware and hardware dates in the shape the firmware-currency and lifecycle code reads."""
import json
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCRIPT = r"""
global.window = global;
global.state = { systems: [], selectedSystem: null, firmwareBaselines: { ontap: { latestGA: '9.20.1', latestByBranch: { '9.12.1': '9.12.1P20' } }, spBmc: { byModel: { A300: '5.8' } }, diskFirmware: { byModel: { X371_S6CME004A10: 'NA04' } } } };
global._getEoaDates = () => ({ A300: { eoaDate: '2021-06', eosDate: '2026-06', replacement: 'AFF A50' } });
global.enrichSystemTelemetry = s => s;
const DD = require(process.argv[1]); window.DirectDocs = DD;
const entries = JSON.parse(process.argv[2]);
window.DirectFleet = { loaded: true, dark: false, forCustomers: () => DD.dedupe(entries) };
require(process.argv[3]);
window.DirectAdapter.merge();
console.log(JSON.stringify(state.systems.map(s => ({ n: s.systemName, eoa: s.hwEndOfAvailability, eos: s.hwEndOfSupport, sf: s.systemFirmware, sh: s.shelves && s.shelves.length, ss: s.shelvesSummary, rd: s.recommendedDriveFirmwares,
  mb: s.motherboardFirmware, drv: s.shelves && s.shelves[0] && s.shelves[0].drives.drives.length }))));
"""

FACTS = {"identity": {"product": "ONTAP", "name": "cl1", "os_version": "9.12.1", "models": ["AFF-A300"]},
         "nodes": [{"name": "cl1-01", "serial": "S1", "model": "AFF-A300", "version": "9.12.1", "sp_firmware": "5.7", "sp_type": "SP", "sp_state": "online"},
                   {"name": "cl1-02", "serial": "S2", "model": "AFF-A300", "version": "9.12.1", "sp_firmware": "5.8", "sp_type": "SP", "sp_state": "online"}],
         "capacity": {"size_tb": 10, "used_tb": 4, "aggregates": []},
         "extra": {"shelves": [{"name": "1.0", "model": "DS224C", "module_type": "iom12", "modules": 2, "firmware": ["0260"]}]},
         "analysis": {"drive_by_shelf": [{"shelf": "1.0", "model": "X371_S6CME004A10", "firmware": "NA03", "drives": 3}], "drive_firmware": [{"model": "X371_S6CME004A10", "firmware": "NA03", "drives": 3}]},
         "findings": []}


class FirmwareDates(unittest.TestCase):
    def test_mapping(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        entry = {"source": {"id": 1, "label": "x", "customer": "Acme", "site": "Hq"}, "collected_at": "2026-10-20T10:00:00Z", "facts": FACTS, "history": []}
        r = subprocess.run([node, "-e", SCRIPT, os.path.join(ROOT, "direct_docs.js"), json.dumps([entry]), os.path.join(ROOT, "direct_adapter.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        recs = json.loads(r.stdout)
        self.assertEqual(len(recs), 2)
        a = recs[0]
        self.assertEqual((a["eoa"], a["eos"]), ("2021-06-30", "2026-06-30"))
        self.assertEqual(a["sf"], {"type": "SP", "currentVersion": "5.7", "recommendedVersion": "5.8", "state": "online"})
        self.assertEqual(a["mb"], {"type": "BIOS", "basis": "ONTAP image", "currentVersion": "9.12.1 (bundled with ONTAP)", "recommendedVersion": "9.12.1P20 (bundled with ONTAP)"})
        self.assertEqual(a["sh"], 1)
        self.assertEqual(a["drv"], 3)
        self.assertEqual(a["ss"][0]["shelfModuleName"], "IOM12")
        self.assertEqual(a["ss"][0]["firmware"]["currentVersion"], "0260")
        self.assertEqual(a["rd"], {"X371_S6CME004A10": "NA04"})
        self.assertIsNone(recs[1].get("sh"))         # shelves belong to the cluster: carried once


if __name__ == "__main__":
    unittest.main()
