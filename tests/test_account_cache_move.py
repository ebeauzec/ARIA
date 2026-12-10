"""Saving an account again under a new id moves its cached harvest; removing an account parks its cached harvest (kept for good); adding it again brings it back."""
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server as S

SCHEMA = """
CREATE TABLE harvest_cache_accounts (account_id TEXT PRIMARY KEY, account_label TEXT DEFAULT '', result_json TEXT NOT NULL, harvested_at TEXT NOT NULL,
  duration_ms INTEGER DEFAULT 0, system_count INTEGER DEFAULT 0, cluster_count INTEGER DEFAULT 0, risk_count INTEGER DEFAULT 0, case_count INTEGER DEFAULT 0, risk_instance_count INTEGER DEFAULT 0);
CREATE TABLE harvest_cache_meta (account_id TEXT PRIMARY KEY);
CREATE TABLE harvest_warnings (account_id TEXT, message TEXT);
"""


def _db():
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)
    return db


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

    def test_removed_account_is_parked_not_dropped(self):
        db = _db()
        db.execute("INSERT INTO harvest_cache_accounts VALUES ('gone', 'Acme', '{\"a\": 1}', '2026-11-08', 5, 10, 2, 3, 4, 5)")
        db.execute("INSERT INTO harvest_cache_accounts VALUES ('stay', 'Other', '{}', '2026-11-08', 0, 1, 1, 1, 1, 1)")
        db.execute("INSERT INTO harvest_cache_meta VALUES ('gone')")
        db.execute("INSERT INTO harvest_warnings VALUES ('gone', 'w')")
        S._purge_account_cache(db, ["gone"])
        self.assertEqual(db.execute("SELECT account_id FROM harvest_cache_accounts").fetchall(), [("stay",)])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM harvest_warnings").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT account_id, result_json, system_count FROM harvest_cache_parked").fetchall(), [("gone", '{"a": 1}', 10)])

    def test_parked_cache_never_expires(self):
        db = _db()
        db.execute("INSERT INTO harvest_cache_accounts VALUES ('gone', 'Acme', '{}', '2020-01-01', 0, 1, 1, 1, 1, 1)")
        S._purge_account_cache(db, ["gone"])
        db.execute("UPDATE harvest_cache_parked SET parked_at = '2020-01-02'")
        S._purge_account_cache(db, ["other"])   # a later removal must not clear an older parked cache
        self.assertEqual(db.execute("SELECT COUNT(*) FROM harvest_cache_parked").fetchone()[0], 1)

    def test_account_added_again_gets_its_cache_back_by_label(self):
        db = _db()
        db.execute("INSERT INTO harvest_cache_accounts VALUES ('old', 'Acme', '{\"a\": 1}', '2026-11-08', 5, 10, 2, 3, 4, 5)")
        S._purge_account_cache(db, ["old"])
        self.assertEqual(S._restore_parked_cache(db, [{"id": "new", "label": " acme "}]), 1)
        self.assertEqual(db.execute("SELECT account_id, result_json, system_count FROM harvest_cache_accounts").fetchall(), [("new", '{"a": 1}', 10)])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM harvest_cache_parked").fetchone()[0], 0)

    def test_restored_cache_carries_the_new_account_id(self):
        db = _db()
        db.execute("INSERT INTO harvest_cache_accounts VALUES ('old', 'Acme', '{\"accountId\": \"old\", \"systems\": [{\"accountId\": \"old\"}]}', '2026-11-08', 0, 1, 1, 1, 1, 1)")
        S._purge_account_cache(db, ["old"])
        S._restore_parked_cache(db, [{"id": "new", "label": "Acme"}])
        self.assertEqual(db.execute("SELECT result_json FROM harvest_cache_accounts WHERE account_id = 'new'").fetchone()[0],
                         '{"accountId": "new", "systems": [{"accountId": "new"}]}')

    def test_configured_account_without_cache_gets_it_at_load_time(self):
        db = _db()
        db.execute("INSERT INTO harvest_cache_accounts VALUES ('old', 'Acme', '{}', '2026-11-08', 0, 1, 1, 1, 1, 1)")
        S._purge_account_cache(db, ["old"])
        real = S._get_accounts
        S._get_accounts = lambda: [{"id": "new", "label": "Acme", "enabled": True}, {"id": "off", "label": "Acme", "enabled": False}]
        try:
            self.assertEqual(S._restore_parked_for_configured(db), 1)
            self.assertEqual(S._restore_parked_for_configured(db), 0)   # nothing parked any more, nothing to do
        finally:
            S._get_accounts = real
        self.assertEqual([r[0] for r in db.execute("SELECT account_id FROM harvest_cache_accounts")], ["new"])

    def test_unrelated_new_account_gets_nothing(self):
        db = _db()
        db.execute("INSERT INTO harvest_cache_accounts VALUES ('old', 'Acme', '{}', '2026-11-08', 0, 1, 1, 1, 1, 1)")
        S._purge_account_cache(db, ["old"])
        self.assertEqual(S._restore_parked_cache(db, [{"id": "new", "label": "Different"}]), 0)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM harvest_cache_accounts").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
