"""tools/eoa_list.py: the merge of NetApp's end-of-availability page into data/eoa_database.json must never replace a saved list it cannot read."""
import json, os, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools'))
import eoa_list  # noqa: E402

PAGE = '<h2>AFF systems</h2>' + ''.join('<p>AFF A%d</p>' % n for n in (150, 250, 300, 400, 800, 900)) + '<h2>More resources</h2><p>Cisco 9336C-FX2</p><p>Terms of use</p>'


class MergeKeepsTheSavedListTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='autotam_eoa_')
        self.path = os.path.join(self.d, 'eoa_database.json')

    def run_merge(self):
        return eoa_list.harvest(self.d, lambda url: (PAGE, None))

    def test_the_dates_and_known_platforms_survive_a_merge(self):
        saved = {'platforms': ['A200'], 'dates': {'A200': '2022-01'}, 'knownPlatforms': ['H610S-1'], '_hciNote': 'note', 'switches': []}
        json.dump(saved, open(self.path, 'w', encoding='utf-8'))
        self.assertNotIn('error', self.run_merge())
        got = json.load(open(self.path, encoding='utf-8'))
        self.assertEqual(got['dates'], {'A200': '2022-01'})
        self.assertEqual(got['knownPlatforms'], ['H610S-1'])
        self.assertIn('A200', got['platforms'])
        self.assertIn('A400', got['platforms'])

    def test_a_saved_list_that_cannot_be_read_is_not_overwritten(self):
        open(self.path, 'w', encoding='utf-8').write('{"platforms": ["A200"], "dates": {"A200": ')   # a half-synced copy
        before = open(self.path, encoding='utf-8').read()
        res = self.run_merge()
        self.assertIn('error', res)
        self.assertEqual(open(self.path, encoding='utf-8').read(), before)

    def test_a_missing_list_is_created(self):
        self.assertNotIn('error', self.run_merge())
        self.assertIn('A400', json.load(open(self.path, encoding='utf-8'))['platforms'])


if __name__ == '__main__':
    unittest.main()
