"""The Active IQ call budget: NetApp publishes 300 requests per five minutes per IP; the shared limiter waits only when the next call would pass it."""
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def now(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


class Budget(unittest.TestCase):
    def test_no_wait_below_the_limit_and_a_wait_for_the_oldest_to_leave_at_it(self):
        c = Clock()
        b = server._AiqBudget(limit=5, window=300.0, clock=c.now, sleep=c.sleep)
        for _ in range(5):
            self.assertEqual(b.wait(), 0.0)
            c.t += 1.0
        self.assertEqual(c.slept, [])
        waited = b.wait()                       # the sixth call inside the window: waits until the first call is 300 s old
        self.assertGreater(waited, 290.0)
        self.assertLess(waited, 300.0)
        self.assertEqual(len(c.slept), 1)

    def test_the_window_moves_on(self):
        c = Clock()
        b = server._AiqBudget(limit=2, window=300.0, clock=c.now, sleep=c.sleep)
        b.wait(); b.wait()
        c.t += 301.0
        self.assertEqual(b.wait(), 0.0)

    def test_zero_switches_it_off(self):
        c = Clock()
        b = server._AiqBudget(limit=0, window=300.0, clock=c.now, sleep=c.sleep)
        for _ in range(1000):
            self.assertEqual(b.wait(), 0.0)
        self.assertEqual(c.slept, [])

    def test_default_limit_is_below_the_published_300(self):
        self.assertLess(server._AiqBudget().limit, 300)


class Concurrency(unittest.TestCase):
    """The request-rate budget above caps calls per 5 minutes but never capped how many could be
    in flight at once -- confirmed live this let several concurrently-running harvest thread pools
    overwhelm Active IQ's backend badly enough that a 50-watchlist account's watchlist-serial
    resolution (run last, still sequential) silently came back empty for most watchlists that
    genuinely have members. _AIQ_CONCURRENCY caps true simultaneous in-flight calls regardless of
    how many separate ThreadPoolExecutors exist."""

    def test_gql_once_never_exceeds_the_concurrency_cap(self):
        cap = 3
        sem = threading.Semaphore(cap)
        in_flight, peak, lock = 0, 0, threading.Lock()

        def fake_http(method, url, headers, body):
            nonlocal in_flight, peak
            with lock:
                in_flight += 1
                peak = max(peak, in_flight)
            time.sleep(0.05)
            with lock:
                in_flight -= 1
            return 200, b'{"data": {}}'

        with patch.object(server, "_AIQ_CONCURRENCY", sem), \
             patch.object(server, "_AIQ_BUDGET", server._AiqBudget()), \
             patch.object(server, "_http", fake_http):
            threads = [threading.Thread(target=server._gql_once, args=("tok", "{ q }")) for _ in range(10)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertLessEqual(peak, cap)

    def test_default_concurrency_cap_is_a_small_positive_number(self):
        self.assertGreaterEqual(server._AIQ_CONCURRENCY._value, 1)
        self.assertLessEqual(server._AIQ_CONCURRENCY._value, 20)


if __name__ == "__main__":
    unittest.main()
