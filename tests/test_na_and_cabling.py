"""A finding is never 'not applicable' because the system is unknown, and a cabling observation always names its modules."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = (ROOT / "app.js").read_text(encoding="utf-8")


class NotApplicableTests(unittest.TestCase):
    def test_the_risks_table_and_plan_window_pass_the_system(self):
        self.assertNotIn("_rrHtml(null,", SRC)
        self.assertIn("_rrHtml(_rkOwnerOf(r), r)", SRC)
        self.assertIn("_rrHtml(ownerSys, risk)", SRC)

    def test_unknown_model_does_not_rule_out_a_firmware_advisory(self):
        self.assertIn("if (!model) return true;", SRC)


class CablingTextTests(unittest.TestCase):
    def test_both_path_observation_names_the_shared_module_and_the_partner_modules(self):
        self.assertIn("sameMods.add(p.pm)", SRC)
        self.assertIn("reaches the shelf through module${pm.length === 1 ? '' : 's'} ${pm.join(' and ')}", SRC)
        self.assertNotIn("uses module ${other}, so the pair still has a path through each module", SRC)


if __name__ == "__main__":
    unittest.main()
