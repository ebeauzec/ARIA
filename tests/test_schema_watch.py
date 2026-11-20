import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import vendor_path  # noqa: F401
try:
    from graphql import build_schema
    HAVE = True
except Exception:
    HAVE = False
import aiq_schema_watch as W

OLD = "type Query { a: Int b(x: Int): String } type T { f: Int } enum E { X Y }"
NEW = "type Query { a: Int b(x: Int, y: Int): String c: Int } type T { f: Int g: Int } type U { h: Int } enum E { X Y Z }"


@unittest.skipUnless(HAVE, "graphql-core not installed")
class SchemaWatchTests(unittest.TestCase):
    def test_diff_finds_added_removed_and_altered(self):
        d = W.diff(W.inventory(build_schema(OLD)), W.inventory(build_schema(NEW)))
        self.assertEqual(d["addedTypes"], ["U"])
        self.assertIn("T.g", d["added"])
        self.assertIn("Query.c", d["added"])
        self.assertIn("enum E.Z", d["added"])
        self.assertTrue(any(x.startswith("Query.b:") for x in d["changed"]))
        back = W.diff(W.inventory(build_schema(NEW)), W.inventory(build_schema(OLD)))
        self.assertIn("T.g", back["removed"])
        self.assertEqual(W.diff({}, W.inventory(build_schema(NEW)))["added"], [])      # the first scan is a baseline

    def test_opportunity_is_open_until_the_harvest_reads_the_field(self):
        sch = build_schema("type Query { a: Int } type T { f: Int g: Int }")
        op = {"id": "x", "title": "x", "improves": "y", "paths": ["T.f", "T.g", "T.gone"]}
        r = W._opportunity_status(op, sch, {"T": {"f"}})
        self.assertEqual((r["status"], r["taken"], r["open"], r["gone"]), ("open", ["T.f"], ["T.g"], ["T.gone"]))
        self.assertEqual(W._opportunity_status(op, sch, {"T": {"f", "g"}})["status"], "taken")

    def test_attention_only_for_unseen_changes(self):
        self.assertTrue(W.needs_attention({"changed": True, "acknowledged": False}))
        self.assertFalse(W.needs_attention({"changed": True, "acknowledged": True}))
        self.assertFalse(W.needs_attention({"changed": False}))


if __name__ == "__main__":
    unittest.main()
