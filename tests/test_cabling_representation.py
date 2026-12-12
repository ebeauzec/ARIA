"""
test_cabling_representation.py - what the cabling views show must match the data collected.
==========================================================================================
Runs the cabling logic of app.js in node (skipped without it). The rules this protects, which came from a real disconnect between the data and the pictures:

  * Only an Active IQ risk flags a cabling or connectivity issue (shelf and SAS cabling, HA interconnect, cluster network and switch cabling, MetroCluster links).
    What the cabling data shows on its own (a node that reaches a shelf through one module while its HA partner uses the other, for example) is an observation, never a finding.
  * Every Active IQ cabling risk is shown: none is dropped, and a risk repeated on every node of a cluster is shown once for the cluster.
  * The drawing marks only what an Active IQ risk names (its adapters and shelf ids) and the data points at.
  * _cabConsistency, the guard the reports run, finds an issue with no Active IQ risk behind it and an Active IQ risk that is not shown.
"""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const fn = n => { const i = src.indexOf('function ' + n + '('); if (i < 0) throw new Error('missing ' + n); const j = src.indexOf('\n}\n', i); return src.slice(i, j + 3); };
const rules = (() => { const i = src.indexOf('const _CAB_AIQ_RULES = ['); const j = src.indexOf('];', i); return src.slice(i, j + 2); })();
const code = [rules].concat(['_cabPortState', '_cabAiq', '_cabSwitches', '_cabPartner', '_cabReachOf', '_cabClusterSize', '_cabAnalyse', '_cabFleet', '_cabConsistency'].map(fn)).join('\n');
const ctx = { console, Set, Map, Object, Array, String, Number, parseInt, isNaN,
  _dfName: s => s.systemName, _unitOf: s => ({ key: (s.customerName || '') + '|' + (s.clusterName || s.systemName), name: s.clusterName || s.systemName }) };
