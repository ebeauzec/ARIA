import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
import advisory_seed as sd  # noqa: E402
import server  # noqa: E402

TEXT = ("Some Vulnerability in NetApp Products\nAdvisory NTAP-20200101-0001\nStatus: Final\nPublished: 2020-01-01; updated 2020-02-02\nCVE: CVE-2020-0001, CVE-2020-0002\n"
        "Severity: CVE-2020-0001 High 7.5, CVE-2020-0002 Medium 5.0\n\nSummary\nText.\n\nImpact\nText.\n\nAffected products\nClustered Data ONTAP\nStorageGRID\n\n"
        "Fixes\nClustered Data ONTAP: 9.1P16, 9.4\nOld Product: no fix planned\n\nWorkarounds\nNone.\n\nProducts not affected\nFoo\nBar\n\nRevision history\n2020-01-01 v1: x")


class T(unittest.TestCase):
    def test_the_record_has_the_shape_of_the_live_one(self):
        r = sd.compact('ntap-20200101-0001', TEXT, {'cve': ['CVE-2020-0001'], 'modified': '2020-02-02', 'published': '2020-01-01'})
        self.assertEqual((r['severity'], r['score']), ('high', 7.5))
        self.assertEqual(r['cve'], ['CVE-2020-0001', 'CVE-2020-0002'])
        fx = {f['product']: f for f in r['fixes']}
        self.assertEqual(fx['Clustered Data ONTAP']['versions'], ['9.1P16', '9.4'])
        self.assertTrue(fx['Old Product']['wontfix'])
        self.assertEqual(r['affected'], ['Clustered Data ONTAP', 'StorageGRID'])
        self.assertEqual(r['unaffected'], ['Foo', 'Bar'])
        self.assertEqual(r['workaround'], 'None.')
        self.assertTrue(r['seed'])

    def test_a_seeded_advisory_is_answered_without_a_fetch_and_a_failed_fetch_keeps_it(self):
        rec = sd.compact('ntap-20200101-0001', TEXT, {'modified': '2020-02-02'})
        # the worker saves the cache to server.ADV_RES_PATH, which is the repository's own data/advisory_resolutions.json: it must never be that file here
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        res_path = Path(tmp.name) / 'advisory_resolutions.json'
        self.assertNotEqual(res_path.resolve(), (ROOT / 'data' / 'advisory_resolutions.json').resolve())
        with mock.patch.object(server, 'ADV_RES_PATH', res_path), mock.patch.object(server, '_ADV_SEED', {'ntap-20200101-0001': rec}), mock.patch.object(server, '_ADV_RES', {}), mock.patch.object(server, '_ADV_INDEX', None):
            self.assertNotEqual(server.ADV_RES_PATH.resolve(), (ROOT / 'data' / 'advisory_resolutions.json').resolve())
            with mock.patch.object(server, '_ADV_RES_POOL') as pool:
                server.adv_res_request(['ntap-20200101-0001'])
                self.assertFalse(pool.submit.called)
            self.assertEqual(server._adv_res_load()['ntap-20200101-0001']['fixes'][0]['product'], 'Clustered Data ONTAP')
            with mock.patch.object(server, 'fetch_netapp_psirt', return_value={'error': 'unreachable'}):
                server._adv_res_worker('ntap-20200101-0001')
            self.assertNotIn('error', server._adv_res_load()['ntap-20200101-0001'])


if __name__ == '__main__':
    unittest.main()
