import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import currency_scan as cs


class CurrencyScanTests(unittest.TestCase):
    def test_hot_fix_sorts_after_its_p_release_and_before_the_next(self):
        self.assertTrue(cs.vgt('9.15.1P20HF1', '9.15.1P20'))
        self.assertTrue(cs.vgt('9.17.1P12', '9.17.1P11HF1'))
        self.assertFalse(cs.vgt('9.19.1', '9.20.1'))

    def test_highest_release_and_branch(self):
        self.assertEqual(cs.vmax(['9.18.1', '9.19.1', 'x', '9.9.1P22']), '9.19.1')
        self.assertEqual(cs.branch_of('9.16.1P16HF1'), '9.16.1')

    def test_planning_constant_is_a_number_in_app_js(self):
        txt = open(os.path.join(cs.ROOT, 'app.js'), encoding='utf-8').read()
        import re
        self.assertTrue(re.search(r'const ONTAP_OOS_MAX_MINOR = \d+;', txt))

    def test_models_on_the_no_longer_supported_page_are_known_platforms(self):
        with open(os.path.join(cs.ROOT, 'app.js'), encoding='utf-8') as fh:
            names = cs.upgrade_limit_models(fh.read())
        for m in ('AFFA200', 'FAS2650', 'AFFA700', 'FAS2554', 'AFF8080'):
            self.assertIn(m, names)


if __name__ == '__main__':
    unittest.main()
