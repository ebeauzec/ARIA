"""Findings with no stored procedure name the system, release, serial, dates and what to hand to NetApp (app.js _specificFallback), not the same three generic steps for every system."""
import json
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
const a = src.indexOf('// ── Findings with no stored procedure'), b = src.indexOf('function generateDynamicRemediationPlan');
const ctx = { console, Math, JSON, Date, Set, Map, Object, Array, parseInt, isNaN, String };
vm.createContext(ctx);
vm.runInContext('const _rrBase = () => null; const _rrIsStockText = t => /^review/i.test(t);\n' + src.slice(a, b) + '\nthis.__f = _specificFallback; this.__n = _noPlanText;', ctx);
const [risk, sys] = JSON.parse(process.argv[3]);
console.log(JSON.stringify({ plan: ctx.__f(risk, sys), none: ctx.__n(risk) }));
"""


def run(risk, sys):
    with tempfile.TemporaryDirectory() as d:
        h = Path(d) / "h.js"
        h.write_text(HARNESS, encoding="utf-8")
        r = subprocess.run([NODE, str(h), str(ROOT / "app.js"), json.dumps([risk, sys])], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)


SYS = {"systemName": "node-a1", "clusterName": "cl-a", "model": "AFF A400", "serialNumber": "100000000001", "ontapVersion": "9.14.1P3"}


@unittest.skipUnless(NODE, "node not installed")
class SpecificFindings(unittest.TestCase):
    def test_contract_finding_names_the_system_serial_and_days(self):
        out = run({"description": "The Support Contract Has Expired: Ended 28 October 2026", "firstSeen": "2026-10-29T00:00:00Z"}, SYS)["plan"]
        text = json.dumps(out)
        self.assertIn("100000000001", text)
        self.assertIn("node-a1", text)
        self.assertIn("28 October 2026", text)
        self.assertNotIn("diagnostic commands", text)
        self.assertNotIn("Consult target platform", text)

    def test_certificate_finding_names_the_certificate_and_days(self):
        out = run({"description": "A Certificate Has Expired: Management: -40 Days"}, SYS)["plan"]
        text = json.dumps(out)
        self.assertIn("Management", text)
        self.assertIn("expired 40 days ago", text)
        self.assertIn("cl-a", text)

    def test_other_finding_carries_text_dates_and_case_details(self):
        out = run({"description": "Cluster LIF failover is not configured", "riskDetail": "LIF lif1 has no failover target", "severity": "high", "category": "Configuration",
                   "fixCategory": "NON_DISRUPTIVE", "firstSeen": "2026-09-01T00:00:00Z", "lastSeen": "2026-11-20T00:00:00Z", "recommendation": "Add a failover target to lif1"}, SYS)["plan"]
        text = json.dumps(out)
        for needle in ("lif1", "2026-09-01", "100000000001", "9.14.1P3", "Add a failover target", "non-disruptive"):
            self.assertIn(needle, text)
        self.assertNotIn("standard ONTAP diagnostic commands", text)

    def test_no_plan_text_quotes_the_finding(self):
        none = run({"description": "Some finding", "firstSeen": "2026-09-01T00:00:00Z"}, SYS)["none"]
        self.assertIn("Some finding", none)
        self.assertIn("2026-09-01", none)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(NODE, "node not installed")
class SeverityDefinitions(unittest.TestCase):
    def test_the_severities_in_a_scope_carry_active_iqs_own_definitions(self):
        h = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('// What each risk severity means in Active IQ'), b = src.indexOf('function compileRisksWordMd');
const ctx = { console, String };
vm.createContext(ctx);
vm.runInContext(src.slice(a, b) + '\nthis.__f = _sevDefsLine;', ctx);
console.log(JSON.stringify(ctx.__f(['critical', 'best_practice', 'unknown'])));
"""
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "h.js"
            p.write_text(h, encoding="utf-8")
            r = subprocess.run([NODE, str(p), str(ROOT / "app.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertIn("**Critical** is data loss", out)
        self.assertIn("**Best practice** is a deviation from documented best practices", out)
        self.assertNotIn("nknown", out)


def _node_eval(start, end, expr):
    h = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf(process.argv[3]), b = src.indexOf(process.argv[4]);
if (a < 0 || b < 0) { console.error('markers not found'); process.exit(2); }
const ctx = { console, String, Set, Number };
vm.createContext(ctx);
vm.runInContext(src.slice(a, b) + '\nthis.__r = ' + process.argv[5] + ';', ctx);
console.log(JSON.stringify(ctx.__r));
"""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "h.js"
        p.write_text(h, encoding="utf-8")
        r = subprocess.run([NODE, str(p), str(ROOT / "app.js"), start, end, expr], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node not installed")
class ReportedNotInferred(unittest.TestCase):
    def test_encryption_text_uses_what_active_iq_reports(self):
        sy = [{"systemName": "n1", "lunVolumeSummary": {"volumeDataCount": 10, "volumeUnencryptedCount": 4}},
              {"systemName": "n2", "lunVolumeSummary": {"volumeDataCount": 5, "volumeUnencryptedCount": 0}}]
        out = _node_eval("// What Active IQ reports about volume encryption", "function getFleetEnrichmentSections", "_encFacts(%s)" % json.dumps(sy))
        self.assertIn("4 of 15 data volumes not encrypted", out)
        self.assertIn("n1 (4)", out)
        none = _node_eval("// What Active IQ reports about volume encryption", "function getFleetEnrichmentSections", "_encFacts([])")
        self.assertIn("no volume list", none)

    def test_metrocluster_type_is_active_iqs_own(self):
        txt = _node_eval("// Active IQ's MetroCluster configuration type", "function _dfMcPairs", "_mcTypeText(%s)" % json.dumps([{"mcConfigType": "FOUR_NODE_FABRIC"}, {"mcConfigType": "FOUR_NODE_FABRIC"}]))
        self.assertEqual(txt, "four-node fabric-attached")
        self.assertEqual(_node_eval("// Active IQ's MetroCluster configuration type", "function _dfMcPairs", "_mcTypeText([{}])"), "not reported")


@unittest.skipUnless(NODE, "node not installed")
class DrClusterHardware(unittest.TestCase):
    """Active IQ's drPartner is the HA partner; the DR side is the cluster named by mcDrClusterName."""

    def test_dr_cluster_hardware_comes_from_the_dr_cluster_not_the_ha_partner(self):
        a = {"name": "a1", "isMetroCluster": True, "mcDrClusterName": "DRC", "clusterName": "SRC", "customerName": "C",
             "haPartner": {"serialNumber": "S2"}, "drPartner": {"serialNumber": "S2"}, "shelves": []}
        ha = {"name": "a2", "clusterName": "SRC", "customerName": "C", "shelves": [{"serialNumber": "HAX", "drives": {"totalCount": 24, "drives": []}}]}
        d1 = {"name": "d1", "clusterName": "DRC", "customerName": "C", "shelves": [{"serialNumber": "SH1", "drives": {"totalCount": 2, "drives": [{"serialNumber": "x1"}, {"serialNumber": "x2"}]}}, {"serialNumber": "SH2", "drives": {"totalCount": 1, "drives": [{"serialNumber": "x3"}]}}]}
        other = {"name": "o1", "clusterName": "DRC", "customerName": "OTHER", "shelves": [{"serialNumber": "SHZ", "drives": {"totalCount": 9, "drives": []}}]}
        expr = "(function(){ globalThis._dfName = function(x){ return x.name; }; var systems = %s; return [_drClusterHw(systems[0], systems), _drClusterText(systems[0], systems), _drClusterHw({isMetroCluster: false}, systems)]; })()" % json.dumps([a, ha, d1, other])
        out = _node_eval("// The hardware of a MetroCluster system's DR cluster", "function _cabPartner", expr)
        self.assertEqual(out[0]["nodes"], ["d1"])
        self.assertEqual(out[0]["shelves"], 2)
        self.assertEqual(out[0]["drives"], 3)
        self.assertIn("DR cluster DRC: 1 node (d1), 2 shelves, 3 drives", out[1])
        self.assertIsNone(out[2])
