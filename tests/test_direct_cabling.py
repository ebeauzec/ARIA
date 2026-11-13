"""Shelf cabling read from a cluster's REST API (tools/direct_cabling.py). Fixtures are synthetic: no real names, serials or WWNs."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import direct_cabling as D
import direct_extra as X


def port(i, mod, wwn, remote="", state="connected", internal=False):
    return {"id": i, "module_id": mod, "internal": internal, "state": state, "wwn": wwn, "remote": {"wwn": remote, "phy": 4}, "cable": {"length": "2m", "identifier": "passive-copper"}}


SHELVES = [
    {"name": "1.0", "serial_number": "SH01", "model": "DS224-12", "ports": [
        port(0, "A", "50:0a:09:80:00:00:00:a1", "50:0a:09:80:00:00:00:c1"),      # controller port 0a
        port(1, "A", "50:0a:09:80:00:00:00:a2", "50:0a:09:80:00:00:00:a3"),      # to shelf 1.1 module A
        port(0, "B", "500a0980000000b1", "500a0980000000c2"),                    # controller port 0b
        port(9, "A", "500a0980000000ff", "", internal=True)]},
    {"name": "1.1", "serial_number": "SH02", "model": "DS224-12", "ports": [
        port(0, "A", "500a0980000000a3", "500a0980000000a2"),
        port(1, "A", "500a0980000000a4", "", state="disconnected"),
        port(0, "B", "500a0980000000b3", "")]},
]
PORTS = [{"name": "0a", "node": {"name": "n1"}, "wwn": "500a0980000000c1", "state": "online"},
         {"name": "0b", "node": {"name": "n1"}, "wwn": "500a0980000000c2", "state": "offline"},
         {"name": "e0a", "node": {"name": "n1"}, "wwn": "", "state": "online"}]


class DirectCabling(unittest.TestCase):
    def test_chain_follows_remote_wwn(self):
        c = D.build(SHELVES, PORTS)["n1"]
        self.assertEqual(c["source"], "ontap")
        a, b = c["chains"]
        self.assertEqual((a["channel"], a["state"]), ("0a", "UP"))
        self.assertEqual([l["shelf"] for l in a["levels"]], ["1.0", "1.1"])
        self.assertEqual(a["levels"][0]["next"], {"conn": True, "tech": "passive-copper", "len": "2m", "err": False})
        self.assertIsNone(a["levels"][1]["next"])
        self.assertEqual((b["channel"], b["state"], [l["shelf"] for l in b["levels"]]), ("0b", "OFFLINE", ["1.0"]))
        self.assertTrue(all(not p["internal"] for p in c["shelfPorts"]))
        self.assertEqual(sum(1 for p in c["shelfPorts"] if not p["conn"]), 1)

    def test_metrocluster_links(self):
        links = [{"node": {"name": "n1"}, "adapter": "cxgb3_0", "type": "iwarp_rdma", "partner_type": "dr", "state": "up", "interfaces": [{"address": "192.0.2.5"}], "mirror": {"enabled": True, "state": "enabled"}},
                 {"node": {"name": "n1"}, "adapter": "cxgb3_1", "type": "iwarp_rdma", "partner_type": "ha", "state": "down", "interfaces": []}]
        groups = [{"id": 1, "partner_cluster": {"name": "c2"}, "dr_pairs": [{"node": {"name": "n1"}, "partner": {"name": "n3"}}]}]
        c = D.build(SHELVES, PORTS, links, groups)["n1"]
        self.assertEqual(len(c["chains"]), 2)
        m = c["mcc"]
        self.assertEqual((m["links"][0]["partner"], m["links"][0]["addr"], m["links"][0]["mirror"]), ("dr", ["192.0.2.5"], True))
        self.assertEqual(m["links"][1]["state"], "down")
        self.assertEqual(m["pairs"], [{"partner": "n3", "cluster": "c2", "group": 1}])
        only = D.build(None, None, links, groups)
        self.assertEqual(list(only), ["n1"])

    def test_nothing_to_draw(self):
        self.assertEqual(D.build(None, None), {})
        self.assertEqual(D.build([{"name": "x", "ports": []}], PORTS), {})

    def test_hooked_into_normalise(self):
        ex, _ = X.normalise_ontap({"shelf_ports": SHELVES, "storage_ports": PORTS})
        self.assertIn("n1", ex["cabling"]["byNode"])
        ex, _ = X.normalise_ontap({"shelf_ports": None, "storage_ports": None})
        self.assertNotIn("cabling", ex)


def _node(shelves_mods, state="UP", internal=False, cable_ok=True, mcc=None):
    """one node's cabling: shelves_mods = {shelf: module} reached by its single chain; a second level shelf is cabled to the first"""
    levels = []
    for i, (sh, mod) in enumerate(shelves_mods):
        levels.append({"level": i + 1, "shelf": sh, "serial": "S" + sh, "product": "DS224C", "slot": mod, "wwn": "w" + sh, "next": None})
    for i in range(len(levels) - 1):
        levels[i]["next"] = {"conn": cable_ok, "tech": "", "len": "", "err": False}
    c = {"source": "ontap", "chains": [{"channel": "0a", "state": state, "levels": levels, "phy": []}], "shelfPorts": [], "internalStorage": internal}
    if mcc is not None:
        c["mcc"] = {"links": mcc, "pairs": []}
    return c


