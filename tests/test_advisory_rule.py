"""Security advisories follow one rule for every system (owner, 2026-11-14): NetApp's published affected-version ranges are matched against the installed release for a system
read from Active IQ and for a system read directly alike, and what Active IQ itself raises for the system is kept with them. A condition in enrichSystemTelemetry (app.js) that
asks how the system was read would bring back the gap between the two modes, so the conditions are checked here."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _enrich_body():
    with open(os.path.join(ROOT, "app.js"), encoding="utf-8") as f:
        app = f.read()
    body = app[app.index("function enrichSystemTelemetry(s) {"):]
    return body[:body.index("\n}\n")]


class OneAdvisoryRule(unittest.TestCase):
    def setUp(self):
        self.body = _enrich_body()

    def test_the_advisory_risks_do_not_depend_on_how_the_system_was_read(self):
        at = self.body.index("// E. CVE/Advisory Version-Range Matching")
        cond = re.search(r"\n\s*if \(([^\n]*)\) \{", self.body[at:]).group(1)
        self.assertIn("osVer", cond)
        for word in ("isLiveData", "_source", "direct", "_demo"):
            self.assertNotIn(word, cond, "the advisory risks (510 and up) must not ask how the system was read: " + cond)

    def test_the_version_range_bulletins_do_not_depend_on_how_the_system_was_read(self):
        found = re.search(r"const dbMatches = ([^\n]*);", self.body)
        self.assertIsNotNone(found, "the version-range bulletin match is gone")
        expr = found.group(1)
        self.assertIn("getApplicableSecurityBulletins", expr)
        for word in ("isLiveData", "_source", "direct", "_demo"):
            self.assertNotIn(word, expr, "the version-range bulletins must not ask how the system was read: " + expr)

    def test_only_families_without_a_published_range_are_left_out(self):
        expr = re.search(r"const dbMatches = ([^\n]*);", self.body).group(1)
        self.assertIn("'eseries'", expr)
        self.assertIn("'element'", expr)


if __name__ == "__main__":
    unittest.main()
