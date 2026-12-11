"""The enrichment seed of the reference pack keeps the rows it already had when the database has dropped them (a pack never ships less enrichment than the one before)."""
import json, os, sqlite3, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import reference_pack


class EnrichSeedKeepsRows(unittest.TestCase):
    def test_old_rows_stay_and_database_rows_win(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'data'))
            seed = os.path.join(d, 'data', reference_pack.ENRICH_SEED)
            json.dump({'rows': [{'key': 'old', 'json': '{"a":1}', 'fetchedAt': 't0', 'source': 'nvd'},
                                {'key': 'both', 'json': '{"v":"old"}', 'fetchedAt': 't0', 'source': 'nvd'}]}, open(seed, 'w'))
            db = sqlite3.connect(os.path.join(d, 'aiq_cache.db'))
            db.execute('CREATE TABLE enrich_cache (cache_key TEXT, result_json TEXT, fetched_at TEXT, source TEXT)')
            db.execute("INSERT INTO enrich_cache VALUES ('both', '{\"v\":\"new\"}', 't1', 'nvd'), ('fresh', '{}', 't1', 'docs.netapp.com')")
            db.commit(); db.close()
            reference_pack._write_enrich_seed(d)
            rows = {r['key']: r for r in json.load(open(seed))['rows']}
            self.assertEqual(sorted(rows), ['both', 'fresh', 'old'])
            self.assertEqual(rows['both']['json'], '{"v":"new"}')


if __name__ == '__main__':
    unittest.main()
