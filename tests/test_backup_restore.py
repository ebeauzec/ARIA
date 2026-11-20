import json, os, sqlite3, sys, tempfile, unittest, zipfile
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import backup_restore as bk


def _install(root, marker):
    """a fake installation: data root with settings and a database, program folder with a data folder"""
    root = Path(root)
    (root / 'data' / 'dev').mkdir(parents=True)
    (root / 'data' / 'sub').mkdir()
    (root / 'aiq_config.json').write_text(json.dumps({'accounts': [{'label': marker}]}), encoding='utf-8')
    (root / 'aria_users.json').write_text('{"users": []}', encoding='utf-8')
    (root / 'data' / 'kb_reviewed.json').write_text(json.dumps({'m': marker}), encoding='utf-8')
    (root / 'data' / 'sub' / 'x.json').write_text('{}', encoding='utf-8')
    (root / 'data' / 'dev' / 'scratch.json').write_text('{}', encoding='utf-8')     # never backed up
    (root / 'data' / 'run.log').write_text('log', encoding='utf-8')                 # never backed up
    db = sqlite3.connect(str(root / 'aiq_cache.db'))
    db.execute('CREATE TABLE app_kv (key TEXT, value TEXT)')
    db.execute('INSERT INTO app_kv VALUES (?, ?)', ('aiq_custom_groups', marker))
    db.commit(); db.close()
    return root


class BackupRestoreTests(unittest.TestCase):
    def test_round_trip_to_a_new_install(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            old, new = _install(a, 'old'), _install(b, 'fresh')
            res = bk.create(old, old, app_version='5.6.679')
            names = zipfile.ZipFile(res['path']).namelist()
            self.assertIn('db/aiq_cache.db', names)
            self.assertIn('data/sub/x.json', names)
            self.assertFalse([n for n in names if 'scratch' in n or n.endswith('.log')])
            out = bk.apply(res['path'], new, new, app_version='5.6.680')
            self.assertGreaterEqual(out['restored'], 5)
            self.assertEqual(json.loads((new / 'aiq_config.json').read_text())['accounts'][0]['label'], 'old')
            self.assertEqual(json.loads((new / 'data' / 'kb_reviewed.json').read_text())['m'], 'old')
            c = sqlite3.connect(str(new / 'aiq_cache.db'))
            try:
                self.assertEqual(c.execute('SELECT value FROM app_kv').fetchone()[0], 'old')
            finally:
                c.close()
            self.assertTrue(out['safetyBackup'] and Path(out['safetyBackup']).exists())   # what was replaced is kept

    def test_staged_restore_is_applied_at_start(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            old, new = _install(a, 'old'), _install(b, 'fresh')
            res = bk.create(old, old, app_version='5.6.679')
            bk.stage(res['path'] if False else _copy(res['path'], b), new, '5.6.679')
            self.assertEqual(bk.pending(new)['appVersion'], '5.6.679')
            r = bk.apply_pending(new, new, '5.6.679')
            self.assertTrue(r['ok'])
            self.assertIsNone(bk.pending(new))
            self.assertEqual(json.loads((new / 'aiq_config.json').read_text())['accounts'][0]['label'], 'old')

    def test_damaged_unsafe_and_newer_backups_are_refused(self):
        with tempfile.TemporaryDirectory() as a:
            old = _install(a, 'old')
            res = bk.create(old, old, app_version='5.6.700')
            with self.assertRaises(bk.RestoreError):
                bk.verify(res['path'], '5.6.600')              # made by a newer version
            bk.verify(res['path'], '5.6.600', force=True)
            bad = Path(a) / 'bad.zip'
            with zipfile.ZipFile(res['path']) as zin, zipfile.ZipFile(bad, 'w') as zout:
                for n in zin.namelist():
                    data = zin.read(n)
                    zout.writestr(n, b'tampered' if n == 'data/kb_reviewed.json' else data)
            with self.assertRaises(bk.RestoreError):
                bk.verify(bad)                                  # the checksum no longer matches
            evil = Path(a) / 'evil.zip'
            man = {'format': 1, 'app': 'AutoTAM', 'files': {'data/../../evil.txt': {'sha256': 'x', 'size': 1}}}
            with zipfile.ZipFile(evil, 'w') as z:
                z.writestr('manifest.json', json.dumps(man)); z.writestr('data/../../evil.txt', 'x')
            with self.assertRaises(bk.RestoreError):
                bk.verify(evil)                                 # a path outside the installation
            junk = Path(a) / 'junk.zip'; junk.write_bytes(b'not a zip')
            with self.assertRaises(bk.RestoreError):
                bk.verify(junk)


def _copy(src, folder):
    import shutil
    dst = Path(folder) / 'upload.zip'
    shutil.copy(src, dst)
    return dst


if __name__ == '__main__':
    unittest.main()
