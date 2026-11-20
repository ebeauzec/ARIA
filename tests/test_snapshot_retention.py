import os, sys, sqlite3
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import server


def test_old_snapshots_are_never_deleted():
    db = sqlite3.connect(':memory:')
    db.execute("CREATE TABLE system_snapshots (serial_number TEXT, snapshot_date TEXT, customer_name TEXT, system_name TEXT, snapshot_json TEXT, captured_at TEXT, PRIMARY KEY (serial_number, snapshot_date))")
    db.execute("INSERT INTO system_snapshots VALUES ('S1','2020-01-01','C','n','{}','x')")
    server._capture_snapshots(db, {"systems": [{"serialNumber": "S2", "customerName": "C", "systemName": "n"}]})
    assert db.execute("SELECT COUNT(*) FROM system_snapshots WHERE snapshot_date='2020-01-01'").fetchone()[0] == 1
