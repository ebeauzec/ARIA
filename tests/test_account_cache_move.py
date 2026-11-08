"""Saving an account again under a new id (a token pasted into a fresh row) moves its cached harvest instead of dropping it."""
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server as S


class AccountCacheMove(unittest.TestCase):
    def test_cache_moves_to_the_new_id(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE harvest_cache_accounts (account_id TEXT, result_json TEXT)")
        db.execute("CREATE TABLE harvest_cache_meta (account_id TEXT PRIMARY KEY)")
        db.execute("CREATE TABLE harvest_warnings (account_id TEXT, message TEXT)")
        db.execute("INSERT INTO harvest_cache_accounts VALUES ('old', '{}')")
        db.execute("INSERT INTO harvest_cache_meta VALUES ('old')")
        db.execute("INSERT INTO harvest_warnings VALUES ('old', 'x')")
        self.assertEqual(S._migrate_account_cache(db, {"old": "new"}), 3)
        self.assertEqual(db.execute("SELECT account_id FROM harvest_cache_accounts").fetchall(), [("new",)])
        S._purge_account_cache(db, ["old"])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM harvest_cache_accounts").fetchone()[0], 1)

    def test_purge_archives_the_cache_first(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE harvest_cache_accounts (account_id TEXT, account_label TEXT, result_json TEXT, harvested_at TEXT)")
        db.execute("INSERT INTO harvest_cache_accounts VALUES ('gone', 'x', '{}', '2026-11-08')")
        S._purge_account_cache(db, ["gone"])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM harvest_cache_accounts").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT account_id FROM harvest_cache_archive").fetchall(), [("gone",)])


if __name__ == "__main__":
    unittest.main()
