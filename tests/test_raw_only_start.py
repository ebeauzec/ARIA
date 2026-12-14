import os, sys, sqlite3, unittest, tempfile
from unittest import mock
os.environ.setdefault("ARIA_DATA_DIR", tempfile.mkdtemp(prefix="autotam_raw_only_"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import server


class RawOnlyStartTests(unittest.TestCase):
    def _db(self, harvested_at):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE harvest_cache_meta (account_id TEXT PRIMARY KEY, harvested_at TEXT)")
        if harvested_at:
            db.execute("INSERT INTO harvest_cache_meta VALUES ('a1', ?)", (harvested_at,))
        return db

    def _run(self, harvested_at):
        import datetime
        when = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=harvested_at)).isoformat() if harvested_at is not None else None
        db = self._db(when)
        with mock.patch.object(server, "_get_accounts", return_value=[{"id": "a1", "refreshToken": ""}]), mock.patch.object(server, "_init_db", return_value=mock.Mock(wraps=db, close=lambda: None)), \
                mock.patch.object(server, "_dark_on", return_value=False), mock.patch.object(server, "_no_auto_harvest", return_value=False):
            return server._raw_only_sync(4)

    def test_a_fresh_cache_skips_the_harvest(self):
        self.assertTrue(self._run(1))

    def test_an_old_cache_needs_a_full_harvest(self):
        self.assertFalse(self._run(5))

    def test_no_cache_needs_a_full_harvest(self):
        self.assertFalse(self._run(None))


class DevServerStartsNoSchedulersTests(unittest.TestCase):
    """A development server (audit worker, test server: ARIA_NO_AUTO_HARVEST) shares the data folder with the real one. Each one that started the library
    routine and the enrichment scheduler read the NetApp pages again, in parallel, and rewrote the shared reference files while an audit read them."""
    def _condition(self, marker):
        src = open(os.path.join(os.path.dirname(__file__), '..', 'server.py'), encoding='utf-8').read()
        lines = [l for l in src.splitlines() if marker in l and l.lstrip().startswith('if ')]
        self.assertEqual(len(lines), 1, marker)
        return lines[0]

    def test_library_routine_is_not_started_by_a_development_server(self):
        self.assertIn('_no_auto_harvest()', self._condition("_cfg_lu.get('libraryUpdateEnabled'"))

    def test_enrichment_scheduler_is_not_started_by_a_development_server(self):
        self.assertIn('_no_auto_harvest()', self._condition("_cfg.get('enrichEnabled'"))


class PurgeSkipsWhenTheDatabaseIsLockedTests(unittest.TestCase):
    """The harvest database is held for minutes by a running harvest. A server that starts then used to stop on the cache purge (database is locked)."""
    def test_a_locked_database_skips_the_purge_and_does_not_raise(self):
        class Locked:
            def execute(self, *a, **k):
                raise sqlite3.OperationalError("database is locked")
        server._last_enrich_purge_at = 0
        server._maybe_purge_enrich_cache(Locked())
        self.assertEqual(server._last_enrich_purge_at, 0)   # tried again at the next start, not marked as done

    def test_a_free_database_is_purged_and_marked(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE enrich_cache (source TEXT, fetched_at TEXT)")
        db.execute("INSERT INTO enrich_cache VALUES ('nvd', datetime('now', '-3 days'))")
        server._last_enrich_purge_at = 0
        server._maybe_purge_enrich_cache(db)
        self.assertEqual(db.execute("SELECT count(*) FROM enrich_cache").fetchone()[0], 0)
        self.assertGreater(server._last_enrich_purge_at, 0)

if __name__ == "__main__":
    unittest.main()
