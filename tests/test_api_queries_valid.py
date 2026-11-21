import json, os, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ApiQueriesValid(unittest.TestCase):
    def test_file_parses_and_fragments_are_strings(self):
        with open(os.path.join(ROOT, "api_queries.json"), encoding="utf-8") as f:
            d = json.load(f)          # an invalid control character here stopped a live capture once
        self.assertTrue(d)
        frags = d.get("fragments") if isinstance(d.get("fragments"), dict) else d
        for k, v in frags.items():
            if k.isupper():
                self.assertIsInstance(v, str, k)
                self.assertEqual(v.count("{"), v.count("}"), k)


if __name__ == "__main__":
    unittest.main()
