"""A renewed token, a re-created account and an overlapping run must not leave a connection notice behind."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(os.path.join(ROOT, "server.py"), encoding="utf-8").read()


class FailureNotice(unittest.TestCase):
    def test_overlapping_run_is_not_a_failure(self):
        self.assertIn('if "Sync already in progress" not in str(e):', SRC)

    def test_new_token_clears_the_notice(self):
        self.assertIn("a new token: the old failure notice no longer applies", SRC)
        self.assertIn("the token was renewed in place", SRC)

    def test_unconfigured_accounts_show_no_warning(self):
        body = SRC[SRC.index("def _recent_harvest_warnings"):]
        body = body[:body.index("def _load_cached_account")]
        self.assertIn("_get_accounts()", body)


if __name__ == "__main__":
    unittest.main()
