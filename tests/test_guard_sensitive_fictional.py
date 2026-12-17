"""tools/guard_sensitive.py: a harvested term that is also an owner-approved generic/fictional placeholder
(tools/guard_fictional.txt) must not block a commit or the seed pack, the same way a fictional serial number
or private address already does not. Real case: cluster1-01/cluster1-02, NetApp's own public CLI example node
names, collided with a harvested customer term of the same generic name and blocked reference_pack.refresh_seed().
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools'))
import guard_sensitive as g  # noqa: E402


class FakeMatcher:
    def __init__(self, terms):
        self.terms = terms
        self.lower = {t.lower(): t for t in terms}

    def find(self, text_lower):
        return {t for t in self.lower if t in text_lower}


class FictionalHarvestedTermTests(unittest.TestCase):
    def test_an_allowlisted_generic_node_name_is_not_flagged(self):
        findings = g.scan_text("doc.md", "cluster1::> cluster show\ncluster1-01   true   true\n", FakeMatcher(["cluster1-01"]))
        self.assertEqual([f for f in findings if "harvested" in f[2]], [])

    def test_a_real_harvested_term_not_on_the_allowlist_is_still_flagged(self):
        findings = g.scan_text("doc.md", "the customer's cluster is named zzqnotallowlistedzz\n", FakeMatcher(["zzqnotallowlistedzz"]))
        hits = [f for f in findings if "harvested" in f[2]]
        self.assertEqual(len(hits), 1)


if __name__ == "__main__":
    unittest.main()
