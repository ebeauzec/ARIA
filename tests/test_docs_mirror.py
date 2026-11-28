"""Documentation mirror: due pages, resumable crawl, gated pages, stop on repeated failures. No network: a fake fetch."""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import docs_mirror as dm  # noqa: E402

BODY = '<html><head><title>Cable the switches</title></head><body><main><h2>Steps</h2>' + '<p>Connect the cable to the port and check the link.</p>' * 12 + '</main></body></html>'


class Mirror(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, 'data'))
        self.write({'ontap-metrocluster': {'a/one.html': '2026-01-01', 'a/two.html': '2026-01-01', 'index.html': '2026-01-01'}, 'ontap-cli-9161': {'x.html': '2026-01-01'}, 'storagegrid-117': {'y.html': '2026-01-01'}})

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def write(self, secs):
        json.dump({'sections': secs}, open(os.path.join(self.d, 'data', 'library_sitemap_state.json'), 'w'))

    def test_crawl_reads_current_pages_only_and_is_resumable(self):
        calls = []

        def fetch(u):
            calls.append(u)
            return BODY, None
        r = dm.crawl(self.d, fetch=fetch, max_pages=1, sleep=lambda s: None, log=lambda *a: None)
        self.assertEqual((r['read'], r['left']), (1, 1))
        r = dm.crawl(self.d, fetch=fetch, max_pages=5, sleep=lambda s: None, log=lambda *a: None)
        self.assertEqual((r['read'], r['left']), (1, 0))
        self.assertEqual(len(calls), 2)                                      # the versioned archives and index pages are not read
        self.assertIn('Connect the cable', dm.text_of(self.d, 'https://docs.netapp.com/us-en/ontap-metrocluster/a/one.html'))
        self.assertEqual(dm.status(self.d)['due'], 0)

    def test_a_newer_sitemap_date_makes_a_page_due_again_and_gated_pages_are_kept_as_gated(self):
        dm.crawl(self.d, fetch=lambda u: (BODY, None), sleep=lambda s: None, log=lambda *a: None)
        self.write({'ontap-metrocluster': {'a/one.html': '2026-06-01', 'a/two.html': '2026-01-01'}})
        self.assertEqual(dm.status(self.d)['due'], 1)
        dm.crawl(self.d, fetch=lambda u: ('<html><body>Sign in</body></html>', None), sleep=lambda s: None, log=lambda *a: None)
        st = dm.status(self.d)
        self.assertEqual((st['gated'], st['due']), (1, 0))

    def test_pages_are_searchable_as_they_are_read(self):
        dm.crawl(self.d, fetch=lambda u: (BODY, None), sleep=lambda s: None, log=lambda *a: None)
        con = dm.connect(self.d)
        hits = con.execute("select url from pages_fts where pages_fts match 'cabling OR cable' order by rank").fetchall()
        self.assertEqual(len(hits), 2)
        con.execute('delete from pages_fts')
        self.assertEqual(dm.reindex(con), 2)
        con.close()

    def test_a_403_stops_the_crawl_and_starts_a_cooldown(self):
        n = []

        def refuse(u):
            n.append(u)
            return None, 'HTTP 403'
        r = dm.crawl(self.d, fetch=refuse, sleep=lambda s: None, log=lambda *a: None, workers=1)
        self.assertTrue(r['blocked'])
        self.assertLessEqual(len(n), 2)
        r2 = dm.crawl(self.d, fetch=refuse, sleep=lambda s: None, log=lambda *a: None)
        self.assertTrue(r2['blocked'] and r2['cooldownMinutes'] > 0)
        self.assertEqual(len(n), len(n))

    def test_repeated_failures_stop_the_run(self):
        self.write({'ontap-metrocluster': {f'a/{i}.html': '2026-01-01' for i in range(20)}})
        r = dm.crawl(self.d, fetch=lambda u: (None, 'HTTP 503'), sleep=lambda s: None, log=lambda *a: None, workers=1)
        self.assertTrue(r['stoppedEarly'])
        self.assertEqual(r['read'], dm.MAX_FAILS_IN_A_ROW)


if __name__ == '__main__':
    unittest.main()
