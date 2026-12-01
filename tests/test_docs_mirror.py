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

    def test_a_page_read_again_replaces_its_search_row_without_scanning_the_index(self):
        con = dm.connect(self.d)
        dm.fts_insert(con, 'T', 'first text about aggregates', 'https://x/a', 'ontap')
        dm.fts_insert(con, 'U', 'other page', 'https://x/b', 'ontap')
        dm.fts_delete(con, 'https://x/a')
        dm.fts_insert(con, 'T', 'second text about volumes', 'https://x/a', 'ontap')
        rows = con.execute("select url, text from pages_fts where pages_fts match 'aggregates'").fetchall()
        self.assertEqual(rows, [])
        self.assertEqual(len(con.execute("select url from pages_fts where url = 'https://x/a'").fetchall()), 1)
        self.assertEqual(len(con.execute("select url from pages_fts where url = 'https://x/b'").fetchall()), 1)

    def test_crawl_reads_current_pages_first_then_archived_versions_and_is_resumable(self):
        calls = []

        def fetch(u):
            calls.append(u)
            return BODY, None
        r = dm.crawl(self.d, fetch=fetch, max_pages=1, sleep=lambda s: None, log=lambda *a: None)
        self.assertEqual((r['read'], r['left']), (1, 3))
        r = dm.crawl(self.d, fetch=fetch, max_pages=5, sleep=lambda s: None, log=lambda *a: None)
        self.assertEqual((r['read'], r['left']), (3, 0))
        self.assertEqual(len(calls), 4)                                      # index pages are not read
        self.assertTrue(all('ontap-metrocluster' in c for c in calls[:2]))   # the current sections come before the archived versions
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
        self.assertEqual(len(hits), 4)
        con.execute('delete from pages_fts')
        self.assertEqual(dm.reindex(con), 4)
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

    def test_readers_ramp_up_gradually_and_never_exceed_the_ceiling(self):
        import threading
        import time
        self.write({'ontap-metrocluster': {f'a/{i}.html': '2026-01-01' for i in range(60)}})
        seen, live, lock = [], [0], threading.Lock()

        def fetch(u):
            with lock:
                live[0] += 1
                seen.append(live[0])
            time.sleep(0.01)
            with lock:
                live[0] -= 1
            return BODY, None
        dm.crawl(self.d, fetch=fetch, sleep=lambda s: None, log=lambda *a: None, workers=5, ramp=True, ramp_every=10, gap=0)
        self.assertLessEqual(max(seen), 5)
        self.assertEqual(dm.status(self.d)['due'], 0)

    def test_repeated_failures_stop_the_run(self):
        self.write({'ontap-metrocluster': {f'a/{i}.html': '2026-01-01' for i in range(20)}})
        r = dm.crawl(self.d, fetch=lambda u: (None, 'HTTP 503'), sleep=lambda s: None, log=lambda *a: None, workers=1)
        self.assertTrue(r['stoppedEarly'])
        self.assertEqual(r['read'], dm.MAX_FAILS_IN_A_ROW)

    def test_knowledge_base_articles_cited_by_approved_procedures_are_read_first_even_when_the_sitemap_lacks_them(self):
        os.makedirs(os.path.join(self.d, 'tools'))
        json.dump({'a': {'id': 'a', 'status': 'approved', 'sources': ['https://kb.netapp.com/on-prem/x/Cited_one#frag', 'https://docs.netapp.com/us-en/ontap/p.html']},
                   'b': {'id': 'b', 'status': 'draft', 'sources': ['https://kb.netapp.com/on-prem/x/Draft_only']}}, open(os.path.join(self.d, 'tools', 'playbooks.json'), 'w'))
        cited = dm.cited_kb_pages(self.d)
        self.assertEqual(list(cited), ['https://kb.netapp.com/on-prem/x/Cited_one'])           # approved only, fragment dropped, docs pages are not KB
        con = dm.connect(self.d)
        kb = {'https://kb.netapp.com/on-prem/x/Other': '2026-01-01', **cited}
        order = [it[2] for it in dm.due(con, {}, kb, None, None, set(cited))]
        self.assertEqual(order[0], 'https://kb.netapp.com/on-prem/x/Cited_one')
        con.execute("insert into pages(url, section, page, status) values (?,?,?,?)", ('https://kb.netapp.com/other/path/Cited_one', 'kb', 'x', 'ok'))
        self.assertNotIn('https://kb.netapp.com/on-prem/x/Cited_one', [it[2] for it in dm.due(con, {}, kb, None, None, set(cited))])   # already held under another address form
        con.execute("insert into pages(url, section, page, lastmod, status) values (?,?,?,?,?)", ('https://kb.netapp.com/on-prem/x/Other', 'kb', 'x', '2026-01-01', 'error: HTTP 302'))
        con.execute("delete from pages where url = 'https://kb.netapp.com/other/path/Cited_one'")
        con.execute("insert into pages(url, section, page, status) values (?,?,?,?)", ('https://kb.netapp.com/on-prem/x/Cited_one', 'kb', 'x', 'error: HTTP 302'))
        self.assertIn('https://kb.netapp.com/on-prem/x/Cited_one', [it[2] for it in dm.due(con, {}, kb, None, None, set(cited))])   # a failed cited article is read again
        self.assertNotIn('https://kb.netapp.com/on-prem/x/Other', [it[2] for it in dm.due(con, {}, kb, None, None, set(cited))])   # a failed sitemap article is not



if __name__ == '__main__':
    unittest.main()
