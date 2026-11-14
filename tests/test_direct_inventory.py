"""The inventory a directly read ONTAP cluster reports about itself (tools/direct_ontap_inventory.py) and how direct_adapter.js turns it into the shapes Active IQ gives
for the same things: system type, storage path configuration, network ports, SVMs with their logical interfaces, licences, aggregate detail.

Nothing here is estimated: a value is what the cluster says, a count of what it says, or a documented naming rule applied to what it says (AFF/ASA/AFX in the model name, the
documented values of `storage_configuration`, the documented built-in service policies). Where the cluster does not say, the field stays empty.
"""
import json
import os
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tools", "dev"))
import direct_ontap as do  # noqa: E402
import direct_ontap_inventory as inv  # noqa: E402
from direct_sim import Sim  # noqa: E402


RAW = {
    "nodes": [{"name": "n1"}, {"name": "n2"}],
    "ports": [
        {"node": {"name": "n1"}, "name": "e0M", "type": "physical", "state": "up", "enabled": True, "speed": 1000, "mtu": 1500, "mac_address": "02:a0:98:00:00:01", "broadcast_domain": {"name": "Mgmt"}, "ipspace": {"name": "Default"}},
        {"node": {"name": "n1"}, "name": "e3a", "type": "physical", "state": "up", "enabled": True, "speed": 100000, "mtu": 9000, "broadcast_domain": {"name": "Cluster"}, "ipspace": {"name": "Cluster"}},
        {"node": {"name": "n1"}, "name": "e4a", "type": "physical", "state": "down", "enabled": True, "speed": 0, "mtu": 9000},
        {"node": {"name": "n1"}, "name": "a0a", "type": "lag", "state": "up", "enabled": True, "speed": 25000, "mtu": 9000, "broadcast_domain": {"name": "Data"}, "ipspace": {"name": "Default"},
         "lag": {"member_ports": [{"name": "e4a", "node": {"name": "n1"}}]}},
        {"node": {"name": "n2"}, "name": "e0M", "type": "physical", "state": "up", "enabled": True, "speed": 1000, "mtu": 1500, "broadcast_domain": {"name": "Mgmt"}, "ipspace": {"name": "Default"}},
    ],
    "interfaces": [
        {"name": "n1_clus1", "svm": {"name": "Cluster"}, "state": "up", "enabled": True, "ip": {"address": "169.254.1.1"}, "service_policy": {"name": "default-cluster"},
         "location": {"home_node": {"name": "n1"}, "home_port": {"name": "e3a"}, "node": {"name": "n1"}, "port": {"name": "e3a"}, "is_home": True, "failover": "home_port_only"}},
        {"name": "n1_icl1", "svm": {"name": "cl1"}, "state": "up", "enabled": True, "ip": {"address": "198.51.100.1"}, "service_policy": {"name": "default-intercluster"},
         "location": {"home_node": {"name": "n1"}, "home_port": {"name": "a0a"}, "node": {"name": "n1"}, "port": {"name": "a0a"}, "is_home": True}},
        {"name": "n1_mgmt1", "svm": {"name": "cl1"}, "state": "up", "enabled": True, "ip": {"address": "192.0.2.11"}, "service_policy": {"name": "default-management"},
         "location": {"home_node": {"name": "n1"}, "home_port": {"name": "e0M"}, "node": {"name": "n1"}, "port": {"name": "e0M"}, "is_home": True}},
        {"name": "cluster_mgmt", "svm": {"name": "cl1"}, "state": "up", "enabled": True, "ip": {"address": "192.0.2.5"}, "service_policy": {"name": "default-management"},
         "location": {"home_node": {"name": "n2"}, "home_port": {"name": "e0M"}, "node": {"name": "n2"}, "port": {"name": "e0M"}, "is_home": True}},
        {"name": "nfs1", "svm": {"name": "svm0"}, "state": "up", "enabled": True, "ip": {"address": "203.0.113.10"}, "service_policy": {"name": "default-data-files"}, "services": ["data_core", "data_nfs", "data_cifs"],
         "location": {"home_node": {"name": "n1"}, "home_port": {"name": "a0a"}, "node": {"name": "n2"}, "port": {"name": "a0a"}, "is_home": False, "failover": "default"}},
        {"name": "blk1", "svm": {"name": "svm1"}, "state": "down", "enabled": True, "ip": {"address": "203.0.113.20"}, "service_policy": {"name": "default-data-blocks"},
         "location": {"home_node": {"name": "n2"}, "home_port": {"name": "a0a"}, "node": {"name": "n2"}, "port": {"name": "a0a"}, "is_home": True}},
        {"name": "custom1", "svm": {"name": "svm1"}, "state": "up", "enabled": False, "service_policy": {"name": "my-policy"}, "services": ["data-nvme-tcp"],
         "location": {"home_node": {"name": "n2"}, "home_port": {"name": "a0a"}, "node": {"name": "n2"}, "port": {"name": "a0a"}, "is_home": True}},
    ],
    "fc_interfaces": [{"name": "fc1", "svm": {"name": "svm1"}, "wwpn": "20:00:00:a0:98:00:00:01", "data_protocol": "fcp", "enabled": True, "state": "up",
                       "location": {"home_node": {"name": "n1"}, "home_port": {"name": "1a"}, "node": {"name": "n1"}, "port": {"name": "1a"}, "is_home": True}},
                      {"name": "fc2", "svm": {"name": "svm1"}, "wwpn": "20:00:00:a0:98:00:00:02", "data_protocol": "fc_nvme", "enabled": True, "state": "up",
                       "location": {"home_node": {"name": "n2"}, "home_port": {"name": "1a"}, "node": {"name": "n2"}, "port": {"name": "1a"}, "is_home": True}}],
    "licenses": [{"name": "nfs", "state": "compliant", "scope": "cluster", "licenses": [{"owner": "cl1", "serial_number": "1-81-0001", "evaluation": False, "active": True}]},
                 {"name": "snaplock", "state": "compliant", "scope": "cluster", "licenses": [{"owner": "cl1", "serial_number": "1-81-0001", "evaluation": True, "active": True, "expiry_time": "2026-12-01T00:00:00Z"}]},
                 {"name": "fcp", "state": "unlicensed", "scope": "not_available"}],
    "svms": [{"uuid": "u-0", "name": "svm0", "subtype": "default"}, {"uuid": "u-1", "name": "svm1", "subtype": "dp_destination"}],
    "aggregates": [{"name": "a1", "space": {"block_storage": {"used": 100}, "efficiency_without_snapshots": {"ratio": 2.5}}}, {"name": "a2", "space": {"block_storage": {"used": 300}, "efficiency_without_snapshots": {"ratio": 3.5}}}],
    "aggr_cloud": [{"name": "a1", "cloud_storage": {"stores": [{"cloud_store": {"name": "s3"}}]}}, {"name": "a2", "cloud_storage": {"stores": []}}],
    "node_hw": [{"name": "n1", "storage_configuration": "multi_path_ha", "hw_assist": {"status": {"enabled": True}}, "nvram": {"battery_state": "battery_ok"}, "is_spares_low": False,
                 "controller": {"failed_fan": {"count": 1}, "failed_power_supply": {"count": 0}, "over_temperature": "normal"}}],
}


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.i = inv.inventory(RAW, {"name": "cl1"}, [{"name": "a1"}, {"name": "a2"}])

    def test_ports_keep_what_the_cluster_says_per_node(self):
        p = self.i["ports"]
        self.assertEqual(len(p), 5)
        e0m = [x for x in p if x["node"] == "n1" and x["name"] == "e0M"][0]
        self.assertEqual((e0m["speed"], e0m["mtu"], e0m["mac"], e0m["broadcast_domain"], e0m["ipspace"]), (1000, 1500, "02:a0:98:00:00:01", "Mgmt", "Default"))
        lag = [x for x in p if x["name"] == "a0a"][0]
        self.assertEqual(lag["lag_members"], [("n1", "e4a")])

    def test_logical_interfaces_carry_location_and_protocols(self):
        l = {x["name"]: x for x in self.i["lifs"]}
        self.assertEqual(l["nfs1"]["protocols"], ["CIFS", "NFS"])            # the services the LIF lists (REST spells them data_nfs, data_cifs)
        self.assertFalse(l["nfs1"]["is_home"])
        self.assertEqual((l["nfs1"]["home_node"], l["nfs1"]["node"]), ("n1", "n2"))
        self.assertEqual(l["blk1"]["protocols"], ["ISCSI"])                  # no services listed: the documented built-in policy default-data-blocks
        self.assertEqual(l["custom1"]["protocols"], ["NVME"])                # the CLI spelling (hyphens) is read too
        self.assertEqual(l["n1_clus1"]["protocols"], [])                     # a cluster LIF serves no data protocol
        self.assertEqual(l["fc1"]["kind"], "fc")
        self.assertEqual((l["fc1"]["protocols"], l["fc2"]["protocols"]), (["FCP"], ["NVME"]))

    def test_system_svms_are_listed_next_to_the_data_svms(self):
        s = {x["name"]: x for x in self.i["svms"]}
        self.assertEqual((s["svm0"]["id"], s["svm0"]["type"], s["svm0"]["subtype"]), ("u-0", "DATA", "default"))
        self.assertEqual(s["svm1"]["subtype"], "dp-destination")
        self.assertEqual(s["Cluster"]["type"], "SYSTEM")                      # the Cluster SVM owns only the cluster LIFs
        self.assertEqual(s["cl1"]["type"], "ADMIN")                           # the admin SVM carries the cluster's own name

    def test_licences_one_row_per_key(self):
        rows = self.i["licenses"]
        self.assertEqual([(r["package"], r["evaluation"]) for r in rows], [("nfs", False), ("snaplock", True)])     # fcp is listed as unlicensed: not a licence
        self.assertEqual(rows[1]["expires"], "2026-12-01T00:00:00Z")

    def test_aggregate_detail_and_node_hardware(self):
        d = self.i["aggregate_detail"]
        self.assertEqual((d["aggregates"], d["fabricpool_known"], d["tiered"]), (2, True, ["a1"]))
        self.assertEqual(d["ratios"], {"a1": 2.5, "a2": 3.5})
        self.assertEqual(self.i["node_hw"]["n1"]["storage_configuration"], "multi_path_ha")
        self.assertEqual((self.i["node_hw"]["n1"]["failed_fans"], self.i["node_hw"]["n1"]["failed_power_supplies"]), (1, 0))

    def test_efficiency_is_read_per_aggregate_and_prefers_the_exact_read(self):
        raw = dict(RAW, aggr_eff=[{"name": "a1", "node": {"name": "n1"}, "space": {"efficiency": {"ratio": 3.1, "logical_used": 3100, "savings": 2100},
                                                                                    "efficiency_without_snapshots": {"ratio": 2.5, "logical_used": 2500},
                                                                                    "block_storage": {"physical_used": 1000, "volume_deduplication_space_saved": 5, "data_compaction_space_saved": 7}}},
                                  {"name": "a2", "node": {"name": "n2"}}])
        rows = inv.inventory(raw, {"name": "cl1"}, [])["efficiency"]
        self.assertEqual(rows, [{"name": "a1", "node": "n1", "ratio": 3.1, "logical_used": 3100, "savings": 2100, "ratio_nosnap": 2.5, "logical_nosnap": 2500,
                                 "physical_used": 1000, "dedup_saved": 5, "compaction_saved": 7}])          # a2 says nothing: no row
        self.assertEqual(inv.inventory(raw, {"name": "cl1"}, [])["aggregate_detail"]["ratios"], {"a1": 2.5})
        old = inv.inventory(RAW, {"name": "cl1"}, [])["efficiency"]                                         # without the exact read, the aggregate read is used
        self.assertEqual([(r["name"], r["ratio_nosnap"]) for r in old], [("a1", 2.5), ("a2", 3.5)])

    def test_aggregates_with_a_volume_that_has_efficiency_off(self):
        vols = [{"name": "v1", "efficiency": {"state": "disabled"}, "aggregates": [{"name": "a1"}]}, {"name": "vol0", "efficiency": {"state": "disabled"}, "aggregates": [{"name": "a2"}]},
                {"name": "MDV_crypt", "efficiency": {"state": "disabled"}, "aggregates": [{"name": "a2"}]}, {"name": "v2", "efficiency": {"state": "enabled"}, "aggregates": [{"name": "a2"}]}]
        self.assertEqual(inv.efficiency_off({"volumes": vols}), ["a1"])                                   # the root and metadata volumes are not data volumes
        self.assertIsNone(inv.efficiency_off({"volumes": [{"name": "v1"}]}))                              # an older release does not say: nothing is claimed
        self.assertIsNone(inv.efficiency_off({}))

    def test_the_drive_inventory_is_one_row_per_model_and_firmware(self):
        rows = inv.drives({"disks": [{"model": "X371", "type": "ssd", "firmware_version": "NA06", "usable_size": 959000000000}, {"model": "X371", "type": "ssd", "firmware_version": "NA06"},
                                     {"model": "X371", "type": "ssd", "firmware_version": "NA05"}, {"model": "Y1", "type": "sas", "firmware_version": "A1", "usable_size": 1200000000000, "rpm": 10000}, {"name": "no model"}]})
        self.assertEqual([(r["model"], r["firmware"], r["count"], r["usable_bytes"], r["rpm"]) for r in rows],
                         [("X371", "NA05", 1, None, None), ("X371", "NA06", 2, 959000000000, None), ("Y1", "A1", 1, 1200000000000, 10000)])

    def test_without_the_object_store_answer_fabricpool_is_not_claimed(self):
        d = inv.inventory({k: v for k, v in RAW.items() if k != "aggr_cloud"}, {"name": "cl1"}, [{"name": "a1"}])["aggregate_detail"]
        self.assertFalse(d["fabricpool_known"])
        self.assertEqual(d["tiered"], [])

    def test_one_odd_answer_never_costs_the_rest(self):
        i = inv.inventory({"ports": 5, "interfaces": [None, {"name": "x"}], "licenses": [{"name": "nfs", "licenses": "bad"}]}, {"name": "c"}, [])
        self.assertIsNone(i["ports"])                                          # a port answer that is not a list loses only the ports
        self.assertEqual([l["name"] for l in i["lifs"]], ["x"])
        self.assertEqual([x["package"] for x in i["licenses"]], ["nfs"])


