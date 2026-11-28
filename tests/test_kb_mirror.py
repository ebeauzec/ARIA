"""Knowledge base articles in the documentation mirror: only the public part is kept, and the address list comes from the site's own sitemaps."""
import json, os, sys, tempfile, unittest
from datetime import datetime, timezone
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import docs_mirror as dm  # noqa: E402

GATED = ('<html><head><title>How to unjoin a node - NetApp Knowledge Base</title><script type="application/ld+json">{"@type":"TechArticle","datePublished":"2020-06-10T09:48:27Z",'
         '"dateModified":"2026-11-20T05:03:47Z","description":"Remove a node"}</script></head><body><div class="mt-content-container">Applies to<br>ONTAP 9<p>Description</p>'
         '<p>This article describes the procedure to remove a node from a cluster.</p>Sign in to view the entire content of this KB article. SIGN IN<p>Back to top</p></div></body></html>')
OPEN = GATED.replace('Sign in to view the entire content of this KB article. SIGN IN', '<p>Step 1: run cluster show.</p>')


class T(unittest.TestCase):
    def test_a_gated_article_keeps_only_its_public_part(self):
        title, text, status, rec = dm.kb_extract(GATED)
        self.assertEqual(status, 'summary')
        self.assertEqual(title, 'How to unjoin a node')
        self.assertIn('remove a node from a cluster', text)
        self.assertNotIn('SIGN IN', text)
        self.assertTrue(rec['gated'])
        self.assertEqual(rec['modified'], '2026-11-20')

    def test_an_open_article_is_kept_in_full(self):
        _, text, status, rec = dm.kb_extract(OPEN)
        self.assertEqual(status, 'ok')
        self.assertIn('run cluster show', text)
        self.assertFalse(rec['gated'])

    def test_the_address_list_comes_from_the_sitemaps_and_is_kept_for_a_day(self):
        sm = '<urlset><url><loc>https://kb.netapp.com/on-prem/ontap/x/y/Article_One</loc><lastmod>2026-11-01</lastmod></url><url><loc>https://kb.netapp.com/on-prem</loc></url></urlset>'
        calls = []

        def fetch(u):
            calls.append(u)
            return sm, None
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'data'))
            urls = dm.kb_pages(d, fetch=fetch)
            self.assertEqual(list(urls), ['https://kb.netapp.com/on-prem/ontap/x/y/Article_One'])
            n = len(calls)
            dm.kb_pages(d, fetch=fetch)
            self.assertEqual(len(calls), n)           # kept: no new request within a day

    def test_due_lists_documentation_before_the_knowledge_base(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'data'))
            con = dm.connect(d)
            try:
                work = dm.due(con, {'ontap': {'a.html': '2026-01-01'}}, {'https://kb.netapp.com/on-prem/ontap/x/y/Z': '2026-01-01'})
            finally:
                con.close()
            self.assertEqual([w[0] for w in work], ['ontap', 'kb'])


if __name__ == '__main__':
    unittest.main()
