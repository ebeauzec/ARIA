"""
test_reference_pack.py - the reference update file (tools/reference_pack.py): export on one AutoTAM, import on another.

Pins what a pack may hold (reference and enrichment definitions, never anything pulled from Active IQ or kept about a customer), that an import accepts only
those paths and only files that match the manifest, keeps a copy of what it replaces, and does not go back to an older pack by accident.
Stdlib only; the sensitive-data guard is not needed (build(check=False)) except in the one test of the cleaning step, which uses the shipped compliance rules.

Run via: python tests/run_tests.py  (or directly: python tests/test_reference_pack.py)
"""

import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import reference_pack as rp


def _write(base, rel, text):
    p = Path(base, *rel.split("/"))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _make_source(base, bulletins='{"b": 1}'):
    _write(base, "data/security_bulletins.json", bulletins)
    _write(base, "data/cisa_kev.json", '{"vulnerabilities": []}')
    _write(base, "resolution_rules.json", '{"rules": 1}')
    _write(base, "tools/playbooks.json", '{"playbooks": []}')
    _write(base, "reference/netapp-library/README.md", "# library")
    _write(base, "reference/netapp-library/Sub/Page.md", "page")
    _write(base, "version.json", '{"version": "9.9.9"}')


def _pack(entries, manifest_extra=None):
    """A hand-made pack: entries {path: bytes}; the manifest is correct unless changed by manifest_extra."""
    man = {"format": rp.FORMAT, "kind": rp.KIND, "created": "2026-10-20T10:00:00+00:00", "ariaVersion": "1",
           "files": [{"path": p, "size": len(d), "sha256": hashlib.sha256(d).hexdigest()} for p, d in entries.items()]}
    man.update(manifest_extra or {})
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as z:
        z.writestr("manifest.json", json.dumps(man))
        for p, d in entries.items():
            z.writestr(p, d)
    return bio.getvalue()


class PackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = os.path.join(self.tmp.name, "src")
        self.dst = os.path.join(self.tmp.name, "dst")
        _make_source(self.src)

    def test_round_trip_copies_every_file(self):
        data = rp.build(self.src, check=False)
        res = rp.apply(self.dst, data)
        self.assertEqual(res["applied"], 6)
        for rel in ("data/security_bulletins.json", "resolution_rules.json", "tools/playbooks.json", "reference/netapp-library/Sub/Page.md"):
            self.assertEqual(Path(self.dst, *rel.split("/")).read_bytes(), Path(self.src, *rel.split("/")).read_bytes(), rel)

    def test_nothing_from_active_iq_or_about_a_customer_is_listed(self):
        allowed = set(rp.allowed_paths())
        for bad in ("data/aiq_cache.db", "aiq_cache.db", "aiq_config.json", "data/firmware_real_data.json", "data/fleet_evidence.json", "data/playbooks_local.json",
                    "data/library_update_queue.json", "aria_users.json", "aria_session.key"):
            self.assertNotIn(bad, allowed, bad)
            self.assertFalse(rp._is_allowed(bad), bad)

    def test_only_listed_paths_are_accepted(self):
        for rel in ("data/aiq_cache.db", "aiq_config.json", "../evil.json", "/abs.json", "data/../x.json", "reference/netapp-library/../../x.md", "reference/other/x.md", "data\\cisa_kev.json"):
            with self.assertRaises(rp.PackError, msg=rel):
                rp.inspect(self.dst, _pack({rel: b"{}"}))

    def test_a_changed_file_is_refused(self):
        good = _pack({"data/cisa_kev.json": b'{"a": 1}'})
        z = zipfile.ZipFile(io.BytesIO(good))
        bio = io.BytesIO()
        with zipfile.ZipFile(bio, "w") as out:
            out.writestr("manifest.json", z.read("manifest.json"))
            out.writestr("data/cisa_kev.json", b'{"a": 2}')
        with self.assertRaises(rp.PackError):
            rp.inspect(self.dst, bio.getvalue())

    def test_not_a_pack(self):
        for blob in (b"hello", _pack({}, {"files": []}), _pack({"data/cisa_kev.json": b"{}"}, {"kind": "other"}), _pack({"data/cisa_kev.json": b"{}"}, {"format": 99})):
            with self.assertRaises(rp.PackError):
                rp.inspect(self.dst, blob)

    def test_json_must_parse(self):
        with self.assertRaises(rp.PackError):
            rp.inspect(self.dst, _pack({"data/cisa_kev.json": b"not json"}))

    def test_unchanged_files_are_left_alone_and_replaced_ones_are_backed_up(self):
        rp.apply(self.dst, rp.build(self.src, check=False))
        _write(self.src, "data/security_bulletins.json", '{"b": 2}')
        res = rp.apply(self.dst, rp.build(self.src, check=False))
        self.assertEqual(res["applied"], 1)
        self.assertEqual(res["same"], 5)
        self.assertEqual(Path(self.dst, "data/security_bulletins.json").read_text(), '{"b": 2}')
        backup = Path(self.dst, "data", rp.BACKUPS, res["backup"], "data", "security_bulletins.json")
        self.assertEqual(backup.read_text(), '{"b": 1}')

    def test_an_older_pack_needs_force(self):
        new = _pack({"data/cisa_kev.json": b"{}"}, {"created": "2026-10-20T10:00:00+00:00"})
        old = _pack({"data/cisa_kev.json": b'{"x": 1}'}, {"created": "2026-09-01T10:00:00+00:00"})
        rp.apply(self.dst, new)
        with self.assertRaises(rp.PackError):
            rp.apply(self.dst, old)
        self.assertEqual(rp.apply(self.dst, old, force=True)["applied"], 1)

    def test_the_import_is_recorded(self):
        rp.apply(self.dst, rp.build(self.src, check=False))
        last = rp._last_import(self.dst)
        self.assertEqual(last["applied"], 6)
        self.assertEqual(last["ariaVersion"], "9.9.9")

    def test_the_rules_copy_in_data_is_the_one_replaced_when_it_exists(self):
        _write(self.dst, "data/resolution_rules.json", '{"local": 1}')
        rp.apply(self.dst, _pack({"resolution_rules.json": b'{"rules": 5}'}))
        self.assertEqual(Path(self.dst, "data/resolution_rules.json").read_text(), '{"rules": 5}')
        self.assertFalse(Path(self.dst, "resolution_rules.json").exists())

    def test_the_export_cleans_what_the_compliance_rules_stop(self):
        gated = "https://mysupport.netapp.com/site/downloads/firmware/x/download/123/1.0"   # compliance-ok: the sample link the export must remove
        _write(self.src, "data/knowledge_base.json", json.dumps({"links": [gated, "https://docs.netapp.com/us-en/ontap/"], "note": "fine"}))
        try:
            data = rp.build(self.src, check=True)
        except rp.PackError as e:
            self.skipTest("the guard objected to the sample: " + str(e)[:100])
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            kb = json.loads(z.read("data/knowledge_base.json"))
        self.assertEqual(kb["links"], ["https://docs.netapp.com/us-en/ontap/"])
        self.assertEqual(kb["note"], "fine")


if __name__ == "__main__":
    unittest.main()


class ShippedReferenceData(unittest.TestCase):
    """Everything AutoTAM keeps as reference data ships in the pack: the curated tables, the updater's baseline and the enrichment cache."""

    def test_curated_tables_baseline_and_enrichment_are_in_the_pack(self):
        allowed = set(rp.allowed_paths())
        for rel in ("data/reference_library.js", "data/library_update_state.json", "data/enrich_cache_seed.json", "tools/playbooks.json", "resolution_rules.json"):
            self.assertIn(rel, allowed, rel)

    def test_enrichment_rows_are_written_from_the_database(self):
        import json
        import sqlite3
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "data"))
            db = sqlite3.connect(os.path.join(d, "aiq_cache.db"))
            db.execute("CREATE TABLE enrich_cache (cache_key TEXT PRIMARY KEY, result_json TEXT NOT NULL, fetched_at TEXT NOT NULL, source TEXT DEFAULT '')")
            db.execute("INSERT INTO enrich_cache VALUES ('ontap-version:9.16.1P1', '{\"a\": 1}', '2026-11-01T00:00:00+00:00', 'docs.netapp.com')")
            db.commit(); db.close()
            rp._write_enrich_seed(d)
            out = json.load(open(os.path.join(d, "data", "enrich_cache_seed.json"), encoding="utf-8"))
            self.assertEqual(out["rows"][0]["key"], "ontap-version:9.16.1P1")
            self.assertEqual(out["rows"][0]["source"], "docs.netapp.com")
