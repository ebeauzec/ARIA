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



class AuditedShapes(unittest.TestCase):
    """Shapes checked against NetApp's public references (2026-11-09): SNMP communities are SNMP users with the community method; the service processor status values are
    those of 'system service-processor show'; the cluster security object has tls.protocol_versions."""

    def test_ontap_extra_findings(self):
        import sys
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import direct_extra as dx
        ex, f = dx.normalise_ontap({"snmp": {"enabled": True}, "snmp_users": [{"name": "public", "authentication_method": "community"}, {"name": "monitor", "authentication_method": "usm"}],
                                    "security_config": {"tls": {"protocol_versions": ["TLSv1.2", "TLSv1"]}}, "login_banner": [{"scope": "cluster"}],
                                    "auto_update": {"enabled": False}, "auto_update_cfg": [{"category": "disk_firmware", "action": "confirm"}],
                                    "shelves": [{"name": "1.0", "module_type": "iom12", "frus": [{"type": "module", "state": "ok", "firmware_version": "0260"}]},
                                                {"name": "1.1", "module_type": "iom12", "frus": [{"type": "module", "state": "ok", "firmware_version": "0270"}]}]})
        ids = {x["id"] for x in f}
        self.assertTrue({"snmp-default-community", "tls-old-versions", "login-banner-none", "auto-update-off", "shelf-firmware-mixed"} <= ids)
        self.assertEqual(ex["snmp"]["communities"], 1)
        self.assertEqual(ex["auto_update"]["categories"], [{"category": "disk_firmware", "action": "confirm"}])

    def test_sp_findings_use_documented_status_values(self):
        import sys
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import direct_ontap as do
        nodes = [{"name": "a", "sp_state": "updating"}, {"name": "b", "sp_state": "rebooting"}, {"name": "c", "sp_state": "offline"}, {"name": "d", "sp_state": "online", "sp_backup_current": False}]
        class D(dict):                       # any key the other checks look at is empty: only the service processor findings are under test
            def __missing__(self, k):
                return []
        health = D(takeover_not_possible=[], nodes_not_healthy=[], ntp_known=True, ntp_servers=3, autosupport_enabled=True, raid_options={})
        f = do.derive_findings(D(name="cl"), nodes, D(used_pct=10, aggregates=[]), D(offline=[], full=[], no_snapshot_policy=[], anti_ransomware={}), [], D(unhealthy=[], lagging=[], metrocluster=None), D(certificates=[]), health)
        sp = [x for x in f if x["id"] == "sp-not-online"]
        self.assertEqual(sp[0]["evidence"]["nodes"], ["c"])
        self.assertFalse([x for x in f if x["id"] == "sp-backup-image"])


if __name__ == "__main__":
    unittest.main()