class CollectorTests(unittest.TestCase):
    def test_a_simulated_cluster_reports_its_inventory(self):
        s = Sim("ontap", seed=3).start()
        try:
            r = do.collect({"host": "127.0.0.1", "port": s.port, "tls": "verify"}, {"username": s.user, "password": s.password}, scheme="http", sleep=lambda x: None)
        finally:
            s.stop()
        self.assertTrue(r["ok"], r["error"])
        i = r["payload"]["inventory"]
        self.assertEqual(len(i["ports"]), 7 * 4)                                # four nodes, seven ports each
        self.assertTrue(any(p["lag_members"] for p in i["ports"]))
        self.assertTrue(any(l["kind"] == "fc" for l in i["lifs"]))
        self.assertTrue(any(l["protocols"] == ["CIFS", "NFS"] for l in i["lifs"]))
        self.assertTrue({x["package"] for x in i["licenses"]} >= {"nfs", "snapmirror"})
        self.assertEqual(set(i["node_hw"]), {n["name"] for n in r["payload"]["nodes"]})
        self.assertIn(i["node_hw"][r["payload"]["nodes"][0]["name"]]["storage_configuration"], {"multi_path_ha", "quad_path_ha", "single_path_ha"})
        self.assertTrue(r["payload"]["nodes"][0]["sp_firmware"])                # the service processor is read too
        self.assertFalse(i["aggregate_detail"]["tiered"])

    def test_a_cluster_that_lacks_the_new_endpoints_still_reports_the_rest(self):
        s = Sim("ontap", seed=3, fail={"missing": ["/api/network/fc/interfaces"], "forbidden": ["/api/cluster/licensing/licenses"]}).start()
        try:
            r = do.collect({"host": "127.0.0.1", "port": s.port, "tls": "verify"}, {"username": s.user, "password": s.password}, scheme="http", sleep=lambda x: None)
        finally:
            s.stop()
        self.assertTrue(r["ok"], r["error"])
        i = r["payload"]["inventory"]
        self.assertFalse(any(l["kind"] == "fc" for l in i["lifs"]))
        self.assertEqual(i["licenses"], [])
        self.assertTrue(i["ports"])


