"""A harvest that is interrupted resumes from the Active IQ answers it already received (server._resume_*, wrapped around _gql)."""
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import server as S

PAGE = {"data": {"systems": {"systems": [{"serialNumber": "X1"}], "cursor": "c1"}}}


class Resume(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._env = os.environ.get("ARIA_RESUME_DIR")
        os.environ["ARIA_RESUME_DIR"] = self.tmp.name
        os.environ.pop("ARIA_HARVEST_RESUME", None)
        self.calls = []
        self._live = S._gql_live

        def fake(token, query, variables=None):
            self.calls.append(query)
            if "privileged" in query:
                return 200, {"data": {"systems": None}, "errors": [{"message": "At least one mandatory argument is required"}]}
            return 200, PAGE
        S._gql_live = fake

    def tearDown(self):
        S._gql_live = self._live
        S._resume.update({"dir": None, "thread": None})
        if self._env is None:
            os.environ.pop("ARIA_RESUME_DIR", None)
        else:
            os.environ["ARIA_RESUME_DIR"] = self._env
        self.tmp.cleanup()

    def test_interrupted_run_is_replayed(self):
        self.assertEqual(S._resume_begin("acct"), 0)
        S._gql("t", "query { a }")
        S._gql("t", "query { b }")
        S._gql("t", "query { privileged }")           # an error answer with no data is never kept
        S._resume_finish(False)                        # interrupted
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(S._resume_begin("acct"), 2)
        self.calls.clear()
        st, resp = S._gql("t", "query { a }")
        self.assertEqual((st, resp), (200, PAGE))
        S._gql("t", "query { b }")
        S._gql("t", "query { privileged }")           # asked again
        self.assertEqual(self.calls, ["query { privileged }"])
        self.assertEqual(S._resume_finish(True)[0], 2)

    def test_finished_run_leaves_nothing(self):
        S._resume_begin("acct")
        S._gql("t", "query { a }")
        S._resume_finish(True)
        self.assertEqual(S._resume_begin("acct"), 0)

    def test_accounts_are_separate_and_old_files_expire(self):
        S._resume_begin("one")
        S._gql("t", "query { a }")
        S._resume_finish(False)
        self.assertEqual(S._resume_begin("two"), 0)
        S._resume_finish(False)
        d = S._resume_root() / "one"
        old = time.time() - S._RESUME_MAX_AGE_S - 60
        for f in d.glob("*.json.gz"):
            os.utime(f, (old, old))
        self.assertEqual(S._resume_begin("one"), 0)    # too old: starts fresh and clears

    def test_mutations_and_variables_are_never_cached(self):
        S._resume_begin("acct")
        S._gql("t", "mutation { x }")
        S._gql("t", "query($a:Int){ a }", {"a": 1})
        S._resume_finish(False)
        self.assertEqual(S._resume_begin("acct"), 0)

    def test_switch_off(self):
        os.environ["ARIA_HARVEST_RESUME"] = "0"
        try:
            self.assertEqual(S._resume_begin("acct"), 0)
            S._gql("t", "query { a }")
            self.assertEqual(S._resume.get("stored"), 0)
        finally:
            os.environ.pop("ARIA_HARVEST_RESUME", None)


if __name__ == "__main__":
    unittest.main()
