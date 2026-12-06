"""The sensitive-data guard must not read a software version as a private address, and must still flag real addresses."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import guard_sensitive as g


def _exempt(text):
    rx = [r for k, r in g.PATTERNS if k == "private address"][0]
    return g._is_version_string(text, rx.search(text))


class GuardVersionTests(unittest.TestCase):
    def test_versions_are_exempt(self):
        for t in ["<10.2.1.14-75sv", ">=10.1.2.3", "version 10.2.1.14", "release 10.2.1.14"]:
            self.assertTrue(_exempt(t), t)

    def test_real_addresses_stay_flagged(self):
        for t in ["host 10.1.2.3", "server=10.0.0.5", "ping 192.168.1.5", "10.1.2.3-gw"]:
            self.assertFalse(_exempt(t), t)


if __name__ == "__main__":
    unittest.main()