SCRIPT = r"""
global.window = global; global.state = { systems: [], selectedSystem: null, firmwareBaselines: JSON.parse(process.argv[4] || '{}') };
global.enrichSystemTelemetry = s => Object.assign({}, s);
const DD = require(process.argv[1]); window.DirectDocs = DD;
const entries = JSON.parse(process.argv[2]);
window.DirectFleet = { loaded: true, dark: true, forCustomers: () => DD.dedupe(entries) };
require(process.argv[3]);
window.DirectAdapter.merge();
console.log(JSON.stringify(state.systems.map(s => ({ n: s.systemName, st: s.systemType, pt: s.productType, om: s.operatingMode, afo: s.isAllFlashOptimized, sc: s.storageConfiguration, np: s.networkPorts, vs: s.vservers,
  lic: s.licenses, ad: s.aggregateDetail, fp: s.isFabricPool, svf: s.softwareVersionFull, cu: s.clusterCapacityUtilPct, px: s.platformExtras, dr: s.dataReductionRatioSys,
  ln: s.logicalUsedNoSnapsTB, pn: s.physicalUsedNoSnapsTB, ds: s.dedupSavedKiB, cs: s.compactionSavedKiB, ws: s.withSnapshotRatio }))));
"""


def facts(model="AFF-A400", **extra):
    f = {"identity": {"product": "ONTAP", "name": "cl1", "os_version": "NetApp Release 9.15.1P7", "models": [model], "serials": ["S1", "S2"]},
         "nodes": [{"name": "n1", "serial": "S1", "model": model, "version": "9.15.1P7"}, {"name": "n2", "serial": "S2", "model": model, "version": "9.15.1P7"}],
         "capacity": {"used_pct": 40.0, "aggregates": [{"name": "a1", "node": "n1", "size_tb": 10, "used_tb": 4, "efficiency_ratio": 3.0}, {"name": "a2", "node": "n2", "size_tb": 10, "used_tb": 4, "efficiency_ratio": 5.0}]},
         "inventory": inv.inventory(RAW, {"name": "cl1"}, [{"name": "a1"}, {"name": "a2"}])}
    f.update(extra)
    return {"source": {"id": 1, "label": "x", "customer": "Acme", "site": "Hq"}, "collected_at": "2026-10-20T10:00:00Z", "facts": f, "history": []}


