"""
test_seed_pack_current.py - the seed pack that ships with the program (reference/seed/seed_pack.zip) carries every written procedure and the matching rules.

A new installation (or a download from the repository) starts from the repository's files plus this pack, so a procedure or rule added after the pack was built
would be missing from the pack's copy. If this test fails, rebuild the pack on the development machine and commit it:

    python tools/reference_pack.py export reference/seed/seed_pack.zip

Stdlib only.

Run via: python tests/run_tests.py  (or directly: python tests/test_seed_pack_current.py)
"""

import io
import json
import os
import time
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
SEED = ROOT / "reference" / "seed" / "seed_pack.zip"
SETTLE_SECONDS = 20 * 60        # a data file changed more recently than this is skipped by the machine-data check (a live server rewrites them)
HOW = "rebuild it with: python tools/reference_pack.py export reference/seed/seed_pack.zip"


class SeedPackCurrentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.z = zipfile.ZipFile(io.BytesIO(SEED.read_bytes()))

    def test_every_procedure_is_in_the_pack(self):
        shipped = json.loads((ROOT / "tools" / "playbooks.json").read_text(encoding="utf-8"))["playbooks"]
        seeded = {e["id"]: e for e in json.loads(self.z.read("tools/playbooks.json"))["playbooks"]}
        missing = [e["id"] for e in shipped if e["id"] not in seeded]
        self.assertEqual(missing, [], "procedures missing from the seed pack; " + HOW)
        changed = [e["id"] for e in shipped if seeded[e["id"]] != e]
        self.assertEqual(changed, [], "procedures that differ in the seed pack; " + HOW)

    def test_rules_are_in_the_pack(self):
        self.assertEqual(self.z.read("resolution_rules.json"), (ROOT / "resolution_rules.json").read_bytes(), "resolution_rules.json differs in the seed pack; " + HOW)

    def test_library_copy_is_in_the_pack(self):
        lib = ROOT / "reference" / "netapp-library"
        names = {n for n in self.z.namelist() if n.startswith("reference/netapp-library/")}
        files = {p.relative_to(ROOT).as_posix() for p in lib.rglob("*") if p.is_file()}
        self.assertEqual(sorted(files - names), [], "library files missing from the seed pack; " + HOW)

    def test_reference_data_files_match_this_machine(self):
        """The reference datasets (firmware baselines, reviewed KB ids, enrichment, ...) that sit in data/ on the development machine are in the pack as they are now.
        Skipped where those files do not exist (a plain checkout): the pack is then the only source."""
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        import reference_pack as rp
        stale = []
        for rel, p in rp._collect(str(ROOT)):
            if not rel.startswith("data/") or rel == "data/" + rp.ENRICH_SEED or not rel.lower().endswith(".json"):
                continue
            if time.time() - os.path.getmtime(p) < SETTLE_SECONDS:
                continue      # the running server is writing this file right now (version catalog, EOA, derived tables): it is not settled, and the next release refreshes the pack
            try:
                want = rp._scrub_json(Path(p).read_bytes())
            except ImportError:
                self.skipTest("guards not available")
            if rel not in self.z.namelist() or self.z.read(rel) != want:
                stale.append(rel)
        self.assertEqual(stale, [], "reference files newer than the seed pack; " + HOW)


if __name__ == "__main__":
    unittest.main()
