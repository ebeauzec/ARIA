"""An ONTAP release without a property answers 400 and names it: the read is retried without that field (tools/direct_ontap._read_adaptive)."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import direct_ontap as do
import pure_client as pc


class Adaptive(unittest.TestCase):
    def test_drops_named_field_and_retries(self):
        seen = []

        def read(path, params):
            seen.append(params["fields"])
            if "disaggregated" in params["fields"]:
                return None, {"kind": pc.K_BAD, "detail": 'Field "disaggregated" is not a valid field.'}
            return {"name": "c1"}, None
        data, err, dropped = do._read_adaptive(read, "/api/cluster", {"fields": "name,uuid,disaggregated,version"})
        self.assertEqual(data, {"name": "c1"})
        self.assertIsNone(err)
        self.assertEqual(dropped, ["disaggregated"])
        self.assertEqual(seen[-1], "name,uuid,version")

    def test_gives_up_when_nothing_is_named(self):
        data, err, dropped = do._read_adaptive(lambda p, q: (None, {"kind": pc.K_BAD, "detail": "bad request"}), "/x", {"fields": "a,b"})
        self.assertEqual(err["kind"], pc.K_BAD)
        self.assertEqual(dropped, [])

    def test_other_errors_are_not_retried(self):
        n = []
        def read(p, q):
            n.append(1)
            return None, {"kind": pc.K_FORBIDDEN, "detail": "disaggregated"}
        do._read_adaptive(read, "/x", {"fields": "a,disaggregated"})
        self.assertEqual(len(n), 1)


if __name__ == "__main__":
    unittest.main()
