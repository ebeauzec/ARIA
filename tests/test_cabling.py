"""Cabling pass (Action Planner > Cabling): _build_cabling compacts Active IQ's port, shelf module port and drive path data; the query fragment exists."""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S


def _port(i, mod, state, internal=False):
    return {"id": str(i), "moduleId": mod, "isInternal": internal, "location": None,
            "connector": {"type": "MINI_SAS_HD", "state": state}, "cable": {"isConnected": state == "CONNECTED", "technology": "PASSIVE_COPPER", "lengthInMeters": 2}}


ROW = {
    "serialNumber": "X1",
    "portInterface": {"onboardPorts": [{"portAddress": "0a", "slotNumber": "0", "portStatus": "UP", "operationalSpeedGbps": 12, "plugType": "MiniSAS HD", "cableType": "COPPER", "configuredProtocol": "SAS"}],
                      "adapterCards": [{"slotNumber": "3", "adapterName": "X", "ports": [{"portAddress": "3a", "portStatus": "DOWN", "cableType": "OPTICAL", "configuredProtocol": "FIBRE_CHANNEL"}]}]},
    "shelves": [{
        "shelfId": 1, "devicePath": "0a.1", "isInternal": False, "hardwareModel": {"name": "DS224-12"}, "moduleHardwareModel": {"name": "IOM12"},
        "bays": {"totalCount": 24, "emptyCount": 22},
        "ports": {"ports": [_port(0, "A", "CONNECTED"), _port(1, "A", "DISCONNECTED"), _port(4, "B", "DISCONNECTED"), _port(9, "A", "CONNECTED", True)]},
        "drives": {"drives": [
            {"slot": 0, "mode": "DATA", "primaryPath": "0a.01.0", "primaryPort": "A", "secondaryPath": "0d.01.0", "secondaryPort": "B"},
            {"slot": 1, "mode": "BROKEN", "primaryPath": "0a.01.1", "primaryPort": "A", "secondaryPath": None, "secondaryPort": None},
        ]}}],
}


class CablingBuild(unittest.TestCase):
    def test_fragment_is_defined(self):
        f = S._frag("CABLING_FIELDS")
        for k in ("portInterface", "shelves", "primaryPath", "secondaryPort", "connector", "bays"):
            self.assertIn(k, f)

    def test_compaction(self):
        c = S._build_cabling(ROW)
        self.assertEqual([p["n"] for p in c["ports"]], ["0a", "3a"])
        self.assertEqual(c["ports"][1]["st"], "DOWN")
        sh = c["shelves"][0]
        self.assertEqual(sh["id"], "1")
        self.assertEqual(sh["mods"]["A"], {"ext": 2, "conn": 1, "cable": "PASSIVE_COPPER"})   # the internal port is not counted
        self.assertEqual(sh["mods"]["B"]["conn"], 0)
        self.assertEqual((sh["drives"], sh["noSecondary"]), (2, 1))
        self.assertEqual(sh["bad"], [{"slot": 1, "mode": "BROKEN"}])
        self.assertEqual(sh["slots"], [0, 1])
        self.assertEqual(sh["bays"], {"total": 24, "empty": 22})
        self.assertEqual(sorted((p["p"], p["pm"], p["s"], p["sm"], p["n"]) for p in sh["paths"]), [("0a", "A", "", "", 1), ("0a", "A", "0d", "B", 1)])
        json.dumps(c)

    def test_survives_the_client_mapper(self):
        # enrichSystemTelemetry (app.js) rebuilds every record from a fixed list of fields; a field missing there never reaches the page
        app = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        body = app[app.index("function enrichSystemTelemetry(s) {"):]
        body = body[:body.index("\n}\n")]
        self.assertIn("cabling:", body)

    def test_survives_the_server_record_builder(self):
        # the harvest builds each final system record from a fixed list of keys (server.py); a key missing there is dropped from the cache
        src = open(os.path.join(ROOT, "server.py"), encoding="utf-8").read()
        self.assertIn('"cabling": s.get("cabling")', src)

    def test_empty_row(self):
        self.assertIsNone(S._build_cabling({"serialNumber": "X"}))
        self.assertIsNone(S._build_cabling(None))


if __name__ == "__main__":
    unittest.main()
