import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import advisory_crosscheck as ac  # noqa: E402

TEXT = ("T\n\nFixes\nClustered Data ONTAP: 9.1P16, 9.4\nOld Product: no fix planned\n"
        "Other: see the advisory. KB 1 gives steps\r\n\nMore: 1.0\n\nWorkarounds\nNone.\nNote: 5.5\n")


class T(unittest.TestCase):
    def test_fixes_block_is_read_up_to_the_next_heading(self):
        f = ac.mirror_fixes(TEXT)
        self.assertEqual(f['Clustered Data ONTAP'], '9.1P16,9.4')
        self.assertEqual(f['Old Product'], 'wontfix')
        self.assertEqual(f['More'], '1.0')
        self.assertNotIn('Note', f)

    def test_a_changed_release_list_is_reported(self):
        cached = {'fixes': [{'product': 'Clustered Data ONTAP', 'versions': ['9.1P16'], 'wontfix': False},
                            {'product': 'Old Product', 'versions': [], 'wontfix': True}]}
        d = ac.compare(cached, TEXT, {})
        self.assertIn('Clustered Data ONTAP', [x['product'] for x in d])
        self.assertNotIn('Old Product', [x['product'] for x in d])


if __name__ == '__main__':
    unittest.main()
