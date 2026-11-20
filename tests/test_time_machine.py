import os, sys, sqlite3, json, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import server
from datetime import date, timedelta


class TimeMachineTests(unittest.TestCase):
    def _db(self):
        db = sqlite3.connect(':memory:')
        db.execute("CREATE TABLE system_snapshots (serial_number TEXT, snapshot_date TEXT, customer_name TEXT, system_name TEXT, snapshot_json TEXT, captured_at TEXT, PRIMARY KEY (serial_number, snapshot_date))")
        db.execute("CREATE TABLE reporting_systems (serial_number TEXT, cluster_name TEXT)")
        server._trend_cache.update({"db": None, "days": {}, "stamp": {}})
        return db

    def test_state_snapshot_keeps_only_reported_fields(self):
        cfg = server._snapshot_cfg({"model": "AFF A400", "clusterUsableCapacityTB": 100.5, "aiqHealthScore": 80, "licenses": [{"name": "SnapMirror"}, {"name": "FlexClone"}], "systemFirmware": [{"currentVersion": "1", "recommendedVersion": "2"}]})
        self.assertEqual(cfg["usableTB"], 100.5)
        self.assertEqual(cfg["licenses"], ["FlexClone", "SnapMirror"])
        self.assertEqual(cfg["spRec"], "2")
        self.assertNotIn("usedTB", cfg)

    def test_compare_a_past_day_with_today(self):
        db = self._db()
        today, then = date.today(), date.today() - timedelta(days=60)
        def put(sn, d, os_, used, health):
            snap = {"systemName": sn, "customerName": "C", "osVersion": os_, "riskCounts": {"critical": 0, "high": 2, "medium": 0, "low": 0},
                    "cfg": {"cluster": "cl" + sn[-1], "usableTB": 100.0, "usedTB": used, "health": health, "swEofs": "2099-01-01"}}
            db.execute("INSERT INTO system_snapshots VALUES (?,?,?,?,?,?)", (sn, d.isoformat(), 'C', sn, json.dumps(snap), 'x'))
        for k in range(6):
            put(f'S{k}', then, '9.12.1', 50.0, 70)
            put(f'S{k}', today, '9.14.1' if k < 3 else '9.12.1', 60.0, 80)
        db.commit()
        r = server._time_machine(db, then.isoformat(), None, serials=[f'S{k}' for k in range(6)])
        self.assertTrue(r["available"])
        self.assertEqual(r["fromDate"], then.isoformat())
        m = {x["key"]: x for x in r["measures"]}
        self.assertEqual((m["usedTB"]["then"], m["usedTB"]["now"]), (300.0, 360.0))
        self.assertEqual((m["health"]["then"], m["health"]["now"]), (70.0, 80.0))
        self.assertEqual(r["versionSpread"]["now"], {"9.14.1": 3, "9.12.1": 3})
        self.assertTrue(any("cfg" in c and "usedTB" in c["cfg"] for c in r["changed"]))


if __name__ == '__main__':
    unittest.main()
