"""architecture_model.py: a StorageGRID node whose own platform string is not literally "STORAGEGRID" (a services appliance deployed as a
VM can report e.g. "SG vSphere") must still be folded into its grid, not counted as its own standalone cluster -- the grid topology itself
(read independently of that platform string) already names it as a node. Found live: a real customer's StorageGRID admin node, serial
reported with platform "SG vSphere", was shown as an extra ONTAP-like cluster in the document (one more cluster than the app counts)."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import architecture_model as am  # noqa: E402


def _fixture_db():
    d = tempfile.mkdtemp()
    dbp = os.path.join(d, "fixture.db")
    db = sqlite3.connect(dbp)
    db.executescript("""
        CREATE TABLE harvest_cache_meta (account_id TEXT PRIMARY KEY, account_label TEXT, harvested_at TEXT);
        CREATE TABLE harvest_cache_accounts (account_id TEXT PRIMARY KEY, result_json TEXT);
        CREATE TABLE system_snapshots (serial_number TEXT, snapshot_date TEXT, customer_name TEXT, system_name TEXT, snapshot_json TEXT, captured_at TEXT);
        CREATE TABLE aiq_raw (serial_number TEXT, typename TEXT, field TEXT, data_z BLOB, is_latest INTEGER);
        CREATE TABLE lun_latest (serial_number TEXT, lun_uuid TEXT, usable_kib INTEGER, used_kib INTEGER);
    """)
    db.execute("insert into harvest_cache_meta values (?,?,?)", ("ACC1", "", "2026-12-01"))
    result = {"systems": [
        {"serialNumber": "SGADMIN1", "storagegridTopology": {
            "gridName": "GRID1", "gridId": "g1", "primaryAdminNodeName": "admin1", "installedNodeCount": 1,
            "sites": [{"name": "SITE1", "nodes": [{"hostName": "node1", "serialNumber": "SGNODE1", "storageNodeType": "Primary Admin", "applianceModel": "SG1000"}]}]}},
        {"serialNumber": "SGNODE1"},
    ]}
    db.execute("insert into harvest_cache_accounts values (?,?)", ("ACC1", json.dumps(result)))
    snap = {"platform": "SG vSphere", "cfg": {"platform": "SG vSphere", "model": "SG1000"}}
    db.execute("insert into system_snapshots values (?,?,?,?,?,?)", ("SGNODE1", "2026-12-01", "Fictional Customer ONE", "node1", json.dumps(snap), "2026-12-01"))
    db.commit()
    db.close()
    return dbp


class StorageGridNodeWithNonLiteralPlatform(unittest.TestCase):
    def test_a_grid_node_reported_under_a_non_literal_platform_string_is_not_its_own_cluster(self):
        m = am.build_model(_fixture_db(), ["Fictional Customer ONE"])
        self.assertNotIn("error", m)
        self.assertEqual(m["clusters"], [])


if __name__ == "__main__":
    unittest.main()
