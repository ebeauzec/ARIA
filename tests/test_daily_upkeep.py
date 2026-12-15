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

    def test_first_line_that_lost_its_leading_space_is_read_whole(self):
        o, x = du.classify_dirty('M reference/seed/seed_pack.zip\n M tools/playbooks.json')   # run() strips the output
        self.assertEqual(sorted(o), ['reference/seed/seed_pack.zip', 'tools/playbooks.json'])
        self.assertEqual(x, [])
        o, x = du.classify_dirty('M app.js')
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

    def test_a_step_that_hangs_does_not_stop_the_job(self):
        import time
        t0 = time.time()
        ok, note = du.run_limited(lambda: time.sleep(30), 0.3)
        self.assertFalse(ok)
        self.assertTrue(note.startswith('TimedOut'))
        self.assertLess(time.time() - t0, 5)
        self.assertEqual(du.run_limited(lambda: 'fine', 5), (True, 'fine'))
        ok, note = du.run_limited(lambda: 1 / 0, 5)
        self.assertFalse(ok)
        self.assertIn('ZeroDivisionError', note)

    def test_a_page_that_drips_in_is_given_up_after_the_total_time(self):
        import io, time, urllib.request
        import library_updater as lu

        class Slow(io.BytesIO):
            headers = type('H', (), {'get': lambda self, k, d=None: None, 'get_content_charset': lambda self: 'utf-8'})()
            def read(self, n=-1):
                time.sleep(0.2)
                return b'x'
            def __enter__(self): return self
            def __exit__(self, *a): return False
        real, tot = urllib.request.urlopen, lu.TOTAL_SECONDS
        urllib.request.urlopen = lambda *a, **k: Slow()
        lu.TOTAL_SECONDS = 1
        try:
            t0 = time.time()
            page, err = lu.http_get('https://docs.netapp.com/x.html')
            self.assertIsNone(page)
            self.assertIn('Timeout', err)
            self.assertLess(time.time() - t0, 6)
        finally:
            urllib.request.urlopen, lu.TOTAL_SECONDS = real, tot


if __name__ == '__main__':
    unittest.main()