vm.createContext(ctx);
vm.runInContext(code + '\nthis.__api = { _cabAiq, _cabAnalyse, _cabFleet, _cabConsistency };', ctx);
const input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const api = ctx.__api;
const out = {};
if (input.op === 'fleet') {
  const rows = api._cabFleet(input.systems);
  out.rows = rows.map(r => ({ name: r.name, issues: r.all.map(i => ({ name: i.name, sev: i.sev, cls: i.cls, src: i.src })), obs: r.an.obs.length, hit: r.an.shelves.filter(x => x.hit).map(x => x.id), hitAdapters: [...r.an.hitAdapters].sort(), hitShelves: [...r.an.hitShelves].sort() }));
  out.problems = api._cabConsistency(input.systems, rows);
} else if (input.op === 'guard') {
  const rows = api._cabFleet(input.systems);
  if (input.tamper) rows[0].all.push({ src: 'derived', name: 'Shelf 1: single path', sev: 'high', cls: 'sas', detail: '', text: 'x' }), rows[0].hi.push(rows[0].all[rows[0].all.length - 1]);
  out.problems = api._cabConsistency(input.systems, input.empty ? [] : rows);
}
console.log(JSON.stringify(out));
"""


def run(**inp):
    with tempfile.TemporaryDirectory() as d:
        h = Path(d) / "h.js"
        h.write_text(HARNESS, encoding="utf-8")
        f = Path(d) / "in.json"
        f.write_text(json.dumps(inp), encoding="utf-8")
        r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), str(f)], capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)


def shelf(i, paths, internal=False):
    return {"id": str(i), "dev": "0a.%s" % i, "internal": internal, "model": "DS224C", "mods": {"A": {"ext": 4, "conn": 2}, "B": {"ext": 4, "conn": 2}}, "drives": 24, "noSecondary": 0,
            "bad": [], "spares": 0, "slots": [], "bays": {"total": 24, "empty": 0}, "paths": paths}


def node(name, paths, risks=None, cluster="C1", partner=None, shelf_id=1):
    return {"systemName": name, "serialNumber": name, "customerName": "Cust", "clusterName": cluster, "haConfigured": True,
            "haPartner": {"hostName": partner} if partner else None, "risks": risks or [],
            "cabling": {"ports": [{"n": "0a", "st": "UP"}], "shelves": [shelf(shelf_id, paths)]}}


def risk(name, detail, sev="medium", rid=1):
    return {"id": rid, "description": name, "riskDetail": detail, "severity": sev, "guidance": [{"url": "", "displayName": "SAS and ACP Cabling Guide"}]}


BOTH = [{"p": "0a", "pm": "A", "s": "0d", "sm": "B", "n": 24}]
A_ONLY = [{"p": "0a", "pm": "A", "s": "", "sm": "", "n": 24}]
B_ONLY = [{"p": "0a", "pm": "B", "s": "", "sm": "", "n": 24}]


@unittest.skipIf(NODE is None, "node is not installed")
class Representation(unittest.TestCase):
    def test_healthy_pair_is_not_flagged(self):
        r = run(op="fleet", systems=[node("n1", BOTH, partner="n2"), node("n2", BOTH, partner="n1")])
        self.assertTrue(all(not x["issues"] for x in r["rows"]))
        self.assertEqual(r["problems"], [])

    def test_data_alone_never_flags(self):
        # each node reaches the shelf through one module and the partner through the other, a single path on one node's view only: no Active IQ risk, so no finding
        r = run(op="fleet", systems=[node("n1", A_ONLY, partner="n2"), node("n2", B_ONLY, partner="n1"), node("lone", A_ONLY, cluster="C2")])
        self.assertTrue(all(not x["issues"] for x in r["rows"]), r["rows"])
        self.assertTrue(any(x["obs"] > 0 for x in r["rows"]))   # the observation exists, kept apart
        self.assertEqual(r["problems"], [])

    def test_active_iq_flag_is_shown_and_marks_the_named_adapters(self):
        rk = [risk("All Shelves in a stack are on the same SAS Path", "The following adapter(s) have shelves connected via the same SAS path; 0a and 0d.", rid=77)]
        r = run(op="fleet", systems=[node("n1", BOTH, rk, partner="n2"), node("n2", BOTH, partner="n1")])
        n1 = [x for x in r["rows"] if x["name"] == "n1"][0]
        self.assertEqual([i["name"] for i in n1["issues"]], ["All Shelves in a stack are on the same SAS Path"])
        self.assertIn("0a", n1["hitAdapters"]); self.assertIn("0d", n1["hitAdapters"])
        self.assertEqual(n1["hit"], ["1"])   # the shelf behind adapter 0a is the one marked
        self.assertEqual(r["problems"], [])

    def test_shelf_ids_named_by_active_iq(self):
        rk = [risk("Incorrect SAS cabling", "Incorrect SAS cabling detected. The shelf stacks that contain shelf IDs 40 and 41 are not cabled correctly.", rid=5)]
        sy = node("n1", BOTH, rk, shelf_id=40)
        sy["cabling"]["shelves"].append(shelf(7, BOTH))
        r = run(op="fleet", systems=[sy])
        self.assertEqual(r["rows"][0]["hit"], ["40"])   # shelf 7 is not named, so it is not marked

    def test_unrelated_risks_are_not_cabling_flags(self):
        rk = [risk("Enable FlexCache to reduce the need for data replication", "", "best_practice", 2), risk("Shelf Modules with out-of-date firmware", "", "best_practice", 3)]
        r = run(op="fleet", systems=[node("n1", BOTH, rk)])
        self.assertEqual(r["rows"][0]["issues"], [])

    def test_cluster_risk_without_cabling_data_is_still_shown(self):
        sy = {"systemName": "n1", "serialNumber": "n1", "customerName": "Cust", "clusterName": "C9", "cabling": None,
              "risks": [risk("System Configuration: All cluster ports on a node are plugged into a single switch", "All cluster network ports are plugged into a single cluster switch.", rid=9)]}
        sy["risks"][0]["description"] = "All cluster ports on a node are plugged into a single switch"
        r = run(op="fleet", systems=[sy])
        self.assertEqual(len(r["rows"]), 1)
        self.assertEqual(r["rows"][0]["issues"][0]["cls"], "cluster")

    def test_cluster_wide_risk_is_reported_once_per_cluster(self):
        rk = lambda: [risk("Cluster Node Connect To Cluster Switch: Ports Mismatch", "The Cabling guide recommends using the same switch ports on each switch.", "best_practice", 12)]
        r = run(op="fleet", systems=[node("n1", BOTH, rk(), partner="n2"), node("n2", BOTH, rk(), partner="n1")])
        self.assertEqual(sum(len(x["issues"]) for x in r["rows"]), 1)
        self.assertEqual(r["problems"], [])

    def test_guard_finds_an_issue_without_an_active_iq_risk(self):
        rk = [risk("Incorrect SAS cabling", "x", rid=5)]
        r = run(op="guard", systems=[node("n1", BOTH, rk)], tamper=True)
        self.assertTrue(any("no Active IQ risk or documented-rule finding behind it" in p for p in r["problems"]), r)

    def test_guard_finds_a_dropped_active_iq_risk(self):
        rk = [risk("Incorrect SAS cabling", "x", rid=5)]
        r = run(op="guard", systems=[node("n1", BOTH, rk)], empty=True)
        self.assertTrue(any("Active IQ risk not shown" in p for p in r["problems"]), r)

    def test_no_derived_issue_can_reach_the_views(self):
        # the analysis returns issues only from Active IQ; the data-derived list is separate and named obs
        src = (ROOT / "app.js").read_text(encoding="utf-8")
        body = src[src.index("function _cabAnalyse("):]
        body = body[:body.index("\n}\n")]
        self.assertIn("issues: issuesAiq", body)
        self.assertNotRegex(body, r"return \{[^}]*issues,\s")   # never the raw derived list

    def test_directly_read_system_is_flagged_by_documented_rule_findings(self):
        # dark site: no Active IQ. The finding comes from direct_cabling.findings (NetApp's rules, judged across the HA pair) and carries the shelves it names
        chain = lambda mod: {"channel": "0a", "state": "UP", "phy": [], "levels": [{"level": 1, "shelf": "1.0", "serial": "S1", "product": "DS224C", "slot": mod, "wwn": "w", "next": None}]}
        def dn(name, partner, risks):
            return {"systemName": name, "serialNumber": name, "customerName": "Direct", "clusterName": "DC1", "_direct": True, "haConfigured": True, "haPartner": {"hostName": partner},
                    "risks": risks, "cabling": {"source": "ontap", "chains": [chain("A")], "shelfPorts": [], "ports": [], "shelves": []}}
        rk = [{"id": "direct-cab-single-path", "description": "Shelf is reached through one path only", "riskDetail": "The shelf is reached through one module only ...", "severity": "high", "refs": {"shelves": ["1.0"]}}]
        r = run(op="fleet", systems=[dn("d1", "d2", rk), dn("d2", "d1", rk)])
        shown = [x for x in r["rows"] if x["issues"]]
        self.assertEqual(len(shown), 1)   # once per cluster
        self.assertEqual(shown[0]["issues"][0]["src"], "direct")
        self.assertIn("1.0", shown[0]["hitShelves"])
        self.assertEqual(r["problems"], [])
        # the same data with no finding (a documented single-path HA pair, a partner not read ...) is never flagged
        r = run(op="fleet", systems=[dn("d1", "d2", []), dn("d2", "d1", [])])
        self.assertTrue(all(not x["issues"] for x in r["rows"]))


if __name__ == "__main__":
    unittest.main()
