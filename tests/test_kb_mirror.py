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

    def test_an_advisory_from_the_feed_omits_internal_notes_and_portal_links(self):
        raw = json.dumps({'advisory': {'adv_id': 'ntap-20240105-0001', 'ntap_advisory_id': 'NTAP-20240105-0001', 'kb_title': 'CVE-2023-1 Test', 'kb_cve': ['CVE-2023-1'],
                          'kb_summary': 'A product incorporates a library with a flaw that can be exploited remotely and lead to denial of service.', 'kb_impact': 'DoS',
                          'kb_affected_list': ['Product A'], 'kb_fixes': [{'product': 'Product A', 'fixes': ['9.1P2'], 'wontfix': False, 'eos_link': 'https://mysupport.example/x'}],
                          'kb_workarounds': 'None.', 'kb_internal_notes': [{'jira': 'PSIRT-1', 'burt': 'B1'}], 'updated_date': '2025-05-29T00:00:00',
                          'kb_scoring_calc': [{'cve_id': 'CVE-2023-1', 'range': 'MEDIUM', 'score': 4.7}]}})
        title, text, status, rec = dm.advisory_extract(raw)
        self.assertEqual(status, 'ok')
        self.assertIn('Product A: 9.1P2', text)
        self.assertNotIn('PSIRT', text)
        self.assertNotIn('mysupport', text)
        self.assertEqual(rec['cve'], ['CVE-2023-1'])

    def test_hosts_are_taken_in_turn_so_readers_work_on_different_hosts(self):
        items = [('advisory', 'a1', 'u', ''), ('advisory', 'a2', 'u', ''), ('ontap', 'p1', 'u', ''), ('ontap', 'p2', 'u', ''), ('kb', 'k1', 'u', ''), ('kb', 'k2', 'u', '')]
        self.assertEqual([i[1] for i in dm._interleave(items)], ['a1', 'p1', 'k1', 'a2', 'p2', 'k2'])


    def test_pdf_list_keeps_only_pdf_viewer_addresses_and_reads_technical_reports_first(self):
        xml = ('<urlset><url><loc>https://www.netapp.com/pdf.html?item=/media/1-datasheet.pdf</loc><lastmod>2026-01-01</lastmod></url>'
               '<url><loc>https://www.netapp.com/pdf.html?item=/media/17174-tr4733.pdf</loc><lastmod>2026-02-01</lastmod></url>'
               '<url><loc>https://www.netapp.com/other/page/</loc></url></urlset>')
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'data'))
            urls = dm.pdf_pages(d, fetch=lambda u: (xml, None))
            self.assertEqual(len(urls), 2)
            self.assertIn('tr4733', list(urls)[0])
            con = dm.connect(d)
            try:
                work = dm.due(con, {}, None, None, urls)
            finally:
                con.close()
            self.assertEqual([w[0] for w in work], ['pdf', 'pdf'])

    def test_a_pdf_without_a_text_layer_is_not_kept_as_text(self):
        import pymupdf
        doc = pymupdf.open()
        doc.new_page()
        title, text, status, rec = dm.pdf_extract(doc.tobytes(), 'x/blank.pdf')
        self.assertEqual(status, 'gated')
        self.assertEqual(rec['kind'], 'pdf')


if __name__ == '__main__':
    unittest.main()
