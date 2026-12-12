"""The text lint of the audit tools (tools/dev/xproduct_lib.langlint) finds the defects the owner found by eye in 5.6.966: a change that "addresses 0 findings", a bracketed note written twice
in a row, a phrase doubled, and a part larger than its whole; and it does not flag plain correct text."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools', 'dev'))
import xproduct_lib as X


def rules(t):
    return {h.split(' :: ')[0] for h in X.langlint(t)}


class LangLintRules(unittest.TestCase):
    def test_a_change_that_clears_nothing(self):
        self.assertIn('change that clears nothing', rules('Upgrade ONTAP to 9.18.1P9 (addresses 0 findings)'))
        self.assertIn('change that clears nothing', rules('This step resolves no findings.'))
        self.assertNotIn('change that clears nothing', rules('Upgrade ONTAP to 9.18.1P9 (addresses 2 findings, all firmware flashed with it)'))
        self.assertNotIn('change that clears nothing', rules('the planned release; it clears none of the 2 open findings'))

    def test_a_doubled_note_or_phrase(self):
        self.assertIn('doubled note', rules('Update drive firmware (flashed with the OS upgrade) (flashed with the OS upgrade) here'))
        self.assertIn('doubled phrase', rules('flashed with the OS upgrade flashed with the OS upgrade'))
        self.assertNotIn('doubled note', rules('Update drive firmware (flashed with the OS upgrade) and (see the linked page)'))
        self.assertNotIn('doubled phrase', rules('Soon Soon is only two words'))

    def test_a_part_larger_than_its_whole(self):
        self.assertIn('part larger than its whole', rules('5 of 3 systems report'))
        self.assertNotIn('part larger than its whole', rules('3 of 5 systems report and 10 of 12 clusters'))


if __name__ == '__main__':
    unittest.main()
