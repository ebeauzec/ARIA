"""Active IQ query definitions: fields that Active IQ cannot serialise for every system stay out of the queries."""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Queries(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "api_queries.json"), encoding="utf-8") as fh:
            self.q = json.load(fh)

    def test_shelf_summary_does_not_ask_for_the_enum_field(self):
        text = json.dumps(self.q)
        frag = re.search(r'"SHELVES_SUMMARY_FIELDS": "([^"]*)"', open(os.path.join(ROOT, "api_queries.json"), encoding="utf-8").read())
        self.assertTrue(frag)
        self.assertNotIn("shelfModuleName", frag.group(1))   # ShelfModuleType fails for some modules and put a partial error on each page
        self.assertIn("moduleHardwareModel", frag.group(1))  # the name comes from here
        self.assertIn("shelvesSummary", text)


if __name__ == "__main__":
    unittest.main()
