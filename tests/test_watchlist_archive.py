"""Watchlist register and archive: a retired watchlist and a system Active IQ stops reporting are kept, a returning system leaves the archive, and a partial read
retires and archives nothing. Uses a temporary database only."""
import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import watchlist_archive as wa  # noqa: E402


def sysrec(sn, name="n", cust="Demo Co"):
    return {"serialNumber": sn, "systemName": name + sn, "customerName": cust, "model": "AFF-A400", "osVersion": "9.16.1P4", "risks": [{"severity": "HIGH"}], "cases": []}


def result(systems, wls, retired=()):
    return {"systems": systems, "watchlists": [{"id": i, "name": n, "systemSerials": s} for i, n, s in wls], "retiredSystems": [{"serialNumber": r} for r in retired]}


class WatchlistArchiveTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.old = result([sysrec(str(i)) for i in range(10)], [("a", "Alpha", [str(i) for i in range(5)]), ("b", "Beta", [str(i) for i in range(5, 10)])])

    def test_a_retired_watchlist_and_its_dropped_systems_are_kept(self):
        new = result([sysrec(str(i)) for i in range(5)], [("a", "Alpha", [str(i) for i in range(5)]), ("c", "Gamma", ["0"])])
        r = wa.update(self.db, "acc", self.old, new, when="2026-12-04", old_when="2026-12-03")
        self.assertEqual((r["retiredWatchlists"], r["archived"], r["error"]), (1, 5, ""))
        s = wa.summary(self.db)
        beta = [w for w in s["watchlists"] if w["name"] == "Beta"][0]
        self.assertEqual((beta["status"], beta["retiredAt"], beta["systems"]), ("retired", "2026-12-04", 5))
        self.assertEqual(len(s["systems"]), 5)
        one = [x for x in s["systems"] if x["serial"] == "7"][0]
        self.assertEqual((one["watchlists"], one["lastSeen"], one["customer"]), (["Beta"], "2026-12-03", "Demo Co"))
        rec = wa.record(self.db, "7")
        self.assertTrue(rec["archived"] and rec["archivedAsOf"] == "2026-12-03" and rec["risks"])

    def test_a_system_that_returns_leaves_the_archive_and_a_stored_record_is_not_overwritten(self):
        new = result([sysrec(str(i)) for i in range(5)], [("a", "Alpha", [str(i) for i in range(5)])])
        wa.update(self.db, "acc", self.old, new, when="2026-12-04")
        later = result([sysrec(str(i)) for i in range(5)], [("a", "Alpha", [str(i) for i in range(5)])])
        again = wa.update(self.db, "acc", new, later, when="2026-12-05")
        self.assertEqual(again["archived"], 0)
        back = result([sysrec(str(i)) for i in range(7)], [("a", "Alpha", [str(i) for i in range(7)])])
        r = wa.update(self.db, "acc", later, back, when="2026-12-06")
        self.assertEqual(r["restored"], 2)
        self.assertEqual(sorted(x["serial"] for x in wa.summary(self.db)["systems"]), ["7", "8", "9"])

    def test_a_partial_read_retires_and_archives_nothing(self):
        thin = result([sysrec("0")], [("a", "Alpha", ["0"])])
        r = wa.update(self.db, "acc", self.old, thin, when="2026-12-04")
        self.assertEqual((r["retiredWatchlists"], r["archived"]), (0, 0))
        self.assertTrue(r["skipped"])
        self.assertFalse(wa.summary(self.db)["systems"])

    def test_no_watchlists_returned_retires_nothing(self):
        r = wa.update(self.db, "acc", self.old, result([sysrec(str(i)) for i in range(10)], []), when="2026-12-04")
        self.assertEqual(r["retiredWatchlists"], 0)
        self.assertIn("no watchlists", r["skipped"])

    def test_a_decommissioned_system_is_labelled(self):
        new = result([sysrec(str(i)) for i in range(9)], [("a", "Alpha", [str(i) for i in range(5)]), ("b", "Beta", ["5", "6", "7", "8"])], retired=["9"])
        wa.update(self.db, "acc", self.old, new, when="2026-12-04")
        self.assertIn("decommissioned", wa.summary(self.db)["systems"][0]["reason"])

    def test_a_system_another_account_still_reports_is_not_archived(self):
        self.db.execute("CREATE TABLE reporting_systems (serial_number TEXT, account_id TEXT)")
        self.db.execute("INSERT INTO reporting_systems VALUES ('7', 'other'), ('8', 'other')")
        new = result([sysrec(str(i)) for i in range(5)], [("a", "Alpha", [str(i) for i in range(5)])])
        r = wa.update(self.db, "acc", self.old, new, when="2026-12-04")
        self.assertEqual(r["archived"], 3)
        self.assertEqual(sorted(x["serial"] for x in wa.summary(self.db)["systems"]), ["5", "6", "9"])

    def test_a_system_reported_by_another_account_later_leaves_the_list(self):
        new = result([sysrec(str(i)) for i in range(5)], [("a", "Alpha", [str(i) for i in range(5)])])
        wa.update(self.db, "acc", self.old, new, when="2026-12-04")
        self.assertEqual(len(wa.summary(self.db)["systems"]), 5)
        self.db.execute("CREATE TABLE reporting_systems (serial_number TEXT, account_id TEXT)")
        self.db.execute("INSERT INTO reporting_systems VALUES ('6', 'other')")
        self.assertEqual(sorted(x["serial"] for x in wa.summary(self.db)["systems"]), ["5", "7", "8", "9"])
        self.assertEqual(len(wa.all_records(self.db)), 4)

    def test_records_can_be_limited_to_named_customers(self):
        new = result([sysrec(str(i)) for i in range(5)], [("a", "Alpha", [str(i) for i in range(5)])])
        wa.update(self.db, "acc", self.old, new, when="2026-12-04")
        self.db.execute("UPDATE wl_archive_systems SET customer = 'Other Co' WHERE serial IN ('5', '6')"); self.db.commit()
        self.assertEqual(len(wa.all_records(self.db)), 5)
        self.assertEqual(sorted(r["serialNumber"] for r in wa.all_records(self.db, ["Other Co"])), ["5", "6"])
        self.assertEqual(wa.all_records(self.db, []), [])
        self.assertEqual(wa.all_records(self.db, ["Nobody"]), [])

    def test_a_system_that_returns_keeps_its_earlier_record_and_history(self):
        self.db.execute("CREATE TABLE reporting_systems (serial_number TEXT, account_id TEXT)")
        self.db.execute("CREATE TABLE system_snapshots (serial_number TEXT, snapshot_date TEXT, customer_name TEXT, system_name TEXT, snapshot_json TEXT, captured_at TEXT)")
        for d in ("2026-06-01", "2026-06-02", "2026-12-06"):
            self.db.execute("INSERT INTO system_snapshots VALUES ('7', ?, 'Demo Co', 'n7', '{}', ?)", (d, d))
        new = result([sysrec(str(i)) for i in range(5)], [("a", "Alpha", [str(i) for i in range(5)])])
        wa.update(self.db, "acc", self.old, new, when="2026-12-04", old_when="2026-06-02")
        back = result([sysrec(str(i)) for i in range(8)], [("a", "Alpha", [str(i) for i in range(8)])])
        self.db.execute("INSERT INTO reporting_systems VALUES ('7', 'acc')")
        wa.update(self.db, "acc", new, back, when="2026-12-06")
        s = wa.summary(self.db)
        r = [x for x in s["returned"] if x["serial"] == "7"][0]
        self.assertEqual((r["returnedOn"], r["lastSeenBefore"], r["firstMonitored"], r["snapshots"]), ("2026-12-06", "2026-06-02", "2026-06-01", 3))
        self.assertTrue(wa.record(self.db, "7")["risks"])   # the record it had before the gap is still there
        self.assertNotIn("7", [x["serial"] for x in s["systems"]])

    def test_every_system_with_daily_history_is_kept_and_a_full_record_replaces_a_slim_one(self):
        self.db.execute("CREATE TABLE reporting_systems (serial_number TEXT, account_id TEXT)")
        self.db.execute("CREATE TABLE system_snapshots (serial_number TEXT, snapshot_date TEXT, customer_name TEXT, system_name TEXT, snapshot_json TEXT, captured_at TEXT)")
        snap = lambda sn, d, name: (sn, d, "Old Co", name, json.dumps({"systemName": name, "customerName": "Old Co", "osVersion": "9.10.1P2", "platform": "FAS", "riskCounts": {"high": 2}, "watchlists": ["Gone WL"], "cfg": {"model": "FAS8300"}}), d)
        self.db.executemany("INSERT INTO system_snapshots VALUES (?,?,?,?,?,?)", [snap("H1", "2026-11-12", "h1"), snap("H1", "2026-11-20", "h1"), snap("L1", "2026-11-20", "live1")])
        self.db.execute("INSERT INTO reporting_systems VALUES ('L1', 'a')")
        self.assertEqual(wa.backfill_from_snapshots(self.db), 1)
        self.assertEqual(wa.backfill_from_snapshots(self.db), 0)
        s = wa.summary(self.db)
        self.assertEqual([(x["serial"], x["lastSeen"], x["model"], x["watchlists"]) for x in s["systems"]], [("H1", "2026-11-20", "FAS8300", ["Gone WL"])])
        self.assertEqual(s["slim"], 1)
        # a full record found later replaces the slim one
        old = result([sysrec("H1")], [("a", "Alpha", ["H1"])]); new = result([sysrec("L1")], [("a", "Alpha", ["L1"])])
        wa.update(self.db, "acc", old, new, when="2026-12-04", others=set())
        full = wa.record(self.db, "H1")
        self.assertTrue(full["risks"] and not full.get("slim"))
        self.assertEqual(wa.summary(self.db)["slim"], 0)

    def test_full_records_are_taken_from_the_backups_for_slim_ones(self):
        import os, tempfile, zipfile
        self.db.execute("CREATE TABLE reporting_systems (serial_number TEXT, account_id TEXT)")
        self.db.execute("CREATE TABLE system_snapshots (serial_number TEXT, snapshot_date TEXT, customer_name TEXT, system_name TEXT, snapshot_json TEXT, captured_at TEXT)")
        self.db.execute("INSERT INTO system_snapshots VALUES ('H1','2026-11-20','Old Co','h1',?, '2026-11-20')", (json.dumps({"systemName": "h1", "customerName": "Old Co", "osVersion": "9.10.1"}),))
        self.assertEqual(wa.backfill_from_snapshots(self.db), 1)
        with tempfile.TemporaryDirectory() as td:
            bdb = os.path.join(td, "aiq_cache.db")
            c = sqlite3.connect(bdb); c.execute("CREATE TABLE harvest_cache_accounts (account_id TEXT, result_json TEXT)")
            c.execute("INSERT INTO harvest_cache_accounts VALUES ('acc', ?)", (json.dumps(result([sysrec("H1"), sysrec("Z9")], [("a", "Alpha", ["H1"])])),)); c.commit(); c.close()
            with zipfile.ZipFile(os.path.join(td, "autotam-backup-20261203-114206-scheduled.zip"), "w") as z:
                z.write(bdb, "data/aiq_cache.db")
            n = wa.backfill_from_backups(self.db, td, log=lambda *a: None)
        self.assertEqual(n, 1)
        rec = wa.record(self.db, "H1")
        self.assertTrue(rec["risks"] and not rec.get("slim"))
        self.assertEqual(wa.summary(self.db)["systems"][0]["lastSeen"], "2026-12-03")
        self.assertEqual(wa.summary(self.db)["slim"], 0)


if __name__ == "__main__":
    unittest.main()
