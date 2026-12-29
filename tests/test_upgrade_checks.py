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
const ids = (from, to) => f({ ontapVersion: from }, to).map(x => (checks.find(k => x.text.indexOf(k.action) >= 0) || {}).id || x.text.slice(0, 30));
const phases = f({ ontapVersion: '9.8.1' }, '9.9.1P5').concat(f({ ontapVersion: '9.7.0' }, '9.12.1P6')).map(x => x.phase);
console.log(JSON.stringify({
  a: ids('9.15.1P20', '9.16.1P9'), b: ids('9.11.1P3', '9.12.1P6'), c: ids('9.12.1P4', '9.13.1P10'), same: ids('9.16.1P2', '9.16.1P2'), d: ids('9.8.1', '9.9.1P5'),
  phases, e: ids('9.14.1P6', '9.15.1P3'), f: ids('9.10.1P2', '9.11.1P8'), g: ids('9.19.1', '9.20.1')
}));
"""


HARNESS2 = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const a = src.indexOf('const _verParseMemo'), b = src.indexOf('function _dfVerCmp(a, b)'), b2 = src.indexOf('\n', b);
const c = src.indexOf('function _upgradeCheckLines'), d = src.indexOf('function _signInFixSteps');
const e1 = src.indexOf('const _ONTAP_REL'), f1 = src.indexOf('function calculateUpgradePath');
const checks = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')).checks;
const code = 'var state = { upgrade_checks: ' + JSON.stringify(checks) + ' }; var REFERENCE_LIBRARY_UPGRADE_CAVEATS = {};\n' + src.slice(a, b2) + '\n' + src.slice(e1, f1) + '\n' + src.slice(c, d);
eval(code + '\nglobalThis.f = _upgradeCheckLines;');
const ids = (sys, to) => f(sys, to).map(x => (checks.find(k => x.text.indexOf(k.action) >= 0) || {}).id || x.text.slice(0, 30));
console.log(JSON.stringify({
  none: ids({ ontapVersion: '9.14.1P6' }, '9.15.1P3'),
  mcc: ids({ ontapVersion: '9.14.1P6', isMetroCluster: true }, '9.15.1P3'),
  sm: ids({ ontapVersion: '9.14.1P6', snapMirrorCount: 4 }, '9.15.1P3'),
  smXdp: ids({ ontapVersion: '9.11.1P3', snapMirrorCount: 4 }, '9.12.1P6'),
  smNoRange: ids({ ontapVersion: '9.12.1P3', snapMirrorCount: 4 }, '9.13.1P6'),
  multi: ids({ ontapVersion: '9.14.1P6' }, '9.19.1P3'),
  mccKb: ids({ ontapVersion: '9.17.1P4', isMetroCluster: true }, '9.19.1P3').filter(x => /-8(47111|57838)$/.test(x)),
  mccKbFixed: ids({ ontapVersion: '9.17.1P4', isMetroCluster: true }, '9.19.1P7').filter(x => /-8(47111|57838)$/.test(x)),
  noMccKb: ids({ ontapVersion: '9.17.1P4' }, '9.19.1P3').filter(x => /-8(47111|57838)$/.test(x)),
  direct: ids({ ontapVersion: '9.15.1P3' }, '9.19.1P3'),
  mccIp: ids({ ontapVersion: '9.8P5', isMetroCluster: true, model: 'AFF-A250' }, '9.10.1P3').filter(x => /^Because this/.test(x)).length,
  mccIpOther: ids({ ontapVersion: '9.8P5', isMetroCluster: true, model: 'AFF-A800' }, '9.10.1P3').filter(x => /^Because this/.test(x)).length,
  mccIpTo991: ids({ ontapVersion: '9.8P5', isMetroCluster: true, model: 'AFF-A250' }, '9.9.1P3').filter(x => /^Because this/.test(x)).length,
  mccIpFrom911: ids({ ontapVersion: '9.11.1P5', isMetroCluster: true, model: 'AFF-A250' }, '9.14.1P3').filter(x => /^Because this/.test(x)).length,
  mccIpNoMcc: ids({ ontapVersion: '9.8P5', model: 'AFF-A250' }, '9.10.1P3').filter(x => /^Because this/.test(x)).length,
}));
"""


