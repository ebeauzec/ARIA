"""A personal access token ("pat:<token>" in the refresh-token field) needs no REST token exchange and is sent without "Bearer"."""
import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402

PAT = "pat:" + "x" * 40


class PatTokenTests(unittest.TestCase):
    def test_exchange_is_answered_locally(self):
        with mock.patch.object(S, "_http", side_effect=AssertionError("no REST call expected")):
            st, raw = S._rest("access_token", refresh_token=PAT)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["access_token"], PAT)

    def test_refresh_token_still_goes_to_rest(self):
        with mock.patch.object(S, "_http", return_value=(200, b'{"access_token":"a"}')) as h:
            S._rest("access_token", refresh_token="r" * 40)
        self.assertEqual(h.call_args[0][0], "POST")
        self.assertIn("/tokens/accessToken", h.call_args[0][1])

    def test_graphql_header(self):
        with mock.patch.object(S, "_http", return_value=(200, b'{"data":{}}')) as h:
            S._gql(PAT, "{ summary { system } }")
            self.assertEqual(h.call_args[0][2]["Authorization"], "x" * 40)
            S._gql("accesstoken", "{ summary { system } }")
            self.assertEqual(h.call_args[0][2]["Authorization"], "Bearer accesstoken")

    def test_clean_token_keeps_the_prefix(self):
        self.assertEqual(S._clean_token(" " + PAT + "\n"), PAT)
        self.assertTrue(S._is_pat(S._clean_token('"' + PAT + '"')))
        self.assertFalse(S._is_pat("pat:short"))

    def test_expiry_query_exists(self):
        self.assertIn("myPatTokens", S._Q("pat_tokens"))

    def test_expiry_date_is_cleaned_and_counted(self):
        from datetime import datetime, timezone
        self.assertEqual(S._clean_expiry(" 2026-12-31 "), "2026-12-31")
        self.assertEqual(S._clean_expiry("31/12/2026"), "")
        self.assertEqual(S._clean_expiry(None), "")
        now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(S._pat_days_left("2026-12-31", now), 30)
        self.assertLess(S._pat_days_left("2026-11-01", now), 0)
        self.assertIsNone(S._pat_days_left("", now))

    def test_removed_account_cache_is_dropped(self):
        import sqlite3
        db = sqlite3.connect(":memory:")
        tables = ("harvest_cache_accounts", "harvest_cache_meta", "harvest_warnings")
        for t in tables:
            db.execute(f"CREATE TABLE {t} (account_id TEXT, x TEXT)")
            db.execute(f"INSERT INTO {t} VALUES ('gone','1'), ('kept','1')")
        self.assertEqual(S._purge_account_cache(db, ["gone"]), 3)
        for t in tables:
            self.assertEqual(db.execute(f"SELECT account_id FROM {t}").fetchall(), [("kept",)])

    def test_refresh_during_a_harvest_is_queued(self):
        import sqlite3
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE harvest_cache (id INTEGER PRIMARY KEY, harvested_at TEXT, duration_ms INT, system_count INT, cluster_count INT, risk_count INT, case_count INT)")
        try:
            S._resync_pending = False
            self.assertFalse(S._get_sync_meta(db)["isSyncing"])
            S._request_resync()
            self.assertTrue(S._get_sync_meta(db)["isSyncing"])
        finally:
            S._resync_pending = False


if __name__ == "__main__":
    unittest.main()
