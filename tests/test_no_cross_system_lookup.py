"""A risk id is an Active IQ signature id shared by many systems (and customers), and system names repeat. A plan or a document must never be taken from another
system because a lookup went by id or by name. These checks keep the unsafe patterns out of app.js."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()


def _func(name):
    i = SRC.index("function " + name + "(")
    j = SRC.find("\nfunction ", i + 10)
    return SRC[i:j]


class CrossSystemLookup(unittest.TestCase):
    def test_plan_button_passes_its_own_risk(self):
        self.assertIn("openRemediationModal(${r.id}, ${_ri})", SRC)

    def test_plan_modal_does_not_search_systems_by_risk_id(self):
        body = _func("openRemediationModal")[:1500]
        self.assertNotIn("state.systems", body.split("const modal")[0])
        self.assertNotRegex(body.split("const modal")[0], r"risks\.find\(")

    def test_system_lookup_by_name_is_safe(self):
        self.assertIn("function _sysIndex(", SRC)
        # the helpers that turn a finding's system into a system object go by serial number first and answer nothing for a repeated name
        for needle in ("_sxi.of(r)", "_sxiR.of(x)"):
            self.assertIn(needle, SRC)
        self.assertNotRegex(SRC, r"_sysByNameR\[")
        self.assertNotRegex(SRC, r"sysLookup\[s\.systemName\] = s;")

    def test_findings_are_grouped_by_a_name_that_two_systems_do_not_share(self):
        self.assertIn("function _sysLabeler(", SRC)
        # advisories, cases, field actions and hypervisors carry the labelled name, so two systems of one name never merge into one group
        self.assertNotRegex(SRC, r"allSecurityAdvisories\.push\(\{ systemName: sys\.systemName")
        self.assertNotRegex(SRC, r"allSupportCases\.push\(\{ systemName: sys\.systemName")


if __name__ == "__main__":
    unittest.main()
