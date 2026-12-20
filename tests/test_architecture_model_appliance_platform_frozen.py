"""architecture_model.py: a StorageGRID appliance's E-Series storage controller must still be counted as an appliance
controller even when its persisted system_snapshots "platform" string says "StorageGrid" -- that string can be
frozen at "StorageGrid" for the rest of the day by _capture_snapshots's cross-account tie-break (server.py,
_platform_tiebreak_storagegrid), while Active IQ's own platformExtras.parentGrid for the same node (carried in the
harvest cache, read into facts["parent"] by _grid_facts) still names its real grid. The app (app.js's _eseriesRole)
checks parentGrid first, ahead of any platform string, and counts such a node as an appliance controller. Found
live: a real customer's SG5760 appliance controller was undercounted by one appliance in the document (app and
document counts disagreeing by exactly one appliance) because architecture_model.py only evaluated the
facts["parent"] signal inside the "elif pl in E-Series" branch, which a frozen "StorageGRID" platform string never
reaches."""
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
    # the harvest cache (read live by the app, and by _grid_facts for facts["parent"]) still carries a real parentGrid
    result = {"systems": [{"serialNumber": "APPCTL1", "customerName": "Customer A", "platformExtras": {"parentGrid": "GRID-A"}}]}
    db.execute("insert into harvest_cache_accounts values (?,?)", ("ACC1", json.dumps(result)))
    # the snapshot is frozen at "StorageGRID" by the day's tie-break, with no grid topology of its own
    snap = {"platform": "StorageGRID", "cfg": {"platform": "StorageGRID", "model": "SG5760"}}
    db.execute("insert into system_snapshots values (?,?,?,?,?,?)", ("APPCTL1", "2026-12-01", "Customer A", None, json.dumps(snap), "2026-12-01"))
    db.commit()
    db.close()
    return dbp


class ApplianceControllerWithFrozenStorageGridPlatform(unittest.TestCase):
    def test_appliance_controller_is_counted_even_when_platform_string_says_storagegrid(self):
        m = am.build_model(_fixture_db(), ["Customer A"])
        self.assertNotIn("error", m)
        self.assertEqual(m["gridNodes"]["applianceControllers"], 1)
        self.assertEqual(m["clusters"], [])
        self.assertEqual(m["grids"], [])


if __name__ == "__main__":
    unittest.main()
