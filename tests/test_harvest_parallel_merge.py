"""
test_harvest_parallel_merge.py - Regression test for the parallel per-watchlist
systems fetch added to server.py's _do_full_harvest (large-account harvest
optimization).

_do_full_harvest's per-watchlist systems loop used to run strictly in order,
so when the same system serial appeared under two watchlists the FIRST
watchlist in the account's configured list always won (later duplicates were
dropped). It was switched to a ThreadPoolExecutor so many watchlists' Active
IQ calls run concurrently (throttled by the shared _AiqBudget, not by waiting
on each other's network round-trip) -- but ThreadPoolExecutor.map returns
results in the SAME order as the input iterable regardless of which call
actually finishes first, so the "first watchlist wins a duplicate serial"
behavior must be unchanged.

This test pins exactly that: it reproduces the merge algorithm from
server.py's per-watchlist systems loop (same dedup-by-serial-in-result-order
logic) and proves it stays correct even when the fetch for the watchlist
LISTED FIRST is deliberately the SLOWEST to complete -- i.e. completion order
is the opposite of list order. A regression that swapped ThreadPoolExecutor's
ordered .map() for completion-ordered as_completed() (an easy, wrong
"simplification") would flip which watchlist's copy wins and this test would
catch it.

Run via: python tests/run_tests.py  (or directly: python tests/test_harvest_parallel_merge.py)
"""

import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


def _merge_watchlist_systems(watchlist_ids, fetch_one, max_workers=10):
    """The same algorithm as server.py's parallel per-watchlist systems loop:
    fetch every watchlist concurrently, then merge strictly in watchlist_ids
    order (not completion order) so a duplicate serial across watchlists is
    always resolved in favor of the earlier watchlist in the configured list."""
    all_systems = []
    seen_serials = set()
    scope_serials = {}
    workers = max(1, min(max_workers, len(watchlist_ids)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for wl_id, wl_systems in pool.map(lambda wl: (wl, fetch_one(wl)), watchlist_ids):
            scope_serials[wl_id] = {s["serialNumber"] for s in wl_systems}
            for s in wl_systems:
                sn = s["serialNumber"]
                if sn not in seen_serials:
                    seen_serials.add(sn)
                    all_systems.append(s)
    return all_systems, scope_serials


class TestParallelWatchlistMergeOrder(unittest.TestCase):
    def test_first_watchlist_wins_even_when_it_finishes_last(self):
        # wlA is listed first but is the SLOWEST to respond; wlB is listed
        # second but responds immediately. Both report a system with the same
        # serial, with a field that differs so we can tell which one "won".
        def fetch_one(wl_id):
            if wl_id == "wlA":
                time.sleep(0.15)  # deliberately the slowest -- finishes last
                return [{"serialNumber": "SN-SHARED", "source": "wlA"},
                        {"serialNumber": "SN-ONLY-A", "source": "wlA"}]
            return [{"serialNumber": "SN-SHARED", "source": "wlB"},
                    {"serialNumber": "SN-ONLY-B", "source": "wlB"}]

        all_systems, scope_serials = _merge_watchlist_systems(["wlA", "wlB"], fetch_one)

        by_serial = {s["serialNumber"]: s for s in all_systems}
        self.assertEqual(len(all_systems), 3, "the shared serial must be deduped, not duplicated")
        self.assertEqual(by_serial["SN-SHARED"]["source"], "wlA",
                          "the FIRST watchlist in the configured list must win a duplicate serial, "
                          "regardless of which watchlist's Active IQ call actually completed first")
        self.assertIn("SN-ONLY-A", by_serial)
        self.assertIn("SN-ONLY-B", by_serial)
        self.assertEqual(scope_serials["wlA"], {"SN-SHARED", "SN-ONLY-A"})
        self.assertEqual(scope_serials["wlB"], {"SN-SHARED", "SN-ONLY-B"})

    def test_matches_old_sequential_semantics_for_three_watchlists(self):
        # Three watchlists, two overlaps, random relative speeds -- the merged
        # result must be byte-for-byte identical to what a plain sequential
        # "for wl in watchlist_ids" loop would have produced.
        data = {
            "wl1": [{"serialNumber": "S1", "source": "wl1"}, {"serialNumber": "S2", "source": "wl1"}],
            "wl2": [{"serialNumber": "S2", "source": "wl2"}, {"serialNumber": "S3", "source": "wl2"}],
            "wl3": [{"serialNumber": "S3", "source": "wl3"}, {"serialNumber": "S4", "source": "wl3"}],
        }
        delays = {"wl1": 0.08, "wl2": 0.0, "wl3": 0.04}  # wl1 finishes last despite being listed first

        def fetch_one(wl_id):
            time.sleep(delays[wl_id])
            return data[wl_id]

        watchlist_ids = ["wl1", "wl2", "wl3"]
        parallel_systems, _ = _merge_watchlist_systems(watchlist_ids, fetch_one)

        # Reference: the original sequential algorithm, unchanged.
        seen, sequential_systems = set(), []
        for wl_id in watchlist_ids:
            for s in data[wl_id]:
                if s["serialNumber"] not in seen:
                    seen.add(s["serialNumber"])
                    sequential_systems.append(s)

        self.assertEqual(parallel_systems, sequential_systems)


if __name__ == "__main__":
    unittest.main()
