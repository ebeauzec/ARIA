import os, sys, sqlite3, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import state_store as ss


class StateStoreTests(unittest.TestCase):
    def test_kv_roundtrip_and_refusals(self):
        db = sqlite3.connect(':memory:')
        self.assertTrue(ss.kv_set(db, 'aiq_custom_groups', '[{"id":"g1"}]'))
        self.assertEqual(ss.kv_all(db)['aiq_custom_groups'], '[{"id":"g1"}]')
        self.assertFalse(ss.kv_set(db, 'aiq_refresh_token', 'x'))
        self.assertFalse(ss.kv_set(db, 'other_key', 'x'))
        self.assertTrue(ss.kv_set(db, 'aiq_custom_groups', ''))
        self.assertEqual(ss.kv_all(db), {'aiq_custom_groups_previous': '[{"id":"g1"}]'})   # the emptied list is kept as the previous copy

    def test_mirror_save_edit_restore(self):
        db = sqlite3.connect(':memory:')
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'aiq_config.json'
            files = {'aiq_config.json': p}
            p.write_text('{"accounts": [{"label": "a"}], "tamName": "x"}', encoding='utf-8')
            self.assertEqual(ss.mirror_files(db, files)['aiq_config.json'], 'saved')
            self.assertEqual(ss.mirror_files(db, files)['aiq_config.json'], 'same')
            p.write_text('{"accounts": [{"label": "b"}]}', encoding='utf-8')   # a manual edit goes to the database
            self.assertEqual(ss.mirror_files(db, files)['aiq_config.json'], 'saved')
            p.write_text('{"accounts": [], "refreshToken": "", "watchlistId": "", "tamName": "", "tamEmail": ""}', encoding='utf-8')   # fresh install: blank template
            self.assertEqual(ss.mirror_files(db, files)['aiq_config.json'], 'restored')
            self.assertIn('"b"', p.read_text(encoding='utf-8'))
            p.unlink()   # missing file
            self.assertEqual(ss.mirror_files(db, files)['aiq_config.json'], 'restored')


if __name__ == '__main__':
    unittest.main()