PAIR = [{"name": "n1", "partners": ["n2"]}, {"name": "n2", "partners": ["n1"]}]


class DirectFindings(unittest.TestCase):
    """The dark-site counterpart of Active IQ's cabling risks: NetApp's documented SAS cabling rules judged across each HA pair."""

    def ids(self, cab, nodes=PAIR):
        return [f["id"] for f in D.findings(cab, nodes)]

    def test_multipath_ha_is_clean(self):
        both = [("1", "A"), ("1", "B")]
        cab = {"n1": _node([("1", "A")]), "n2": _node([("1", "B")])}
        cab["n1"]["chains"].append({"channel": "0d", "state": "UP", "levels": [{"level": 1, "shelf": "1", "serial": "S1", "product": "", "slot": "B", "wwn": "x", "next": None}], "phy": []})
        cab["n2"]["chains"].append({"channel": "0d", "state": "UP", "levels": [{"level": 1, "shelf": "1", "serial": "S1", "product": "", "slot": "A", "wwn": "y", "next": None}], "phy": []})
        self.assertEqual(self.ids(cab), [])

    def test_pair_reaching_one_module_only_is_a_single_path(self):
        cab = {"n1": _node([("1", "A")]), "n2": _node([("1", "A")])}
        f = D.findings(cab, PAIR)
        self.assertEqual([x["id"] for x in f], ["cab-single-path"])
        self.assertEqual(f[0]["severity"], "high")
        self.assertEqual(f[0]["evidence"]["refs"]["shelves"], ["1"])

    def test_node_on_one_module_partner_on_the_other_is_not_a_single_path(self):
        # the false positive that started this work: per node it looks like one path, across the pair there are two
        cab = {"n1": _node([("1", "A")]), "n2": _node([("1", "B")])}
        f = D.findings(cab, PAIR)
        self.assertEqual([x["id"] for x in f], ["cab-not-multipath-ha"])   # a documented-rule deviation (multipath HA), low, never a single path
        self.assertEqual(f[0]["severity"], "low")

    def test_internal_storage_platform_may_be_single_path_hA(self):
        cab = {"n1": _node([("1", "A")], internal=True), "n2": _node([("1", "B")], internal=True)}
        self.assertEqual(self.ids(cab), [])

    def test_partner_not_read_asserts_nothing(self):
        self.assertEqual(self.ids({"n1": _node([("1", "A")])}), [])

    def test_single_node_cluster_one_module_is_a_single_path(self):
        self.assertEqual(self.ids({"n1": _node([("1", "A")])}, [{"name": "n1", "partners": []}]), ["cab-single-path"])

    def test_disconnected_cable_and_port_state(self):
        cab = {"n1": _node([("1", "A"), ("2", "A")], cable_ok=False, state="DOWN"), "n2": _node([("1", "B"), ("2", "B")])}
        f = {x["id"]: x for x in D.findings(cab, PAIR)}
        self.assertIn("cab-sas-cable", f)
        self.assertEqual(f["cab-sas-cable"]["evidence"]["refs"]["shelves"], ["1", "2"])

    def test_metrocluster_links(self):
        up = {"adapter": "a0", "partner": "dr", "state": "up", "mirror": True}
        down = {"adapter": "a1", "partner": "dr", "state": "down", "mirror": False}
        ids = self.ids({"n1": _node([("1", "A")], mcc=[up, down]), "n2": _node([("1", "B")])}, [{"name": "n1", "partners": []}])
        self.assertIn("cab-mcc-link", ids)
        self.assertIn("cab-mcc-mirror", ids)
        ids = self.ids({"n1": _node([("1", "A")], mcc=[{"adapter": "a0", "partner": "ha", "state": "up", "mirror": True}])}, [{"name": "n1", "partners": []}])
        self.assertNotIn("cab-mcc-single", ids)   # the HA interconnect is inside the pair

    def test_findings_are_wired_into_the_collector_and_adapter(self):
        src = open(os.path.join(ROOT, "tools", "direct_ontap.py"), encoding="utf-8").read()
        self.assertIn("dcab.findings(cab, payload.get(\"nodes\")", src)
        ad = open(os.path.join(ROOT, "direct_adapter.js"), encoding="utf-8").read()
        self.assertIn("refs: (f.evidence && f.evidence.refs)", ad)
        app = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        self.assertIn("refs:           (r.refs && typeof r.refs === 'object') ? r.refs : null", app)   # the risk normaliser keeps them


if __name__ == "__main__":
    unittest.main()
