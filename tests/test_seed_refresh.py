import io
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import reference_pack as rp


def _pack(base, payload, created):
    data = json.dumps(payload).encode('utf-8')
    man = {'format': rp.FORMAT, 'kind': rp.KIND, 'created': created, 'ariaVersion': 't', 'files': [{'path': 'data/eoa_database.json', 'size': len(data), 'sha256': rp._sha(data)}]}
    os.makedirs(os.path.join(base, 'reference', 'seed'), exist_ok=True)
    with zipfile.ZipFile(os.path.join(base, rp.SEED), 'w') as z:
        z.writestr('manifest.json', json.dumps(man))
        z.writestr('data/eoa_database.json', data)


class SeedRefreshTests(unittest.TestCase):
    def test_older_file_is_replaced_newer_is_kept_and_it_runs_once(self):
        with tempfile.TemporaryDirectory() as base:
            os.makedirs(os.path.join(base, 'data'))
            target = os.path.join(base, 'data', 'eoa_database.json')
            open(target, 'w').write('{"v": "old"}')
            old = time.time() - 86400 * 10
            os.utime(target, (old, old))
            _pack(base, {'v': 'new'}, datetime.now(timezone.utc).isoformat(timespec='seconds'))
            self.assertEqual(rp.seed_refresh(base), (0, 1))
            self.assertEqual(json.load(open(target))['v'], 'new')
            self.assertEqual(rp.seed_refresh(base), (0, 0))
            # a later pack does not overwrite a file this machine wrote after the pack was built
            built = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec='seconds')
            _pack(base, {'v': 'newer-pack'}, built)
            self.assertEqual(rp.seed_refresh(base), (0, 0))
            self.assertEqual(json.load(open(target))['v'], 'new')

    def test_missing_file_is_written(self):
        with tempfile.TemporaryDirectory() as base:
            _pack(base, {'v': 1}, datetime.now(timezone.utc).isoformat(timespec='seconds'))
            self.assertEqual(rp.seed_refresh(base), (1, 0))


if __name__ == '__main__':
    unittest.main()
