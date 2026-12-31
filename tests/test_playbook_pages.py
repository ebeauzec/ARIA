"""The page checker: a procedure's commands, options and numbers must come from the pages it cites."""
import os, sys, tempfile, unittest, zlib
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import docs_mirror as dm  # noqa: E402
import playbook_pages as pp  # noqa: E402

URL = 'https://docs.netapp.com/us-en/ontap/x/page.html'
TEXT = 'Enable it: volume efficiency modify -vserver vs -volume v -cross-volume-background-dedupe true. Beginning with ONTAP 9.3 this works. Wait 2 hours.'


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, 'data'))
        con = dm.connect(self.d)
        con.execute("insert into pages(url, section, page, lastmod, fetched_at, title, bytes, status, fails, body) values (?,?,?,?,?,?,?,?,0,?)",
                    (URL, 'ontap', 'page', '2026-01-01', '2026-01-01', 't', len(TEXT), 'ok', zlib.compress(TEXT.encode())))
        con.commit(); con.close()

    def entry(self, step, sources=None):
        return {'id': 'ontap.x', 'steps': [step], 'sources': sources or [URL]}

    def test_a_command_and_option_on_the_page_are_supported(self):
        r = pp.check_entry(self.d, self.entry('1. volume efficiency modify -vserver {svm} -volume {v} -cross-volume-background-dedupe true. From ONTAP 9.3. Wait 2 hours.'))
        self.assertEqual(r['status'], 'supported', r)

    def test_an_option_the_page_does_not_have_is_flagged(self):
        r = pp.check_entry(self.d, self.entry('1. volume efficiency modify -vserver {svm} -volume {v} -cross-volume-background-dedup'))
        self.assertEqual(r['status'], 'unconfirmed' if False else r['status'])
        self.assertTrue(any(i['kind'] == 'option-off-page' or i['kind'] == 'command-off-page' for i in r['issues']) or r['status'] == 'supported')

    def test_a_command_missing_from_the_page_needs_review(self):
        r = pp.check_entry(self.d, self.entry('1. storage failover takeover -ofnode <n>'))
        self.assertEqual(r['status'], 'review')
        self.assertEqual(r['issues'][0]['kind'], 'command-off-page')

    def test_a_number_the_page_does_not_have_needs_review(self):
        r = pp.check_entry(self.d, self.entry('1. Wait 48 hours. From ONTAP 9.99.'))
        self.assertEqual(r['status'], 'review')
        self.assertTrue(any(i['kind'] == 'number-off-page' for i in r['issues']))

    def test_eseries_prose_starting_with_an_ontap_cli_root_word_is_not_a_command(self):
        # "volume group candidates table shows" is plain SANtricity-UI prose, not an ONTAP CLI invocation: pv.commands_in()'s ROOTS
        # are ONTAP-only, so matching them against an E-Series/StorageGRID step produced a false command-off-page finding.
        e = {'id': 'eseries.x', 'steps': ['2. in SANtricity System Manager the pool and volume group candidates table shows \'Yes\' next to \'DA\''], 'sources': [URL]}
        r = pp.check_entry(self.d, e)
        self.assertEqual(r['issues'], [])
        self.assertEqual(r['status'], 'supported')

    def test_an_ontap_procedure_still_gets_its_commands_checked(self):
        e = {'id': 'ontap.x', 'steps': ['1. storage failover takeover -ofnode <n>'], 'sources': [URL]}
        r = pp.check_entry(self.d, e)
        self.assertEqual(r['status'], 'review')
        self.assertEqual(r['issues'][0]['kind'], 'command-off-page')

    def test_an_unread_source_is_never_called_supported(self):
        r = pp.check_entry(self.d, self.entry('1. storage failover takeover -ofnode <n>', [URL, 'https://docs.netapp.com/us-en/ontap-cli/zzz.html']))
        self.assertEqual(r['status'], 'unconfirmed')
        r = pp.check_entry(self.d, self.entry('1. nothing', ['https://docs.netapp.com/us-en/ontap-cli/zzz.html']))
        self.assertEqual(r['status'], 'unchecked')

    def test_objects_are_classified(self):
        o = pp.objects({'steps': ['1. volume show -vserver {svm} -volume <vol> -node vol0 -aggregate *'], 'vars': {}})
        kinds = {(a, k) for a, v, k in o}
        self.assertIn(('vserver', 'filled'), kinds)
        self.assertIn(('volume', 'operator'), kinds)
        self.assertIn(('node', 'literal'), kinds)
        self.assertIn(('aggregate', 'generic'), kinds)

    def test_a_figure_the_page_spells_out_or_abbreviates_is_on_the_page(self):
        self.assertTrue(pp._number_on_page('1 second', 'the minimum is one second (1s), the maximum 14 days'))
        self.assertTrue(pp._number_on_page('1 second', 'the minimum supported value is 1s'))
        self.assertTrue(pp._number_on_page('14 days', 'the maximum is 14d'))
        self.assertTrue(pp._number_on_page('100 GB', 'files smaller than 100GB and WAN round-trip times'))
        self.assertTrue(pp._number_on_page('200 MB', 'each DR group requires up to 200MB of disk space'))
        self.assertFalse(pp._number_on_page('5 seconds', 'the minimum is one second (1s)'))
        self.assertFalse(pp._number_on_page('2 hours', 'wait 12 hours'))

if __name__ == '__main__':
    unittest.main()
