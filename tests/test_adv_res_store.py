"""
test_adv_res_store.py - the advisory resolution store survives a failed read of its file.
==========================================================================================
The data folder can sit on a synchronised drive whose client holds a file for a moment right after it was rewritten. A read that failed then was cached as an EMPTY store:
every resolution was hidden from the page (findings and procedures disagreed with the decision records), and the next save wrote the empty store over the real file.
  * a read that fails is retried and, if it keeps failing, is not cached; nothing is saved over the file
  * a file that reads but is not valid JSON is kept as a .bad copy and replaced by an empty store
  * an index file whose first read fails is read again

Run via: python tests/run_tests.py  (or directly: python tests/test_adv_res_store.py)
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import server  # noqa: E402


class AdvResStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='advres_'))
        self.path = self.tmp / 'advisory_resolutions.json'
        self.path.write_text(json.dumps({'ntap-20200101-0001': {'severity': 'high'}}), encoding='utf-8')
        self.p1 = mock.patch.object(server, 'ADV_RES_PATH', self.path)
        self.p2 = mock.patch.object(server, '_ADV_RES', None)
        self.p3 = mock.patch.object(server.time, 'sleep', lambda s: None)
        for p in (self.p1, self.p2, self.p3):
            p.start()

    def tearDown(self):
        for p in (self.p3, self.p2, self.p1):
            p.stop()

    def test_a_failed_read_is_retried(self):
        real = Path.read_text
        calls = {'n': 0}

        def flaky(self_, *a, **k):
            if self_ == self.path and calls['n'] < 2:
                calls['n'] += 1
                raise PermissionError('held by the sync client')
            return real(self_, *a, **k)
        with mock.patch.object(Path, 'read_text', flaky):
            store = server._adv_res_load()
        self.assertIn('ntap-20200101-0001', store)

    def test_a_read_that_keeps_failing_is_not_cached_and_nothing_is_saved_over_the_file(self):
        before = self.path.read_bytes()
        real = Path.read_text

        def always(self_, *a, **k):
            if self_ == self.path:
                raise PermissionError('held by the sync client')
            return real(self_, *a, **k)
        with mock.patch.object(Path, 'read_text', always):
            self.assertEqual(server._adv_res_load(), {})
            self.assertIsNone(server._ADV_RES)        # not cached as an empty store
            server._adv_res_save()                    # must not write an empty store over the real file
        self.assertEqual(self.path.read_bytes(), before)
        self.assertIn('ntap-20200101-0001', server._adv_res_load())   # the next call, once the file can be read, has the data

    def test_a_file_that_is_not_json_is_kept_and_replaced_by_an_empty_store(self):
        self.path.write_text('{"truncated": ', encoding='utf-8')
        self.assertEqual(server._adv_res_load(), {})
        self.assertTrue(self.path.with_suffix('.bad').exists())


if __name__ == '__main__':
    unittest.main()
