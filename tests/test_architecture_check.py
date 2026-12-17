"""tools/dev/architecture_check.py: the capacity sanity check must compare physical used to usable, not logical used.

A real customer cluster tripped the gate once (logical used above usable) purely from a healthy dedup/compression ratio, with
physical used well inside the usable capacity -- nothing wrong. usedTB is logical (pre-efficiency); usableTB is raw physical
capacity, so a well-reduced system legitimately shows logical used above physical usable.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools', 'dev'))
import architecture_check as AC  # noqa: E402


def cluster(name, usableTB, physUsed, tieredTB=0.0, platform="ONTAP", usedTB=None):
    return {"name": name, "platform": platform, "usableTB": usableTB, "tieredTB": tieredTB, "usedTB": usedTB if usedTB is not None else physUsed,
            "insight": {"capacity": {"physUsed": physUsed}}}


class CapacityProbsTests(unittest.TestCase):
    def test_an_efficient_system_with_logical_used_above_usable_is_not_flagged(self):
        c = cluster("EFFICIENT1", usableTB=60.4, physUsed=33.2, usedTB=84.6)   # logical used (84.6) above usable would fail the old check
        self.assertEqual(AC.capacity_probs([c]), [])

    def test_physical_used_genuinely_above_usable_with_no_tiering_is_flagged(self):
        c = cluster("OVERFULL", usableTB=60.0, physUsed=70.0)
        probs = AC.capacity_probs([c])
        self.assertEqual(len(probs), 1)
        self.assertIn("OVERFULL", probs[0])
        self.assertIn("70", probs[0])

    def test_tiered_data_exempts_a_cluster_above_usable(self):
        c = cluster("TIERED", usableTB=60.0, physUsed=70.0, tieredTB=20.0)
        self.assertEqual(AC.capacity_probs([c]), [])

    def test_a_non_ontap_cluster_is_never_checked(self):
        c = cluster("ARR1", usableTB=10.0, physUsed=50.0, platform="E-SERIES")
        self.assertEqual(AC.capacity_probs([c]), [])


if __name__ == "__main__":
    unittest.main()
