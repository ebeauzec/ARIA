"""Release-bound upgrade checks written from NetApp's public upgrade pages (data/upgrade_checks.json, tools/dev/mk_upgrade_checks.py) and the app.js lookup that applies them
(_upgradeCheckLines): a check is shown only for an upgrade from and to the releases the page names."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

HARNESS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const a = src.indexOf('const _verParseMemo'), b = src.indexOf('function _dfVerCmp(a, b)'), b2 = src.indexOf('\n', b);
const c = src.indexOf('function _upgradeCheckLines'), d = src.indexOf('function _signInFixSteps');
const checks = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')).checks;
const code = 'var state = { upgrade_checks: ' + JSON.stringify(checks) + ' }; var REFERENCE_LIBRARY_UPGRADE_CAVEATS = { "9.16.1": ["a behaviour change"], "9.17.1": ["later one"] };\n' + src.slice(a, b2) + '\n' + src.slice(c, d);
eval(code + '\nglobalThis.f = _upgradeCheckLines;');
const ids = (from, to) => f({ ontapVersion: from }, to).map(x => (checks.find(k => x.indexOf(k.action) >= 0) || {}).id || x.slice(0, 30));
console.log(JSON.stringify({
  a: ids('9.15.1P20', '9.16.1P9'), b: ids('9.11.1P3', '9.12.1P6'), c: ids('9.12.1P4', '9.13.1P10'), same: ids('9.16.1P2', '9.16.1P2'), d: ids('9.8.1', '9.9.1P5'),
  e: ids('9.14.1P6', '9.15.1P3'), f: ids('9.10.1P2', '9.11.1P8'), g: ids('9.19.1', '9.20.1')
}));
"""


class T(unittest.TestCase):
    def test_every_check_names_a_public_upgrade_page_and_valid_releases(self):
        d = json.loads((ROOT / "data" / "upgrade_checks.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(d["checks"]), 8)
        rel = re.compile(r"^9\.\d+\.\d+(?:(?:P|RC)\d+)?$")
        for c in d["checks"]:
            self.assertTrue(c["id"] and c["action"], c)
            self.assertTrue(c["source"]["url"].startswith("https://docs.netapp.com/us-en/ontap/upgrade/"), c["id"])
            for k in ("fromBelow", "toMin"):
                if c.get(k):
                    self.assertTrue(rel.match(c[k]), (c["id"], k))
            for k in ("fromRanges", "toRanges"):
                for lo, hi in c.get(k) or []:
                    self.assertTrue(rel.match(lo) and rel.match(hi), (c["id"], k, lo, hi))

    def test_a_check_applies_only_between_the_releases_its_page_names(self):
        if not NODE:
            self.skipTest("node not found")
        out = subprocess.run([NODE, "-e", HARNESS, str(ROOT / "app.js"), str(ROOT / "data" / "upgrade_checks.json")], capture_output=True, text=True, encoding="utf-8")
        r = json.loads(out.stdout)
        self.assertEqual(sorted(r["a"]), sorted(["arp-warnings", "ONTAP 9.16.1: a behaviour chan"]))   # ARP needs the target 9.16.1 or later; the table entry of the release passed
        self.assertEqual(r["b"], ["snapmirror-s3-licences"])                                                   # the S3 licence change starts at 9.12.1; SSH keys: the source is already 9.11.1
        self.assertEqual(sorted(r["c"]), ["ltr-snapshots-cascade", "nfs-v42-xattrs"])                         # source in the xattrs range; target blocks long-term retention on middle volumes, the source does not
        self.assertEqual(r["same"], [])                                                                          # not an upgrade
        self.assertEqual(r["d"], ["sp-account-roles"])
        self.assertEqual(r["e"], [])                                                                             # 9.14.1P6 to 9.15.1P3: both block it, nothing to disable; no other check starts here
        self.assertEqual(r["f"], ["ssh-host-key-fips"])                           # ssh-ed25519 support ends at 9.11.1
        self.assertEqual(r["g"], ["kmip-key-restore-9201"])


if __name__ == "__main__":
    unittest.main()
