"""Cabling facts read from the files of an AutoSupport bundle (tools/asup_cabling.py). Fixtures are synthetic: no real names, serials or addresses."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import asup_cabling as C

MAP = b"""
Expanders on channel 0a:
Level    1: WWN 500a0980000000a1, ID  1, Serial Number ' SH0000000001', Product 'DS224IOM12     ', Rev '0310', Slot B
Level  1.1: WWN 5d039ea1000000f1, ID 234, Serial Number '        0000AA01', Product 'Traf DCM        ', Rev '0648', Slot B
Level    2: WWN 500a0980000000a2, ID  0, Serial Number ' SH0000000002', Product 'DS224IOM12     ', Rev '0250', Slot B

Expanders on channel 0b:
Level    1: WWN 500a0980000000b2, ID  0, Serial Number ' SH0000000002', Product 'DS224IOM12     ', Rev '0250', Slot A
Level    2: WWN 500a0980000000b1, ID  1, Serial Number ' SH0000000001', Product 'DS224IOM12     ', Rev '0310', Slot A
"""

ROW = ("<asup:ROW col_time_us='1'><shelf-name>{s}</shelf-name><id>{i}</id><module-id>{m}</module-id><is-internal>{internal}</is-internal>"
       "<is-error>false</is-error><connector-state>{st}</connector-state><cable-vendor>V</cable-vendor><cable-technology>passive-copper</cable-technology>"
       "<cable-length>2m</cable-length><wwn>{w}</wwn><remote-wwn>{r}</remote-wwn><remote-phy>04</remote-phy></asup:ROW>")


def shelfport():
    rows = [
        ROW.format(s="1.0", i=1, m="B", internal="false", st="connected", w="500A0980000000A1", r="500A0980000000A2"),
        ROW.format(s="1.0", i=3, m="B", internal="false", st="disconnected", w="500A0980000000A1", r=""),
        ROW.format(s="1.1", i=1, m="A", internal="false", st="connected", w="500A0980000000B2", r="500A0980000000B1"),
        ROW.format(s="1.1", i=0, m="B", internal="true", st="connected", w="500A0980000000A2", r="500A0980000000A9"),
    ]
    return ("<?xml version='1.0'?><T_X xmlns='urn:x' xmlns:asup='urn:asup'>" + "".join(rows) + "</T_X>").encode()


ADAPTER = b"""
State for adapter channel 0a: UP
   PHY STATE             Count  Count  Count  Prob   Count
     0 12.0 Gb/s         0      2      0      0      1
     1 12.0 Gb/s         0      0      0      0      1

State for adapter channel 0b: DOWN
     4 12.0 Gb/s         5      0      0      0      1
"""

DISC = ("<?xml version='1.0'?><T_D xmlns='urn:d' xmlns:asup='urn:asup'><asup:ROW><node>n1</node><protocol>cdp</protocol><port>e0a</port>"
        "<discovered-device>sw1</discovered-device><interface>Ethernet1/1</interface><device-ip><asup:list><asup:li>192.0.2.1</asup:li></asup:list></device-ip>"
        "<platform>switch</platform><capabilities><asup:list><asup:li>switch</asup:li></asup:list></capabilities></asup:ROW></T_D>").encode()

SHELFTXT = b"Shelf name:    0b.shelf0\nShelf id:      7\nShelf S/N:     SH0000000001\n"


def reader(**files):
    return lambda stem: files.get(stem.replace("-", "_"))


class AsupCabling(unittest.TestCase):
    def test_expander_map_skips_internal_expanders(self):
        ch = C.parse_expander_map(MAP)
        self.assertEqual([c["channel"] for c in ch], ["0a", "0b"])
        self.assertEqual([l["level"] for l in ch[0]["levels"]], [1, 2])
        self.assertEqual(ch[1]["levels"][0]["slot"], "A")

    def test_adapter_state(self):
        a = C.parse_adapter_state(ADAPTER)
        self.assertEqual(a["0a"]["state"], "UP")
        self.assertEqual(a["0a"]["phys"][0]["disparity"], 2)
        self.assertEqual(a["0b"]["phys"][0]["invalid"], 5)

    def test_chains_link_cables_by_wwn(self):
        c = C.parse(reader(sas_expander_map=MAP, storage_shelf_port=shelfport(), sas_adapter_state=ADAPTER, device_discovery=DISC, storage_shelf=SHELFTXT))
        self.assertEqual(c["source"], "asup")
        a, b = c["chains"]
        self.assertEqual((a["channel"], a["state"]), ("0a", "UP"))
        self.assertEqual(a["levels"][0]["shelf"], "1.0")
        self.assertEqual(a["levels"][0]["next"], {"conn": True, "tech": "passive-copper", "len": "2m", "err": False})
        self.assertIsNone(a["levels"][1]["next"])           # last level: nothing behind it
        self.assertEqual(b["levels"][0]["next"]["conn"], True)
        self.assertEqual(b["state"], "DOWN")
        self.assertTrue(all(not p["internal"] for p in c["shelfPorts"]))
        self.assertEqual(c["neighbors"][0]["device"], "sw1")
        self.assertEqual(c["neighbors"][0]["ip"], "192.0.2.1")

    def test_shelf_id_from_text_blocks_when_no_port_file(self):
        c = C.parse(reader(sas_expander_map=MAP, storage_shelf=SHELFTXT))
        self.assertEqual(c["chains"][0]["levels"][0]["shelf"], "7")

    def test_nothing_to_read(self):
        self.assertIsNone(C.parse(reader()))


if __name__ == "__main__":
    unittest.main()
