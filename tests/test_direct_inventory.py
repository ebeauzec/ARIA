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
global.window = global; global.state = { systems: [], selectedSystem: null };
global.enrichSystemTelemetry = s => Object.assign({}, s);
const DD = require(process.argv[1]); window.DirectDocs = DD;
const entries = JSON.parse(process.argv[2]);
window.DirectFleet = { loaded: true, dark: true, forCustomers: () => DD.dedupe(entries) };
require(process.argv[3]);
window.DirectAdapter.merge();
console.log(JSON.stringify(state.systems.map(s => ({ n: s.systemName, st: s.systemType, pt: s.productType, om: s.operatingMode, afo: s.isAllFlashOptimized, sc: s.storageConfiguration, np: s.networkPorts, vs: s.vservers,
  lic: s.licenses, ad: s.aggregateDetail, fp: s.isFabricPool }))));
"""


def facts(model="AFF-A400", **extra):
    f = {"identity": {"product": "ONTAP", "name": "cl1", "os_version": "NetApp Release 9.15.1P7", "models": [model], "serials": ["S1", "S2"]},
         "nodes": [{"name": "n1", "serial": "S1", "model": model, "version": "9.15.1P7"}, {"name": "n2", "serial": "S2", "model": model, "version": "9.15.1P7"}],
         "capacity": {"aggregates": [{"name": "a1", "node": "n1", "size_tb": 10, "used_tb": 4}, {"name": "a2", "node": "n2", "size_tb": 10, "used_tb": 4}]},
         "inventory": inv.inventory(RAW, {"name": "cl1"}, [{"name": "a1"}, {"name": "a2"}])}
    f.update(extra)
    return {"source": {"id": 1, "label": "x", "customer": "Acme", "site": "Hq"}, "collected_at": "2026-10-20T10:00:00Z", "facts": f, "history": []}


class AdapterTests(unittest.TestCase):
    def run_js(self, entries):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, "-e", SCRIPT, os.path.join(ROOT, "direct_docs.js"), json.dumps(entries), os.path.join(ROOT, "direct_adapter.js")], capture_output=True, text=True, encoding="utf-8", timeout=60)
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

    def test_a_cluster_without_an_inventory_gets_no_invented_values(self):
        f = facts()
        f["facts"].pop("inventory")
        n = self.run_js([f])[0]
        for k in ("np", "vs", "lic", "fp", "sc"):
            self.assertIsNone(n.get(k), k)
        self.assertEqual(n["ad"], {"aggregateCount": 1})                       # the aggregate list gives the count; whether it is tiered, and its ratio, are not claimed
        self.assertEqual(n["st"], "AFF")                                       # the model name alone still says it


if __name__ == "__main__":
    unittest.main()
