"""Directly read systems reach the same history and reporting tables Active IQ fills (tools/direct_bridge.py), so a dark site has trends and SQL reporting."""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import direct_bridge as B
import server as S


def _demo():
    with open(os.path.join(ROOT, "reference", "demo", "direct_demo.json"), encoding="utf-8") as fh:
        return json.load(fh)["fleet"]


class Bridge(unittest.TestCase):
    def test_platform_type_is_set_so_the_app_does_not_guess_from_the_model_name(self):
        def ent(product, model):
            return {"source": {"customer": "Demo"}, "collected_at": "2026-12-16T00:00:00Z", "facts": {"identity": {"name": "x", "product": product, "model": model, "serial": "1", "serials": ["1"], "models": [model]}, "capacity": {}, "nodes": [{"name": "x-1", "serial": "1", "model": model}]}}
        got = {p: B.records_from_facts(ent(p, m))[0]["platformType"] for p, m in (("E-Series", "E2860"), ("E-Series", "SG6060"), ("StorageGRID", "StorageGRID"), ("ONTAP", "AFF A400"))}
        self.assertEqual(got, {"E-Series": "E-SERIES", "StorageGRID": "STORAGEGRID", "ONTAP": "ONTAP"})

    def test_records_carry_the_standard_field_names(self):
        by = {}
        for e in _demo():
            for r in B.records_from_facts(e):
                by.setdefault((e["facts"].get("identity") or {}).get("product"), []).append(r)
        self.assertTrue(by.get("ONTAP") and by.get("FlashArray"))
        for recs in by.values():
            for r in recs:
                self.assertTrue(r["serialNumber"])
                self.assertIn("osVersion", r)
                self.assertTrue(r["customerName"])
        ont = by["ONTAP"]
        self.assertGreater(len({r["serialNumber"] for r in ont}), 1)                       # one record per node
        self.assertEqual(sum(1 for r in ont if r["capacityUsedKB"] is not None) , len({r["clusterName"] for r in ont}))   # cluster capacity counted once

    def test_mirror_writes_snapshots_and_reporting_rows(self):
        class FakeStore:
            def sources(self):
                return [{"id": i, "customer": e["source"].get("customer"), "site": e["source"].get("site"), "label": e["source"].get("label")} for i, e in enumerate(_demo())]

            def result(self, i):
                e = _demo()[i]
                return {"ok": 1, "payload": e["facts"], "collected_at": e.get("collected_at") or "2026-11-09T00:00:00Z"}
        import tempfile
        from pathlib import Path
        tmp = tempfile.mkdtemp()
        old_path, old_ready = S.DB_PATH, S._db_schema_ready
        S.DB_PATH, S._db_schema_ready = Path(tmp) / "t.db", False       # never the real cache
        db = S._init_db()
        try:
            n = B.mirror(db, FakeStore(), S._capture_snapshots, S._populate_reporting_tables)
            self.assertGreater(n, 0)
            self.assertGreater(db.execute("SELECT COUNT(*) FROM reporting_systems WHERE account_id='direct'").fetchone()[0], 0)
            self.assertGreater(db.execute("SELECT COUNT(*) FROM reporting_risks WHERE account_id='direct'").fetchone()[0], 0)
            self.assertGreater(db.execute("SELECT COUNT(*) FROM system_snapshots").fetchone()[0], 0)
        finally:
            db.close()
            S.DB_PATH, S._db_schema_ready = old_path, old_ready


if __name__ == "__main__":
    unittest.main()
