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

    def test_nothing_to_draw(self):
        self.assertEqual(D.build(None, None), {})
        self.assertEqual(D.build([{"name": "x", "ports": []}], PORTS), {})

    def test_hooked_into_normalise(self):
        ex, _ = X.normalise_ontap({"shelf_ports": SHELVES, "storage_ports": PORTS})
        self.assertIn("n1", ex["cabling"]["byNode"])
        ex, _ = X.normalise_ontap({"shelf_ports": None, "storage_ports": None})
        self.assertNotIn("cabling", ex)


if __name__ == "__main__":
    unittest.main()
