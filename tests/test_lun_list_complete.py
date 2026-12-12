"""
test_lun_list_complete.py - the LUN and volume list of a watchlist must not be saved short without a retry or a carry-over.
=========================================================================
Stdlib-only. Active IQ once answered the LUN and volume query of a watchlist (353 systems) with a 502, then with 100 systems and an empty second page and
no error. The short list was saved as complete: 253 systems lost their LUN and volume data and 30,000 LUNs vanished from the harvest. The harvest now asks
again until every system of the watchlist has a row (_fetch_scope_rows), and a system whose list never came back keeps the previous harvest's summary
(_keep_unfetched_lun_data).

Run via: python tests/run_tests.py  (or directly: python tests/test_lun_list_complete.py)
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import server


def _rows(*serials):
    return [{"serialNumber": s} for s in serials]


class FetchScopeRows(unittest.TestCase):
    def test_a_short_list_is_asked_again_until_complete(self):
        answers = [(_rows("A", "B"), False), (_rows("A", "B", "C"), False)]
        waits = []
        rows, blocked, missing = server._fetch_scope_rows(lambda: answers.pop(0), {"A", "B", "C"}, sleep=waits.append)
        self.assertEqual(sorted(r["serialNumber"] for r in rows), ["A", "B", "C"])
        self.assertEqual((blocked, missing), (False, 0))
        self.assertEqual(len(waits), 1)

    def test_rows_of_a_later_try_only_add_systems(self):
        first = [{"serialNumber": "A", "luns": 1}]
        second = [{"serialNumber": "A", "luns": 2}, {"serialNumber": "B", "luns": 3}]
        answers = [(first, False), (second, False)]
        rows, _, missing = server._fetch_scope_rows(lambda: answers.pop(0), {"A", "B"}, sleep=lambda s: None)
        by = {r["serialNumber"]: r["luns"] for r in rows}
        self.assertEqual(by, {"A": 1, "B": 3})
        self.assertEqual(missing, 0)

    def test_a_list_that_stays_short_reports_what_is_missing(self):
        calls = []
        def fetch():
            calls.append(1)
            return _rows("A"), False
        rows, _, missing = server._fetch_scope_rows(fetch, {"A", "B", "C"}, tries=3, sleep=lambda s: None)
        self.assertEqual(len(calls), 3)
        self.assertEqual(missing, 2)
        self.assertEqual(len(rows), 1)

    def test_an_empty_answer_is_asked_again(self):
        answers = [([], False), (_rows("A"), False)]
        rows, _, missing = server._fetch_scope_rows(lambda: answers.pop(0), None, sleep=lambda s: None)
        self.assertEqual(len(rows), 1)

    def test_a_complete_list_is_fetched_once(self):
        calls = []
        def fetch():
            calls.append(1)
            return _rows("A", "B"), False
        server._fetch_scope_rows(fetch, {"A", "B"}, sleep=lambda s: None)
        self.assertEqual(len(calls), 1)

    def test_a_privilege_block_is_not_asked_again(self):
        calls = []
        def fetch():
            calls.append(1)
            return [], True
        rows, blocked, missing = server._fetch_scope_rows(fetch, {"A"}, sleep=lambda s: None)
        self.assertTrue(blocked)
        self.assertEqual(len(calls), 1)
        self.assertEqual(missing, 0)   # no "systems still without a row" warning for a scope that was refused

    def test_a_scope_with_no_systems_is_not_waited_for(self):
        calls = []
        def fetch():
            calls.append(1)
            return [], False
        server._fetch_scope_rows(fetch, set(), sleep=lambda s: None)
        self.assertEqual(len(calls), 1)


class KeepUnfetchedLunData(unittest.TestCase):
    def test_a_system_without_a_list_keeps_the_previous_summary(self):
        now = [{"serialNumber": "A"}, {"serialNumber": "B"}]
        prev = [{"serialNumber": "A", "lunVolumeSummary": {"lunCount": 7}}, {"serialNumber": "B", "lunVolumeSummary": {"lunCount": 9}}]
        n = server._keep_unfetched_lun_data(now, prev, {"A"})
        self.assertEqual(n, 1)
        self.assertEqual(now[0]["lunVolumeSummary"], {"lunCount": 7, "keptFromPreviousHarvest": True})
        self.assertNotIn("lunVolumeSummary", now[1])   # B came back (even with no LUNs): nothing carried over

    def test_a_fresh_summary_is_never_replaced(self):
        now = [{"serialNumber": "A", "lunVolumeSummary": {"lunCount": 3}}]
        prev = [{"serialNumber": "A", "lunVolumeSummary": {"lunCount": 7}}]
        self.assertEqual(server._keep_unfetched_lun_data(now, prev, {"A"}), 0)
        self.assertEqual(now[0]["lunVolumeSummary"], {"lunCount": 3})

    def test_no_previous_harvest_is_fine(self):
        self.assertEqual(server._keep_unfetched_lun_data([{"serialNumber": "A"}], None, {"A"}), 0)

    def test_the_harvest_uses_both(self):
        src = (Path(__file__).parent.parent / "server.py").read_text(encoding="utf-8")
        self.assertIn("_fetch_scope_rows(lambda: _fetch_systems_for_scope(_flds, _scope), _exp)", src)
        self.assertIn("_keep_unfetched_lun_data(result.get(\"systems\")", src)


if __name__ == "__main__":
    unittest.main()
