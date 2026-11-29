import os
"""
test_multi_account.py - Regression suite for server.py's multi-account
(multi-customer) merge/config logic added this session.
=========================================================================
Stdlib-only. These pin two real bugs found during live manual testing of the
multi-account feature so they can't silently regress:
  1. _MERGE_LIST_FIELDS previously included "riskInstances", which is stored
     as an int count (not a list) -- crashed the merge with a TypeError.
  2. Removing an account from config left its cached data haunting the merged
     view forever (orphaned cache row, no way to refresh or explain it).

Run via: python tests/run_tests.py  (or directly: python tests/test_multi_account.py)
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import server


def _fake_result(account_id, label, n_systems, extra=None):
    """Build a minimal harvest-result dict shaped like _do_full_harvest's
    output, tagged the same way real per-account harvests are tagged."""
    systems = [
        {"serialNumber": f"{account_id}-SN{i}", "systemName": f"sys{i}",
         "accountId": account_id, "accountLabel": label}
        for i in range(n_systems)
    ]
    result = {
        "systems": systems, "clusters": [], "risks": [], "cases": [],
        "tamSites": [], "tamRenewals": [], "acknowledgedRisksNowExploited": [],
        "totalSystems": n_systems, "totalClusters": 0, "totalRisks": 0,
        "totalCases": 0, "totalRiskInstances": n_systems * 2,  # int, not a list -- the real shape
        "riskInstances": n_systems * 2,
        "accountId": account_id, "accountLabel": label,
    }
    if extra:
        result.update(extra)
    return result


class TestMergeAccountResults(unittest.TestCase):
    def test_single_account_passthrough(self):
        r = _fake_result("a", "Account A", 3)
        merged = server._merge_account_results([("a", r, {})])
        self.assertIs(merged, r)  # single-account path returns as-is, no copy

    def test_two_accounts_merge_systems(self):
        ra = _fake_result("a", "Account A", 2)
        rb = _fake_result("b", "Account B", 3)
        merged = server._merge_account_results([("a", ra, {}), ("b", rb, {})])
        self.assertEqual(len(merged["systems"]), 5)
        self.assertEqual(merged["totalSystems"], 5)

    def test_risk_instances_is_summed_not_iterated(self):
        # Regression: riskInstances is an int count in real harvest results,
        # not a list. A prior version of _MERGE_LIST_FIELDS tried to iterate
        # it and crashed with "TypeError: 'int' object is not iterable".
        ra = _fake_result("a", "Account A", 2)  # totalRiskInstances = 4
        rb = _fake_result("b", "Account B", 3)  # totalRiskInstances = 6
        merged = server._merge_account_results([("a", ra, {}), ("b", rb, {})])
        self.assertEqual(merged["totalRiskInstances"], 10)
        self.assertIsInstance(merged["riskInstances"], int)

    def test_accounts_summary_included(self):
        ra = _fake_result("a", "Account A", 2)
        rb = _fake_result("b", "Account B", 3)
        merged = server._merge_account_results([("a", ra, {}), ("b", rb, {})])
        ids = {a["id"]: a["systemCount"] for a in merged["accounts"]}
        self.assertEqual(ids, {"a": 2, "b": 3})

    def test_empty_input_returns_none(self):
        self.assertIsNone(server._merge_account_results([]))

    def test_dedup_by_account_and_serial(self):
        # Same account appearing twice (e.g. a stale duplicate cache read)
        # shouldn't double-count its systems.
        ra = _fake_result("a", "Account A", 2)
        merged = server._merge_account_results([("a", ra, {}), ("a", ra, {})])
        self.assertEqual(len(merged["systems"]), 2)

    def test_a_customer_seen_by_two_accounts_is_not_counted_twice(self):
        # The same systems, cases and risk types come back from two accounts that can both see a customer: one record each, naming the other account.
        ra = _fake_result("a", "Account A", 2, extra={"cases": [{"caseId": "1", "accountId": "a"}], "risks": [{"riskId": "7", "accountId": "a"}]})
        rb = _fake_result("b", "Account B", 3, extra={"cases": [{"caseId": "1", "accountId": "b"}, {"caseId": "2", "accountId": "b"}], "risks": [{"riskId": "7", "accountId": "b"}]})
        shared = ra["systems"][0]["serialNumber"]
        for s in rb["systems"]:
            if s["serialNumber"] != shared:
                continue
        rb["systems"][0]["serialNumber"] = shared
        rb["systems"][0]["accountLabel"] = "Account B"
        ra["systems"][0]["accountLabel"] = "Account A"
        merged = server._merge_account_results([("a", ra, {}), ("b", rb, {})])
        serials = [s["serialNumber"] for s in merged["systems"]]
        self.assertEqual(len(serials), len(set(serials)))
        self.assertEqual(len(merged["systems"]), 4)
        self.assertEqual(sorted(c["caseId"] for c in merged["cases"]), ["1", "2"])
        self.assertEqual(len(merged["risks"]), 1)
        kept = [s for s in merged["systems"] if s["serialNumber"] == shared][0]
        self.assertEqual(kept.get("alsoInAccounts"), ["Account B"] if kept["accountId"] == "a" else ["Account A"])


class TestAccountsWithoutCache(unittest.TestCase):
    def test_an_account_never_harvested_is_named_even_when_the_other_cache_is_fresh(self):
        import sqlite3
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE harvest_cache_meta (account_id TEXT)")
        db.execute("INSERT INTO harvest_cache_meta VALUES ('a')")
        db.commit()
        keep = (server._get_accounts, server._init_db)
        try:
            server._get_accounts = lambda cfg=None: [{"id": "a", "label": "Account A"}, {"id": "b", "label": "Account B"}]
            server._init_db = lambda: sqlite3.connect(path)
            self.assertEqual(server._accounts_without_cache(), ["Account B"])
            db.execute("INSERT INTO harvest_cache_meta VALUES ('b')")
            db.commit()
            self.assertEqual(server._accounts_without_cache(), [])
        finally:
            server._get_accounts, server._init_db = keep


class TestSecondSyncLoop(unittest.TestCase):
    def test_a_second_loop_steps_aside_and_leaves_the_progress_alone(self):
        server._harvest_progress.clear()
        server._harvest_progress.update({"account": "Account A", "accountIndex": 1, "accountTotal": 2})
        self.assertTrue(server._sync_all_guard.acquire(blocking=False))
        try:
            r = server._sync_all_accounts()
        finally:
            server._sync_all_guard.release()
            progress = dict(server._harvest_progress)
            server._harvest_progress.clear()
        self.assertEqual(r, {"succeeded": [], "failed": {}})
        self.assertEqual(progress.get("account"), "Account A")


class TestRawCaptureWaits(unittest.TestCase):
    def test_the_second_account_is_harvested_before_any_raw_capture_starts(self):
        order = []
        keep = (server._get_accounts, server._do_full_harvest, server._deferred_raw_captures)
        try:
            server._get_accounts = lambda cfg=None: [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]

            def fake_harvest(watchlist_ids=None, account=None):
                order.append("harvest " + account["id"])
                if server._raw_defer is not None:      # what _do_full_harvest does at its end
                    server._raw_defer.append((account, []))
                else:
                    order.append("capture " + account["id"])

            server._do_full_harvest = fake_harvest
            server._deferred_raw_captures = lambda items: order.extend("capture " + a["id"] for a, _w in items)
            server._sync_all_accounts_run()
        finally:
            server._get_accounts, server._do_full_harvest, server._deferred_raw_captures = keep
        self.assertEqual(order, ["harvest a", "harvest b", "capture a", "capture b"])
        self.assertIsNone(server._raw_defer)

    def test_a_new_account_alone_is_harvested_when_the_others_are_fresh(self):
        seen = []
        keep = (server._get_accounts, server._do_full_harvest)
        try:
            server._get_accounts = lambda cfg=None: [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]
            server._do_full_harvest = lambda watchlist_ids=None, account=None: seen.append(account["id"])
            server._sync_all_accounts_run(None, ["B"])
        finally:
            server._get_accounts, server._do_full_harvest = keep
        self.assertEqual(seen, ["b"])


class TestGetAccounts(unittest.TestCase):
    def test_legacy_single_token_synthesizes_default_account(self):
        cfg = {"refreshToken": "tok123", "watchlistId": "wl1", "tamName": "Jane TAM"}
        accounts = server._get_accounts(cfg)
        self.assertEqual(len(accounts), 1)
        self.assertEqual(accounts[0]["id"], "default")
        self.assertEqual(accounts[0]["refreshToken"], "tok123")
        self.assertEqual(accounts[0]["watchlistId"], "wl1")

    def test_no_token_no_accounts_returns_empty(self):
        self.assertEqual(server._get_accounts({}), [])

    def test_accounts_array_used_when_present(self):
        cfg = {"accounts": [
            {"id": "cust1", "label": "Customer 1", "refreshToken": "t1", "enabled": True},
            {"id": "cust2", "label": "Customer 2", "refreshToken": "t2", "enabled": False},
        ]}
        accounts = server._get_accounts(cfg)
        # Disabled accounts are excluded
        self.assertEqual(len(accounts), 1)
        self.assertEqual(accounts[0]["id"], "cust1")

    def test_account_without_token_excluded_even_if_enabled(self):
        cfg = {"accounts": [{"id": "cust1", "label": "No Token", "refreshToken": "", "enabled": True}]}
        self.assertEqual(server._get_accounts(cfg), [])

    def test_legacy_fields_ignored_when_accounts_array_present(self):
        # If accounts[] exists, the top-level refreshToken must NOT also be
        # synthesized as an extra "default" account (would double-sync it).
        cfg = {"refreshToken": "legacy-tok", "accounts": [
            {"id": "cust1", "label": "C1", "refreshToken": "t1", "enabled": True}
        ]}
        accounts = server._get_accounts(cfg)
        self.assertEqual(len(accounts), 1)
        self.assertEqual(accounts[0]["id"], "cust1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
