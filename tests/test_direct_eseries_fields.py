"""E-Series and ONTAP direct reads fill the fields Active IQ would give (AutoSupport state, last reboot, controller and battery state, unconfigured capacity, adapters, automatic update
settings). Field names are the ones published in NetApp's SANtricity SDK and ONTAP REST reference (docs/STORAGE_API_FACTS.md)."""
import json, os, shutil, subprocess, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import direct_santricity as ds  # noqa: E402

SCRIPT = r"""
global.window = global; global.state = { systems: [], selectedSystem: null };
global.enrichSystemTelemetry = s => s;
const DD = require(process.argv[1]); window.DirectDocs = DD;
const entries = JSON.parse(process.argv[2]);
window.DirectFleet = { loaded: true, dark: false, forCustomers: () => DD.dedupe(entries) };
require(process.argv[3]);
window.DirectAdapter.merge();
console.log(JSON.stringify(state.systems.map(s => ({ n: s.systemName, asup: s.asupStatus, boot: s.lastRebootTime, hw: s.eseriesHardware, cap: s.eseriesCapacity, au: s.autoUpdateSettings, ad: (s.platformExtras || {}).adapters }))));
"""


def run(facts_list):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node not installed")
    entries = [{"source": {"id": i + 1, "label": "x", "customer": "Acme", "site": "Hq"}, "collected_at": "2026-10-20T10:00:00Z", "facts": f, "history": []} for i, f in enumerate(facts_list)]
    r = subprocess.run([node, "-e", SCRIPT, os.path.join(ROOT, "direct_docs.js"), json.dumps(entries), os.path.join(ROOT, "direct_adapter.js")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


class Fields(unittest.TestCase):
    def test_eseries_asup_reboot_hardware_and_unconfigured_space(self):
        TB = 1024 ** 4
        raw = {"system": {"name": "es1", "model": "2824", "fwVersion": "08.90.00.00", "nvsramVersion": "N1", "bootTime": "2026-10-01T06:30:00.000Z", "unconfiguredSpace": 2 * TB, "chassisSerialNumber": "E1", "status": "optimal"},
               "controllers": [{"status": "optimal", "physicalLocation": {"label": "A", "slot": 1, "trayRef": "t1"}, "modelName": "2824", "appVersion": "08.90", "cacheMemorySize": 32768},
                               {"status": "optimal", "physicalLocation": {"label": "B", "slot": 2, "trayRef": "t1"}, "modelName": "2824", "appVersion": "08.90", "cacheMemorySize": 32768}],
               "drives": [{"status": "optimal", "physicalLocation": {"slot": 1, "trayRef": "t1"}, "driveMediaType": "ssd", "rawCapacity": 3840 * 10 ** 9}],
               "pools": [{"label": "p", "totalRaidedSpace": 10 * TB, "usedSpace": 4 * TB, "freeSpace": 6 * TB, "raidLevel": "raid6", "state": "complete"}],
               "volumes": [], "hosts": [], "failures": [], "hardware": {"nvsramVersion": "N1", "batteries": [{"status": "optimal", "physicalLocation": {"slot": 1, "trayRef": "t1"}}, {"status": "optimal", "physicalLocation": {"slot": 2, "trayRef": "t1"}}]},
               "asup": {"asupEnabled": True, "destinationAddress": "x"}}
        p = ds.normalise(raw)
        self.assertEqual(p["asup"]["enabled"], True)
        self.assertEqual(p["capacity"]["unconfigured_tb"], 2.0)
        self.assertEqual(p["hardware"]["controllers"][0]["cache_gb"], 32.0)
        self.assertEqual(p["hardware"]["controllers"][0]["battery"], "Optimal")
        out = run([p])
        r = out[0]
        self.assertEqual(r["asup"], "enabled")
        self.assertTrue(r["boot"].startswith("2026-10-01"))
        self.assertEqual(len(r["hw"]["controllers"]), 2)
        self.assertEqual(r["hw"]["controllers"][0]["nvsram"], "N1")
        self.assertEqual(r["cap"]["unconfiguredTB"], 2.0)

    def test_ontap_adapters_and_auto_update(self):
        ontap = {"identity": {"product": "ONTAP", "name": "cl1", "os_version": "NetApp Release 9.16.1", "models": ["AFF-A30"]},
                 "nodes": [{"name": "cl1-01", "serial": "S1", "model": "AFF-A30", "version": "NetApp Release 9.16.1"}],
                 "capacity": {"aggregates": [{"size_tb": 10, "used_tb": 4}]}, "findings": [],
                 "analysis": {"fc_ports": [{"node": "cl1-01", "name": "1a", "state": "online"}, {"node": "cl1-01", "name": "1b", "state": "offline"}, {"node": "cl1-01", "name": "2a", "state": "online"}]},
                 "extra": {"auto_update": {"enabled": True, "categories": [{"category": "disk_fw", "action": "automatic"}, {"category": "sp_bmc_fw", "action": "confirm"}, {"category": "system_files", "action": "automatic"}]}}}
        r = run([ontap])[0]
        self.assertEqual(r["au"], {"storageFirmware": "automatic", "spbmc": "confirm", "systemFile": "automatic"})
        self.assertEqual([(a["slot"], a["ports"]) for a in r["ad"]], [("1", 2), ("2", 1)])
        self.assertEqual(r["ad"][0]["fc"][1]["state"], "OFFLINE")


if __name__ == "__main__":
    unittest.main()