class AdapterTests(unittest.TestCase):
    def run_js(self, entries, baselines=None):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, "-e", SCRIPT, os.path.join(ROOT, "direct_docs.js"), json.dumps(entries), os.path.join(ROOT, "direct_adapter.js"), json.dumps(baselines or {})],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_the_system_type_follows_the_product_family_in_the_model_name(self):
        for model, want, flash in (("AFF-A400", "AFF", True), ("AFF-C80", "AFF", True), ("ASA-A90", "ASA", True), ("AFX-1K", "AFX", True), ("FAS8700", "Filer", False), ("CLOUD-VOLUMES-ONTAP", "CloudONTAP", False)):
            n = self.run_js([facts(model)])[0]
            self.assertEqual((n["st"], n["afo"]), (want, flash), model)
            self.assertEqual((n["pt"], n["om"]), ("FILER", "Cluster-Mode"))

    def test_an_all_flash_array_named_by_the_cluster_itself_is_an_asa(self):
        f = facts("A90")
        f["facts"]["identity"]["san_optimized"] = True
        self.assertEqual(self.run_js([f])[0]["st"], "ASA")

    def test_the_storage_path_configuration_uses_the_documented_values(self):
        for raw, want in (("multi_path_ha", "Multi-Path HA"), ("quad_path_ha", "Quad-Path HA"), ("single_path_ha", "Single-Path HA"), ("mixed_path_ha", "Mixed-Path HA"), ("tri_path", "Tri-Path"),
                          ("virtual", "Virtual"), ("unknown", None), ("something_new", None)):
            f = facts()
            f["facts"]["inventory"]["node_hw"] = {"n1": {"storage_configuration": raw}}
            n = self.run_js([f])
            self.assertEqual(n[0].get("sc"), want, raw)
            self.assertIsNone(n[1].get("sc"))                                # n2 reported nothing: nothing is claimed

    def test_network_ports_are_per_node_in_the_shape_active_iq_gives(self):
        n1, n2 = self.run_js([facts()])
        self.assertEqual(n1["np"]["totalCount"], 4)
        by = {p["port"]: p for p in n1["np"]["networkPorts"]}
        self.assertEqual((by["e0M"]["role"], by["e0M"]["link"], by["e0M"]["type"], by["e0M"]["speedOperationalMbps"], by["e0M"]["maxTransmissionUnitBytes"]), ("NODE_MGMT", "UP", "PHYSICAL", "1000", 1500))
        self.assertEqual(by["e3a"]["role"], "CLUSTER")                       # the Cluster IPspace
        self.assertEqual(by["a0a"]["role"], "INTERCLUSTER")                  # an intercluster LIF sits on it
        self.assertEqual(by["a0a"]["type"], "IFGRP")
        self.assertEqual(by["e4a"]["interfaceGroupOwner"], "a0a")            # member of the interface group
        self.assertEqual((by["e4a"]["link"], by["e4a"]["speedOperationalMbps"]), ("DOWN", None))
        self.assertEqual(n2["np"]["totalCount"], 1)
        self.assertEqual(n2["np"]["networkPorts"][0]["role"], "NODE_MGMT")      # e0M is the node management port, whatever else is homed on it

    def test_svms_carry_their_logical_interfaces_on_every_node_of_the_cluster(self):
        n1, n2 = self.run_js([facts()])
        self.assertEqual(n1["vs"], n2["vs"])
        vs = {v["name"]: v for v in n1["vs"]}
        self.assertEqual((vs["svm0"]["type"], vs["svm1"]["subType"], vs["Cluster"]["type"], vs["cl1"]["type"]), ("DATA", "dp-destination", "SYSTEM", "ADMIN"))
        nfs = vs["svm0"]["logicalInterfaces"][0]
        self.assertEqual(nfs["serviceConfiguration"], {"servicePolicy": "default-data-files", "dataProtocols": ["CIFS", "NFS"]})
        self.assertEqual(nfs["failoverConfiguration"]["homeNode"], {"hostName": "n1", "serialNumber": "S1"})
        self.assertEqual(nfs["failoverConfiguration"]["currentNode"], {"hostName": "n2", "serialNumber": "S2"})   # away from home
        self.assertEqual(nfs["status"], {"administrative": "UP", "operation": "UP"})
        names = [l["name"] for l in vs["svm1"]["logicalInterfaces"]]
        self.assertEqual(names, ["blk1", "custom1", "fc1", "fc2"])             # IP and FC interfaces of the SVM
        blk = vs["svm1"]["logicalInterfaces"][0]
        self.assertEqual(blk["status"]["operation"], "DOWN")
        self.assertEqual(vs["svm1"]["logicalInterfaces"][1]["status"]["administrative"], "DOWN")
        self.assertEqual(vs["svm1"]["logicalInterfaces"][2]["worldWidePortName"], "20:00:00:a0:98:00:00:01")

    def test_licences_and_aggregate_detail(self):
        n1, n2 = self.run_js([facts()])
        self.assertEqual([(x["package"], x["type"]) for x in n1["lic"]], [("NFS", "license"), ("SnapLock", "demo")])     # an evaluation key is marked
        self.assertEqual(n1["lic"][0]["description"], "NFS License")
        self.assertEqual(n1["ad"], {"aggregateCount": 1, "aggregatesWithoutFabricPool": 0, "avgEfficiencyRatioWithoutSnapshot": 2.5})     # a1 is on n1 and tiered
        self.assertEqual(n2["ad"], {"aggregateCount": 1, "aggregatesWithoutFabricPool": 1, "avgEfficiencyRatioWithoutSnapshot": 3.5})
        self.assertEqual((n1["fp"], n2["fp"]), (True, False))

    def test_the_efficiency_figures_follow_the_documented_definition_of_the_ratio(self):
        tib = 1024 ** 4
        f = facts()
        f["facts"]["inventory"]["efficiency"] = [{"name": "a1", "node": "n1", "logical_nosnap": 4 * tib, "ratio_nosnap": 2.0, "dedup_saved": 1024 * 100, "compaction_saved": 1024 * 50},
                                                 {"name": "a2", "node": "n2", "logical_nosnap": 6 * tib, "ratio_nosnap": 3.0, "dedup_saved": 1024 * 20},
                                                 {"name": "a3", "node": "n2", "ratio": 9.0}]          # no logical figure: adds nothing to the ratio
        for n in self.run_js([f]):                                                                        # a cluster's figures are repeated on each of its nodes
            self.assertEqual((n["ln"], n["pn"], n["dr"]), (10.0, 4.0, 2.5))                              # 4 / 2 + 6 / 3 = 4 TiB physical for 10 TiB logical
            self.assertEqual((n["ds"], n["cs"]), (120, 50))
            self.assertEqual(n["ws"], 4.0)                                                                # used-weighted ratio with snapshot savings: (3 x 4 + 5 x 4) / 8
        g = facts()
        g["facts"]["inventory"]["efficiency"] = []
        self.assertIsNone(self.run_js([g])[0].get("dr"))                                                 # nothing reported: nothing claimed

    def test_identity_capacity_and_efficiency_off_counts(self):
        f = facts()
        f["facts"]["inventory"]["efficiency_off"] = ["a1"]
        n1, n2 = self.run_js([f])
        self.assertEqual((n1["svf"], n1["cu"]), ("9.15.1P7", 40.0))
        self.assertEqual((n1["ad"]["aggregatesWithSisDisabledVolumes"], n2["ad"]["aggregatesWithSisDisabledVolumes"]), (1, 0))
        self.assertNotIn("aggregatesWithSisDisabledVolumes", self.run_js([facts()])[0]["ad"])           # the cluster did not say

    def test_drives_and_upgrade_history_reach_the_platform_extras(self):
        f = facts(extra={"upgrade_history": [{"from": "NetApp Release 9.13.1P6", "to": "9.15.1P7", "state": "successful", "start": "2026-03-01", "end": "2026-03-02"},
                                             {"from": "9.15.1P7", "to": "9.16.1", "state": "failed", "start": "2026-05-01", "end": "2026-05-01"}]})
        f["facts"]["inventory"]["drives"] = [{"model": "X371", "type": "ssd", "firmware": "NA05", "count": 2, "usable_bytes": 959000000000, "rpm": None},
                                             {"model": "X371", "type": "ssd", "firmware": "NA06", "count": 22, "usable_bytes": 959000000000, "rpm": None},
                                             {"model": "Y1", "type": "sas", "firmware": "A1", "count": 4, "usable_bytes": 1200000000000, "rpm": 10000}]
        px = self.run_js([f], {"diskFirmware": {"byModel": {"X371": "NA06"}}})[0]["px"]
        self.assertEqual(px["upgradeHistory"], [{"from": "9.13.1P6", "to": "9.15.1P7", "date": "2026-03-02"}])     # a failed upgrade is not history
        d = {(x["model"], x["fwCur"]): x for x in px["drives"]}
        self.assertEqual((d[("X371", "NA05")]["fwRec"], d[("X371", "NA05")]["type"], d[("X371", "NA05")]["capGB"], d[("X371", "NA05")]["count"]), ("NA06", "Solid State Drive", 959, 2))
        self.assertNotIn("fwRec", d[("Y1", "A1")])                                                          # no published baseline for the model: never called behind
        self.assertEqual((d[("Y1", "A1")]["type"], d[("Y1", "A1")]["rpm"]), ("Hard Disk Drive", 10000))
        self.assertNotIn("hwLimits", px)                                                                    # the platform maximum is not something the cluster states
        self.assertIsNone(self.run_js([facts()])[0].get("px"))                                              # no drives and no history read: no object

    def test_a_cluster_without_an_inventory_gets_no_invented_values(self):
        f = facts()
        f["facts"].pop("inventory")
        n = self.run_js([f])[0]
        for k in ("np", "vs", "lic", "fp", "sc"):
            self.assertIsNone(n.get(k), k)
        self.assertEqual(n["ad"], {"aggregateCount": 1})                       # the aggregate list gives the count; whether it is tiered, and its ratio, are not claimed
        self.assertEqual(n["st"], "AFF")                                       # the model name alone still says it


