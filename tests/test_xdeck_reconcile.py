"""The cross-deck reconciliation helper used by the audit (pure Python)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "dev"))
from xdeck_lib import reconcile  # noqa: E402


class ReconcileTests(unittest.TestCase):
    def test_agreeing_decks_give_no_problem(self):
        d = {"exec": ["4 critical findings and 18 high findings are open across 10 systems."], "security": ["0 of 2 ONTAP clusters"], "summary": ["Ransomware protection is off on 2 ONTAP clusters"]}
        self.assertEqual(reconcile(d, {"critical": 4, "high": 18, "ontapClusters": 2}), [])

    def test_a_figure_that_differs_from_the_records_is_reported(self):
        d = {"exec": ["4 critical findings and 18 high findings are open across 10 systems."]}
        self.assertTrue(reconcile(d, {"critical": 4, "high": 17}))

    def test_two_decks_that_disagree_are_reported(self):
        d = {"summary": ["2 systems reach end of support within 36 months"], "ops": ["4 systems reach end of support within 36 months"]}
        r = reconcile(d, {})
        self.assertTrue(any("decks disagree" in x for x in r), r)

    def test_a_cluster_count_above_the_records_is_reported(self):
        self.assertTrue(reconcile({"security": ["0 of 11 ONTAP clusters"]}, {"ontapClusters": 8}))


if __name__ == "__main__":
    unittest.main()
