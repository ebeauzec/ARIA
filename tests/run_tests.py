"""
run_tests.py - AutoTAM regression suite entry point
=============================================================
Stdlib-only. Run before committing changes to tools/asup_parser.py or
server.py's multi-account logic:

    python tests/run_tests.py

Discovers and runs every test_*.py module in this directory.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

def _data_sizes(root):
    """Size of every data/*.json: a suite run must not shrink the reference data of the machine it runs on."""
    return {f.name: f.stat().st_size for f in (root / "data").glob("*.json")} if (root / "data").is_dir() else {}


def _shrunk(before, after):
    return sorted((n, b, after.get(n, 0)) for n, b in before.items() if b > 20000 and after.get(n, 0) < b / 2)


if __name__ == "__main__":
    here = Path(__file__).parent
    _before = _data_sizes(here.parent)
    # Tests that import server.py use ARIA_DATA_DIR for every file the server writes (direct-collection credentials and settings, caches):
    # point it at a throw-away folder so a test run never writes into the repository folder.
    _scratch = None
    if not os.environ.get("ARIA_DATA_DIR"):
        _scratch = tempfile.TemporaryDirectory(prefix="autotam_tests_")
        os.environ["ARIA_DATA_DIR"] = _scratch.name
    loader = unittest.TestLoader()
    suite = loader.discover(str(here), pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    _lost = _shrunk(_before, _data_sizes(here.parent))
    for _n, _b, _a in _lost:
        print("DATA FILE SHRANK DURING THE RUN: data/%s %d -> %d bytes (a test wrote to the real data folder)" % (_n, _b, _a))
    sys.exit(0 if result.wasSuccessful() and not _lost else 1)
