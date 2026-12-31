"""release.py's three gate checks (consistency_check.py, xproduct_check.py, architecture_check.py) now run together instead of one after
another -- they are read-only and independent. This must not weaken the gate: any single failing check still blocks the release, a clean
run still passes, and --skip-xproduct/--skip-architecture still skip exactly those checks (and nothing else). Uses the `runner` seam so no
real browser or dev server is needed."""
import os
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "dev"))
import release  # noqa: E402


class ReleaseGateParallelTest(unittest.TestCase):
    def test_all_pass_blocks_nothing(self):
        calls = []

        def runner(script, env):
            calls.append((script, env['ARIA_DEV_PORT']))
            return 0, 'ok'
        failures = release.run_gate_checks('here', runner=runner)
        self.assertEqual(failures, [])
        self.assertEqual({c[0] for c in calls}, {'consistency_check.py', 'xproduct_check.py', 'architecture_check.py'})
        self.assertEqual(len({c[1] for c in calls}), 3, "each check must run on its own port, not share one")

    def test_a_single_failure_blocks_with_its_own_message(self):
        def runner(script, env):
            return (1, 'boom') if script == 'xproduct_check.py' else (0, 'ok')
        failures = release.run_gate_checks('here', runner=runner)
        self.assertEqual(len(failures), 1)
        self.assertIn('cross-product', failures[0])

    def test_every_check_failing_blocks_with_every_message(self):
        def runner(script, env):
            return 1, 'boom'
        failures = release.run_gate_checks('here', runner=runner)
        self.assertEqual(len(failures), 3)

    def test_skip_flags_skip_exactly_those_checks(self):
        calls = []

        def runner(script, env):
            calls.append(script)
            return 0, 'ok'
        release.run_gate_checks('here', skip_xproduct=True, skip_architecture=True, runner=runner)
        self.assertEqual(calls, ['consistency_check.py'])

    def test_checks_actually_run_concurrently_not_sequentially(self):
        """If this ever regresses to sequential execution, three 0.3s checks would take ~0.9s; run together they take ~0.3s."""
        lock = threading.Lock()
        overlap = []

        def runner(script, env):
            with lock:
                overlap.append(1)
            time.sleep(0.3)
            with lock:
                overlap.append(-1)
                was_concurrent = sum(overlap) > 1
            return 0, 'concurrent' if was_concurrent else 'alone'
        t0 = time.time()
        release.run_gate_checks('here', runner=runner)
        elapsed = time.time() - t0
        self.assertLess(elapsed, 0.8, f"three 0.3s checks took {elapsed:.2f}s -- looks sequential, not parallel")


if __name__ == "__main__":
    unittest.main()
