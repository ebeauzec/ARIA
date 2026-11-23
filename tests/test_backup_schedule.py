"""Encrypted and scheduled backups (tools/backup_restore.py)."""
import json, os, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
sys.path.insert(0, os.path.dirname(__file__))
import backup_restore as bk
from test_backup_restore import _install


class EncryptedAndScheduled(unittest.TestCase):
    def test_encrypted_round_trip_and_wrong_passphrase(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            old, new = _install(a, 'old'), _install(b, 'fresh')
            r = bk.create(old, old, app_version='5.6.1', passphrase='correct horse')
            self.assertTrue(r['name'].endswith('.zip.enc') and r['encrypted'])
            self.assertTrue(bk.is_encrypted(r['path']))
            raw = Path(r['path']).read_bytes()
            self.assertNotIn(b'manifest.json', raw)
            with self.assertRaises(bk.RestoreError):
                bk.verify(r['path'], passphrase='wrong')
            with self.assertRaises(bk.RestoreError):
                bk.verify(r['path'])
            self.assertGreater(bk.verify(r['path'], passphrase='correct horse')['files'], 3)
            out = bk.apply(r['path'], new, new, app_version='5.6.2', passphrase='correct horse')
            self.assertEqual(json.loads((new / 'aiq_config.json').read_text())['accounts'][0]['label'], 'old')
            self.assertGreater(out['restored'], 3)

    def test_cut_encrypted_file_is_refused(self):
        with tempfile.TemporaryDirectory() as a:
            r = bk.create(_install(a, 'x'), a, passphrase='pw pw pw')
            data = Path(r['path']).read_bytes()
            cut = Path(a) / 'cut.zip.enc'
            cut.write_bytes(data[:len(data) // 2])
            with self.assertRaises(bk.RestoreError):
                bk.verify(str(cut), passphrase='pw pw pw')

    def test_schedule_runs_when_due_and_prunes_only_scheduled(self):
        with tempfile.TemporaryDirectory() as a:
            root = _install(a, 'x')
            bk.schedule_save(root, {'enabled': True, 'everyDays': 1, 'keep': 2})
            manual = bk.create(root, root, label='')['name']
            t = time.time()
            for i in range(4):
                self.assertTrue(bk.run_if_due(root, root, now=t + i * 2 * 86400 + 5, force=False).startswith('made'))
                time.sleep(1.1)   # distinct file names
            self.assertIsNone(bk.run_if_due(root, root, now=t + 6 * 86400 + 6 + 3600))   # made less than a day ago (cfg.last = last now)
            names = [b['name'] for b in bk.list_backups(root)]
            self.assertIn(manual, names)
            self.assertEqual(len([n for n in names if 'scheduled' in n]), 2)

    def test_encrypted_schedule_without_passphrase_is_not_made(self):
        with tempfile.TemporaryDirectory() as a:
            root = _install(a, 'x')
            bk.schedule_save(root, {'enabled': True, 'encrypt': True})
            os.environ.pop(bk.PASSPHRASE_ENV, None)
            self.assertIn('not made', bk.run_if_due(root, root))
            self.assertEqual([b for b in bk.list_backups(root)], [])


if __name__ == '__main__':
    unittest.main()