RAW_SCRIPT = SCRIPT.replace("console.log(JSON.stringify(state.systems.map(", "console.log(JSON.stringify(state.systems.map(s => s)));\nif (false) console.log(JSON.stringify(state.systems.map(")


def eseries_facts():
    return {"source": {"id": 2, "label": "x", "customer": "Acme", "site": "Hq"}, "collected_at": "2026-10-20T10:00:00Z", "history": [], "facts": {
        "identity": {"product": "E-Series", "name": "arr1", "model": "EF600", "serial": "S9", "os_version": "08.90.00.00", "status": "optimal"},
        "capacity": {"pools": [{"name": "P0", "total_tb": 90.0, "used_tb": 54.0}, {"name": "P1", "total_tb": 90.0, "used_tb": 82.0}], "used_pct": 75.5, "total_tb": 180.0, "used_tb": 136.0},
        "extra": {"controllers": [{"label": "A", "nvsram": "N2824-890834-D01", "status": "optimal"}, {"label": "B", "nvsram": None, "status": "optimal"}],
                  "drive_firmware": [{"count": 18, "firmware": "NA01", "product": "X371"}]}}}


def grid_facts():
    return {"source": {"id": 3, "label": "x", "customer": "Acme", "site": "Hq"}, "collected_at": "2026-10-20T10:00:00Z", "history": [], "facts": {
        "identity": {"product": "StorageGRID", "name": "grid1", "os_version": "11.8.0.1", "nodes": 3, "grid_name": "Grid One"},
        "capacity": {"total_tb": 300.0, "used_tb": 200.0, "used_pct": 66.7},
        "nodes": [{"name": "g-adm", "type": "admin", "state": "connected"}, {"name": "g-s1", "type": "storage", "state": "connected"}, {"name": "g-s2", "type": "storage", "state": "connected"}]}}


