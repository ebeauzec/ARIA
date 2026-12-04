"""The staged advisory pass (prepare the customers on screen first, the rest in idle slices) must be finished before a document is made or a scope is chosen."""
import os, re, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Staging(unittest.TestCase):
    def test_every_entry_point_finishes_the_pass_first(self):
        app = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        for sig in ("function downloadAllDeliverables() {", "function downloadDeliverableCategory(cat) {", "function downloadDeliverable(type) {", "function _planScopeSystems() {"):
            i = app.index(sig)
            self.assertIn("_stageEnsure(null)", app[i:i + 200], sig)
        i = app.index("function setFilter(type, value, acct) {")
        self.assertIn("_stageEnsure(", app[i:i + 900])
        self.assertIn("_stageEnsure(null)", open(os.path.join(ROOT, "decks.js"), encoding="utf-8").read())

    def test_scope_systems_are_prepared_first_and_the_fleet_wide_release_table_is_kept(self):
        app = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        self.assertIn("_applyUpgradeLineTargets(systems, universe)", app)
        self.assertIn("(universe || systems || [])", app)
        self.assertIn("byCust.get(k) || []", app)   # one customer at a time: targets are unified per customer


if __name__ == "__main__":
    unittest.main()
