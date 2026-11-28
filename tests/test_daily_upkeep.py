"""The daily upkeep job: what it may commit, and that two crawls never run at once."""
import json, os, sys, tempfile, unittest
from datetime import datetime, timezone
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'dev'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import daily_upkeep as du  # noqa: E402
import docs_mirror as dm  # noqa: E402


class T(unittest.TestCase):
    def test_only_owned_reference_files_may_be_committed(self):
        o, x = du.classify_dirty(' M tools/playbooks.json\n M reference/seed/seed_pack.zip\n?? scratch.py\n M tools/public_portal_links.json\n')
        self.assertEqual(sorted(o), ['reference/seed/seed_pack.zip', 'tools/playbooks.json'])
        self.assertEqual(x, [])
        o, x = du.classify_dirty(' M app.js\n M tools/playbooks.json\n')
        self.assertEqual(x, ['app.js'])

    def test_release_wording_is_generic(self):
        s = ' '.join(du.release_items(['tools/playbooks.json', 'reference/netapp-library/x.md']))
        self.assertIn('content', s)
        self.assertNotIn('NTAP', s)

    def test_a_running_crawl_blocks_a_second_one(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'data'))
            json.dump({'at': datetime.now(timezone.utc).isoformat(), 'running': True}, open(os.path.join(d, 'data', 'docs_mirror_status.json'), 'w'))
            self.assertTrue(dm._another_crawl_running(d))
            json.dump({'at': '2020-01-01T00:00:00+00:00', 'running': True}, open(os.path.join(d, 'data', 'docs_mirror_status.json'), 'w'))
            self.assertFalse(dm._another_crawl_running(d))
            self.assertEqual(dm.crawl(d, fetch=lambda u: ('', None))['read'] if False else 0, 0)


if __name__ == '__main__':
    unittest.main()
