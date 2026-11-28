"""Source finder: ranks public documentation pages for a finding title and refuses weak matches."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import source_finder as sf  # noqa: E402


def _base():
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, 'data'))
    secs = {'ontap': {'system-admin/configure-sp-bmc-network-manually-task.html': '2026-01-01', 'tape-backup/mismatch-backup-set-id-reference.html': '2026-01-01',
                      'index.html': '2026-01-01', 'a/other-thing-task.html': '2026-01-01'},
            'storagegrid': {'admin/configure-sp-bmc-network-manually-task.html': '2026-01-01'}}
    with open(os.path.join(d, 'data', 'library_sitemap_state.json'), 'w', encoding='utf-8') as fh:
        json.dump({'sections': secs}, fh)
    return d


class Finder(unittest.TestCase):
    def test_ranks_by_family_and_words(self):
        d = _base()
        try:
            r = sf.Index(d).find('The service processor or BMC network is offline', 'ontap', 3)
            self.assertTrue(r and 'configure-sp-bmc' in r[0]['url'] and '/ontap/' in r[0]['url'])
            self.assertEqual(sf.Index(d).find('zzz unknown words qqq', 'ontap'), [])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_verify_refuses_a_page_about_something_else(self):
        page = lambda t, body: '<html><head><title>%s</title></head><body><main>%s</main></body></html>' % (t, body)
        steps = '<ol><li>Do this first thing now.</li><li>Then the second.</li></ol>' * 3
        ok = sf.verify('Firmware image version mismatch', 'u', lambda u: (page('Resolve a firmware image version mismatch', '<h2>Steps</h2>' + steps), None))
        self.assertTrue(ok['ok'], ok)
        bad = sf.verify('Firmware image version mismatch', 'u', lambda u: (page('Mismatch in backup set ID', '<h2>Steps</h2>' + steps), None))
        self.assertFalse(bad['ok'])
        self.assertFalse(sf.verify('Firmware image version mismatch', 'u', lambda u: (None, 'HTTP 404'))['ok'])


if __name__ == '__main__':
    unittest.main()
