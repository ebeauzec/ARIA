"""
test_harvest_unfiltered_refusal.py - an account without unfiltered_system_access is refused the unfiltered risk and case queries by design and is then read per watchlist.
That refusal must not be counted as a failed query ("the risk query failed for 1 of 89 watchlists ... this harvest is incomplete"): the harvest has no end-to-end test
harness, so this checks that the fallback clears the 'unfiltered' failure once the watchlists returned data.

Stdlib only.
"""
import re
import unittest
from pathlib import Path

SRC = (Path(__file__).parent.parent / "server.py").read_text(encoding="utf-8")


class UnfilteredRefusalTests(unittest.TestCase):
    def test_the_risk_fallback_clears_the_unfiltered_failure(self):
        self.assertRegex(SRC, r"discovered watchlist\(s\): \{len\(all_risk_instances\)\}\"[^\n]*\n\s+if all_risk_instances:\n\s+_risk_err\.pop\(\"unfiltered\", None\)")

    def test_the_case_fallback_clears_the_unfiltered_failure(self):
        self.assertRegex(SRC, r"discovered watchlist\(s\): \{len\(all_cases\)\}\"[^\n]*\n\s+if all_cases:\n\s+_case_err\.pop\(\"unfiltered\", None\)")

    def test_real_watchlist_failures_are_still_counted(self):
        self.assertIn('_risk_err[scope_label] = True', SRC)
        self.assertIn('_case_err[scope_wl_id or "unfiltered"] = True', SRC)


if __name__ == "__main__":
    unittest.main()