class T(unittest.TestCase):
    def test_every_check_names_a_public_upgrade_page_and_valid_releases(self):
        d = json.loads((ROOT / "data" / "upgrade_checks.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(d["checks"]), 8)
        rel = re.compile(r"^9\.\d+\.\d+(?:(?:P|RC)\d+)?$")
        for c in d["checks"]:
            self.assertTrue(c["id"] and c["action"], c)
            self.assertTrue(c["source"]["url"].startswith(("https://docs.netapp.com/us-en/ontap/", "https://kb.netapp.com/on-prem/ontap/")), c["id"])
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
        self.assertEqual(sorted(r["a"]), ["arp-warnings"])   # ARP needs the target 9.16.1 or later; the derived What's-new table is not listed in plans
        self.assertEqual(r["b"], ["snapmirror-s3-licences"])                                                   # the S3 licence change starts at 9.12.1; SSH keys: the source is already 9.11.1
        self.assertEqual(sorted(r["c"]), ["ltr-snapshots-cascade", "nfs-v42-xattrs"])                         # source in the xattrs range; target blocks long-term retention on middle volumes, the source does not
        self.assertEqual(r["same"], [])                                                                          # not an upgrade
        self.assertEqual(r["d"], ["sp-account-roles"])
        self.assertEqual(r["e"], [])                                                                             # 9.14.1P6 to 9.15.1P3: both block it, nothing to disable; no other check starts here
        self.assertEqual(r["f"], ["ssh-host-key-fips"])                           # ssh-ed25519 support ends at 9.11.1
        self.assertEqual(r["g"], ["kmip-key-restore-9201"])
        self.assertEqual(r["phases"], ["after", "before", "before", "after", "after"])                          # checks to make before the upgrade and checks to make after it are kept apart

    def test_configuration_checks_follow_the_harvested_facts(self):
        if not NODE:
            self.skipTest("node not found")
        out = subprocess.run([NODE, "-e", HARNESS2, str(ROOT / "app.js"), str(ROOT / "data" / "upgrade_checks.json")], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr)
        r = json.loads(out.stdout)
        self.assertEqual(r["none"], [])                                               # no MetroCluster, no SnapMirror, one stage: none of the configuration checks
        self.assertEqual(r["mcc"], ["metrocluster-requirements"])
        self.assertEqual(sorted(r["mccKb"]), ["metrocluster-flexcache-andu-857838", "metrocluster-long-cp-847111"])   # both KB articles, MetroCluster only
        self.assertEqual(r["mccKbFixed"], ["metrocluster-flexcache-andu-857838"])                                     # CONTAP-847111 names releases up to 9.19.1P6
        self.assertEqual(r["noMccKb"], [])
        self.assertEqual(r["sm"], ["snapmirror-version-compat"])
        self.assertEqual(sorted(r["smXdp"]), ["snapmirror-dp-to-xdp", "snapmirror-s3-licences", "snapmirror-version-compat"])   # DP-type conversion starts at 9.12.1
        self.assertNotIn("snapmirror-dp-to-xdp", r["smNoRange"])
        self.assertIn("multi-stage-mixed-version", r["multi"])                        # 9.14.1 to 9.19.1 is two stages
        self.assertNotIn("multi-stage-mixed-version", r["direct"])                    # 9.15.1 to 9.19.1 is direct
        self.assertEqual(r["mccIp"], 1)                                              # MetroCluster FAS2750/FAS500f/A220/A250 from 9.8 to 9.10.1 or later: 9.9.1 first (NetApp upgrade paths page)
        self.assertEqual((r["mccIpOther"], r["mccIpTo991"], r["mccIpFrom911"], r["mccIpNoMcc"]), (0, 0, 0, 0))

    def test_every_command_in_a_check_is_in_the_command_reference(self):
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        import playbook_verify as pv
        mx = ROOT / "data" / "command_matrix.json"
        if not mx.exists():
            self.skipTest("command matrix not built")
        cm = json.loads(mx.read_text(encoding="utf-8"))["commands"]
        d = json.loads((ROOT / "data" / "upgrade_checks.json").read_text(encoding="utf-8"))
        seen = 0
        for c in d["checks"]:
            for words, params in pv.commands_in(c["action"]):
                seen += 1
                self.assertIn(" ".join(words), cm, (c["id"], words))
                for p in params:
                    self.assertIn(p, cm[" ".join(words)]["p"], (c["id"], words, p))
        self.assertGreaterEqual(seen, 1)

    def test_every_name_and_release_range_of_a_check_is_on_the_page_it_cites(self):
        import re
        import sqlite3
        import zlib
        db = ROOT / "data" / "docs_mirror.db"
        if not db.exists():
            self.skipTest("documentation mirror not present on this machine")
        con = sqlite3.connect(str(db))
        d = json.loads((ROOT / "data" / "upgrade_checks.json").read_text(encoding="utf-8"))
        checked = 0
        for c in d["checks"]:
            self.assertTrue(c.get("names"), c["id"])
            row = con.execute("select body from pages where section='ontap' and status='ok' and url = ?", (c["source"]["url"],)).fetchone()
            if not row:
                continue
            text = re.sub(r"\s+", " ", zlib.decompress(row[0]).decode("utf-8"))
            for n in c["names"]:
                self.assertIn(n, text, (c["id"], n))
                checked += 1
        con.close()
        self.assertGreater(checked, 0)

    def test_the_plan_lists_before_checks_ahead_of_the_upgrade_and_after_checks_behind_it(self):
        src = (ROOT / "app.js").read_text(encoding="utf-8")
        i = src.index("RELEASE-SPECIFIC CHECKS BEFORE THE UPGRADE")
        j = src.index('"UPGRADE EXECUTION:"', i)
        k = src.index("RELEASE-SPECIFIC CHECKS AFTER THE UPGRADE", j)
        self.assertLess(src.index('"PRE-UPGRADE CHECKLIST:"'), i)
        self.assertLess(i, j)
        self.assertLess(j, k)
        self.assertLess(src.index("14. Verify post-upgrade"), k)
        self.assertNotIn("9. This is a MULTI-HOP", src)                  # it was numbered 9 and so was the download step after it

    def test_a_dotted_parameter_name_is_kept_whole(self):
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        import command_matrix as cm
        page = "\n# vserver nfs modify\n\n## Parameters\n\n[-v4.2-xattrs {enabled|disabled}] - X\n\n[-v4-id-domain <text>] - Y\n"
        name, params = cm.parse_page(page)
        self.assertEqual(params, {"v4.2-xattrs", "v4-id-domain"})


if __name__ == "__main__":
    unittest.main()
