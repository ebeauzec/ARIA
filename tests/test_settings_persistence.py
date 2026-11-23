"""Owner settings survive a re-installation: the files that hold them are mirrored in the database and restored when missing, and the browser's choices are kept in the database (app_kv)."""
import os, re, sqlite3, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import state_store as ss
import backup_restore as bk

NEEDED = ('aiq_config.json', 'aria_settings.json', 'aria_users.json', 'direct_credentials.json', 'data/backup_schedule.json', "'data/' + n", 'playbooks_local.json', 'retired_systems.json', 'model_lifecycle.json')


class Persistence(unittest.TestCase):
    def test_server_mirrors_every_settings_file(self):
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        body = src[src.index('def _MIRROR_FILES'):src.index('def _load_config')]
        for n in NEEDED:
            self.assertIn(n if n.startswith("'") else "'" + n + "'", body.replace('"', "'"), n)

    def test_backup_schedule_comes_back_from_the_database(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            bk.schedule_save(root, {'enabled': True, 'everyDays': 3, 'keep': 5, 'encrypt': True})
            files = {'data/backup_schedule.json': root / 'data' / 'backup_schedule.json'}
            db = sqlite3.connect(':memory:')
            self.assertEqual(ss.mirror_files(db, files)['data/backup_schedule.json'], 'saved')
            (root / 'data' / 'backup_schedule.json').unlink()   # a new installation: the file is gone
            self.assertEqual(ss.mirror_files(db, files)['data/backup_schedule.json'], 'restored')
            cfg = bk.schedule_load(root)
            self.assertTrue(cfg['enabled'])
            self.assertEqual((cfg['everyDays'], cfg['keep'], cfg['encrypt']), (3, 5, True))

    def test_browser_settings_are_kept_in_the_database(self):
        js = (ROOT / 'app.js').read_text(encoding='utf-8')
        keys = re.search(r"const _KV_KEYS = new Set\(\[(.*?)\]\)", js).group(1)
        for k in ('aiq_api_base_url', 'aiq_sync_interval', 'aiq_watchlist_only', 'aiq_serial_numbers', 'autotam_price_tb_year', 'autotam_clusters_per_month', 'aiq_custom_groups', 'aiq_saved_filters'):
            self.assertIn("'" + k + "'", keys, k)
            self.assertTrue(ss.key_ok(k), k)
        self.assertFalse(ss.key_ok('aiq_refresh_token'))   # tokens are never stored in the key/value table


if __name__ == '__main__':
    unittest.main()
