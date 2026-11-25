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
        self.assertEqual(r["versionSpread"]["now"], {"ONTAP|9.14.1": 3, "ONTAP|9.12.1": 3})
        self.assertTrue(any("cfg" in c and "usedTB" in c["cfg"] for c in r["changed"]))

    def test_clusters_are_counted_alike_when_the_old_day_has_no_cluster_name(self):
        db = self._db()
        today, then = date.today(), date.today() - timedelta(days=60)
        for k in range(6):   # six nodes of two clusters; the old day recorded no configuration block
            old = {"systemName": f"n{k}", "customerName": "C", "osVersion": "9.12.1", "platform": "ONTAP", "riskCounts": {"critical": 0, "high": 0, "medium": 0, "low": 0}}
            new = {**old, "osVersion": "9.14.1", "cfg": {"cluster": "cl" + str(k % 2)}}
            db.execute("INSERT INTO system_snapshots VALUES (?,?,?,?,?,?)", (f"S{k}", then.isoformat(), 'C', f"n{k}", json.dumps(old), 'x'))
            db.execute("INSERT INTO system_snapshots VALUES (?,?,?,?,?,?)", (f"S{k}", today.isoformat(), 'C', f"n{k}", json.dumps(new), 'x'))
        db.commit()
        r = server._time_machine(db, then.isoformat(), None, serials=[f"S{k}" for k in range(6)])
        self.assertEqual(sum(r["versionSpread"]["then"].values()), 2)
        self.assertEqual(sum(r["versionSpread"]["now"].values()), 2)

    def test_a_sanTricity_controller_filed_under_storagegrid_is_not_counted_as_a_storagegrid_release(self):
        db = self._db()
        today, then = date.today(), date.today() - timedelta(days=13)
        rc = {"critical": 0, "high": 0, "medium": 0, "low": 0}
        def put(sn, d, plat, os_, model):
            snap = {"systemName": sn, "customerName": "C", "osVersion": os_, "platform": plat, "riskCounts": rc, "cfg": {"cluster": sn, "model": model}}
            db.execute("INSERT INTO system_snapshots VALUES (?,?,?,?,?,?)", (sn, d.isoformat(), 'C', sn, json.dumps(snap), 'x'))
        put("grid-node", then, "STORAGEGRID", "12.1.0.1", "SG100"); put("grid-node", today, "STORAGEGRID", "12.1.0.1", "SG100")
        for k, v in (("st01", "11.70.2P1"), ("st04", "11.70.4R1P1")):   # the appliance storage controllers: E-SERIES on the old day, STORAGEGRID (model 2806) on the new one
            put(k, then, "E-SERIES", v, "2806"); put(k, today, "STORAGEGRID", v, "2806")
        db.commit()
        r = server._time_machine(db, then.isoformat(), None, serials=["grid-node", "st01", "st04"])
        m = {x["key"]: x for x in r["measures"]}
        self.assertEqual((m["releases:SANtricity OS"]["then"], m["releases:SANtricity OS"]["now"]), (2, 2))   # unchanged: the controllers are SANtricity on both days
        self.assertEqual((m["releases:StorageGRID"]["then"], m["releases:StorageGRID"]["now"]), (1, 1))
        self.assertEqual(r["versionSpread"]["now"], {"StorageGRID|12.1.0.1": 1, "SANtricity OS|11.70.2P1": 1, "SANtricity OS|11.70.4R1P1": 1})

    def test_new_and_gone_systems(self):
        db = self._db()
        today, then = date.today(), date.today() - timedelta(days=60)
        def put(sn, d, cust):
            snap = {"systemName": sn, "customerName": cust, "osVersion": "9.14.1", "riskCounts": {"critical": 1, "high": 2, "medium": 0, "low": 0}, "cfg": {"cluster": "cl-" + sn, "model": "AFF A400"}}
            db.execute("INSERT INTO system_snapshots VALUES (?,?,?,?,?,?)", (sn, d.isoformat(), cust, sn, json.dumps(snap), 'x'))
        for sn in ('A', 'B', 'C', 'D', 'E', 'F'):
            put(sn, then, 'Acme')
        put('X', then, 'Gone Co')                 # a customer that left the data as a whole
        put('N', today - timedelta(days=5), 'Acme')   # first seen 5 days ago
        for sn in ('A', 'B', 'C', 'D', 'E'):      # F is no longer reporting
            put(sn, today, 'Acme')
        put('N', today, 'Acme')
        put('Y', today, 'New Co')                 # a customer that entered the data
        db.commit()
        r = server._time_machine(db, then.isoformat(), None)
        life = r["lifecycle"]
        self.assertEqual([e["serial"] for e in life["added"]], ["N"])
        self.assertEqual(life["added"][0]["firstSeen"], (today - timedelta(days=5)).isoformat())
        self.assertEqual([e["serial"] for e in life["removed"]], ["F"])
        self.assertEqual(life["removed"][0]["lastSeen"], then.isoformat())
        self.assertEqual(life["customersAdded"], ["New Co"])
        self.assertEqual(life["customersRemoved"], ["Gone Co"])


if __name__ == '__main__':
    unittest.main()