class OtherFamilyTests(unittest.TestCase):
    """E-Series and StorageGRID records carry the fields Active IQ's record carries, from what the array or grid itself reports and no more."""

    def records(self, entries):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, "-e", RAW_SCRIPT, os.path.join(ROOT, "direct_docs.js"), json.dumps(entries), os.path.join(ROOT, "direct_adapter.js"), "{}"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[0])

    def test_an_eseries_array_is_filed_as_active_iq_files_it(self):
        s = self.records([eseries_facts()])[0]
        self.assertEqual((s["productType"], s["systemType"], s["systemState"], s["softwareVersionFull"]), ("FILER", "EFILER", "OPTIMAL", "08.90.00.00"))
        self.assertEqual((s["haConfigured"], s["clusterCapacityUtilPct"]), (True, 75.5))
        c = s["eseriesCapacity"]
        self.assertEqual((c["totalTB"], c["allocatedTB"], c["freeTB"], c["usableTB"]), (180.0, 136.0, 44.0, 180.0))
        self.assertIsNone(c["unconfiguredTB"])                                   # drives outside a pool are not read: no figure is given
        self.assertEqual(s["platformExtras"]["nvsram"], {"cur": "N2824-890834-D01"})
        self.assertEqual(s["platformExtras"]["drives"], [{"model": "X371", "count": 18, "fwCur": "NA01"}])
        self.assertNotIn("eseriesHardware", s)                                   # cache size and battery state are not read: nothing is shown as if they were

    def test_a_storagegrid_grid_is_filed_as_active_iq_files_it(self):
        s = self.records([grid_facts()])[0]
        self.assertEqual((s["productType"], s["systemType"], s["softwareVersionFull"]), ("SWApp", "UNKNOWN", "11.8.0.1"))
        g = s["storagegridCapacity"]
        self.assertEqual((g["totalTB"], g["usedDataTB"], g["remainingTB"], g["usedPct"], g["installedNodeCount"]), (300.0, 200.0, 100.0, 66.7, 3))
        self.assertEqual(s["storagegridTopology"], {"gridName": "Grid One", "installedNodeCount": 3, "primaryAdminNodeName": "g-adm"})
        self.assertNotIn("tenants", s["storagegridTopology"])                    # only a count is read, not the tenants: no list is made up

    def test_an_array_without_pools_gets_no_capacity_object(self):
        f = eseries_facts()
        f["facts"]["capacity"] = {}
        s = self.records([f])[0]
        self.assertNotIn("eseriesCapacity", s)

    def test_an_ontap_cluster_carries_the_top_level_data_reduction_ratio(self):
        s = self.records([facts()])[0]
        self.assertEqual(s.get("dataReductionRatio"), s.get("dataReductionRatioSys"))


if __name__ == "__main__":
    unittest.main()
