"""Two linked Active IQ accounts (or two harvests of the same account) can disagree about one node's platform.
Real case: a real customer's SG5760 StorageGRID appliance storage controller was
reported as E-Series by one linked account and StorageGRID by the other, flipping almost daily because whichever
harvest wrote last for that day won with no tie-break at all -- which made the live app (merged across accounts
by account size) and the architecture document (the most-recently-written daily snapshot) disagree on whether the
node was an appliance. Owner decision (2026-12-18): StorageGRID wins when the two genuinely disagree. This is
enforced in two places that must agree with each other: server._merge_account_results (the live app's view) and
server._capture_snapshots (what system_snapshots stores, which the architecture document reads back)."""
import json
import os
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import server


class PlatformTiebreakHelperTests(unittest.TestCase):
    def test_storagegrid_wins_over_eseries(self):
        self.assertEqual(server._platform_tiebreak_storagegrid("E-SERIES", "STORAGEGRID"), "STORAGEGRID")
        self.assertEqual(server._platform_tiebreak_storagegrid("STORAGEGRID", "E-SERIES"), "STORAGEGRID")

    def test_agreeing_values_are_not_a_conflict(self):
        self.assertIsNone(server._platform_tiebreak_storagegrid("ONTAP", "ONTAP"))

    def test_a_conflict_with_no_storagegrid_on_either_side_is_left_alone(self):
        self.assertIsNone(server._platform_tiebreak_storagegrid("ONTAP", "E-SERIES"))

    def test_both_sides_storagegrid_flavoured_is_left_alone(self):
        self.assertIsNone(server._platform_tiebreak_storagegrid("STORAGEGRID", "STORAGEGRID appliance"))


class MergeAccountResultsTiebreakTests(unittest.TestCase):
    def _result(self, account_id, label, serial, platform, n_filler=0):
        systems = [{"serialNumber": serial, "systemName": "n1", "platform": platform, "accountId": account_id, "accountLabel": label}]
        systems += [{"serialNumber": f"{account_id}-filler{i}", "systemName": f"f{i}", "platform": "ONTAP", "accountId": account_id, "accountLabel": label} for i in range(n_filler)]
        return {"systems": systems, "clusters": [], "risks": [], "cases": [], "tamSites": [], "tamRenewals": [], "acknowledgedRisksNowExploited": [],
                "totalSystems": len(systems), "totalClusters": 0, "totalRisks": 0, "totalCases": 0, "totalRiskInstances": 0, "riskInstances": 0,
                "accountId": account_id, "accountLabel": label}

    def test_storagegrid_account_wins_even_when_the_other_account_is_larger(self):
        # The larger account (more filler systems, sorted first) reports E-Series; the smaller account reports StorageGRID for the same serial.
        larger_eseries = self._result("big", "Big Account", "SHARED1", "E-SERIES", n_filler=5)
        smaller_storagegrid = self._result("small", "Small Account", "SHARED1", "STORAGEGRID", n_filler=0)
        merged = server._merge_account_results([("big", larger_eseries, {}), ("small", smaller_storagegrid, {})])
        shared = [s for s in merged["systems"] if s["serialNumber"] == "SHARED1"]
        self.assertEqual(len(shared), 1)
        self.assertEqual(shared[0]["platform"], "STORAGEGRID")
        self.assertEqual(shared[0]["accountId"], "small")

    def test_no_storagegrid_involved_keeps_the_existing_largest_account_rule(self):
        larger = self._result("big", "Big Account", "SHARED2", "ONTAP", n_filler=5)
        smaller = self._result("small", "Small Account", "SHARED2", "E-SERIES", n_filler=0)
        merged = server._merge_account_results([("big", larger, {}), ("small", smaller, {})])
        shared = [s for s in merged["systems"] if s["serialNumber"] == "SHARED2"]
        self.assertEqual(len(shared), 1)
        self.assertEqual(shared[0]["platform"], "ONTAP")
        self.assertEqual(shared[0]["accountId"], "big")


class CaptureSnapshotsTiebreakTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("""CREATE TABLE system_snapshots (
            serial_number TEXT, snapshot_date TEXT, customer_name TEXT, system_name TEXT, snapshot_json TEXT, captured_at TEXT,
            PRIMARY KEY (serial_number, snapshot_date))""")   # matches the real schema (server.py): INSERT OR REPLACE needs this to actually replace

    def _result(self, serial, platform, customer="Customer A"):
        return {"systems": [{"serialNumber": serial, "systemName": "n1", "customerName": customer, "platform": platform}]}

    def _today_platform(self, serial):
        row = self.db.execute("SELECT snapshot_json FROM system_snapshots WHERE serial_number = ?", (serial,)).fetchone()
        return json.loads(row[0])["platform"] if row else None

    def test_a_storagegrid_row_already_captured_today_is_not_overwritten_by_a_disagreeing_eseries_account(self):
        server._capture_snapshots(self.db, self._result("SER1", "STORAGEGRID"))
        self.assertEqual(self._today_platform("SER1"), "STORAGEGRID")
        server._capture_snapshots(self.db, self._result("SER1", "E-SERIES"))   # a second, disagreeing account's harvest, same day
        self.assertEqual(self._today_platform("SER1"), "STORAGEGRID")

    def test_an_eseries_row_already_captured_today_is_overwritten_by_a_disagreeing_storagegrid_account(self):
        server._capture_snapshots(self.db, self._result("SER2", "E-SERIES"))
        self.assertEqual(self._today_platform("SER2"), "E-SERIES")
        server._capture_snapshots(self.db, self._result("SER2", "STORAGEGRID"))
        self.assertEqual(self._today_platform("SER2"), "STORAGEGRID")

    def test_two_accounts_agreeing_is_not_treated_as_a_conflict(self):
        server._capture_snapshots(self.db, self._result("SER3", "ONTAP"))
        server._capture_snapshots(self.db, self._result("SER3", "ONTAP"))
        self.assertEqual(self._today_platform("SER3"), "ONTAP")


if __name__ == "__main__":
    unittest.main()
