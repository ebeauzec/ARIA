"""test_risk_text_fallback.py -- the same missing-field bug as test_config_review_native_checks.py, found in several
more places while auditing the rest of app.js for it (owner instruction: "check for this kind of issue everywhere
else in the deliverables and app").
===========================================================================================================
A real Active IQ risk object never carries `.description`, `.title`, `.advisoryId` or `.cveDetails` -- those only
exist on AutoTAM's own synthetic findings (lifecycle, StorageGRID, advisory-matched security). A real risk's text
lives in `.shortName`/`.riskDetail`, and its catalog identity in `.riskId` (confirmed live: the same riskId repeats,
with identical shortName, across every node that raises it; no two different riskIds ever share a riskId).
Two central pieces of app.js read the broken fields directly, with no fallback:

  - `_riskKeyOf` (used by `_clusterBuild` to one-finding-per-cluster/grid/array dedupe risks across a unit's nodes):
    keyed every native risk on `[description||title, advisoryId, cveDetails]`, which are all empty for every native
    risk -- so every native risk on a unit produced the SAME key, and dedup collapsed a unit's entire native risk
    list down to whichever one risk was encountered first. Confirmed live against a real 2-node cluster: 313 real
    risks collapsed to 1, when the real distinct-finding count (by riskId) is 157. Fixed to key by riskId when a
    risk has one (real/native), falling back to the old text-based key only for synthetic risks (which have no
    riskId but do have a real .description).

  - `_filterAndDeduplicateRisks` (the "Top Corrective Actions" grouping behind the Risk & Remediation Brief and
    other deliverables): read `r.description` directly as a native risk's identity/grouping text in several places
    (the hardware-vs-software classification heuristic, the per-risk fix key, the findings pushed into each group).
    Every native risk resolved to `undefined`, so every ungrouped native critical/high risk landed under the exact
    same `individual:undefined` key -- collapsing them into one group -- and every finding row shown under a group
    displayed `undefined` for its description. Fixed with the same shortName/riskDetail fallback.

Runs the real functions in a node vm sandbox (same pattern as test_config_review_native_checks.py /
test_hardware_limit_switch_evidence.py), against real-shaped fixtures (no description/title/advisoryId/cveDetails,
only shortName/riskDetail/riskId, matching a real Active IQ risk record).
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

RISKKEY_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const line = n => { const i = src.indexOf('const ' + n + ' = '); if (i < 0) throw new Error('missing ' + n); const j = src.indexOf('\n', i); return src.slice(i, j); };
const input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const ctx = { console, String, Array };
vm.createContext(ctx);
vm.runInContext(line('_riskKeyOf') + '\nthis.__keys = input.map(_riskKeyOf);', Object.assign(ctx, { input }));
console.log(JSON.stringify(ctx.__keys));
"""

DEDUPE_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const fn = n => { const i = src.indexOf('function ' + n + '('); if (i < 0) throw new Error('missing ' + n);
  let depth = 0, started = false, j = i;
  for (; j < src.length; j++) { if (src[j] === '{') { depth++; started = true; } else if (src[j] === '}') { depth--; if (started && depth === 0) { j++; break; } } }
  return src.slice(i, j); };
const input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const code = [
  "const _GENERIC_BULLETIN_ROOT_RX = /never-matches-anything-xyz/;",
  "const _GATED_FIX_RX = /never-matches-anything-xyz/;",
  "const sevRankMerge = { critical: 0, high: 1, medium: 2, low: 3 };",
  "function _sysIndex(systems) { const byName = {}; (systems||[]).forEach(s => { if (s.systemName) byName[s.systemName] = s; }); return { of: () => ({}), byName: n => byName[n] || {} }; }",
  "function _truncate(s) { return s; }",
  "function riskResolution() { return null; }",
  "function _sysPlanTarget() { return null; }",
  "function _isPlatformStorageGRID() { return false; }",
  fn('_filterAndDeduplicateRisks'),
  fn('_dfMergeSameTarget'),
  fn('_dfMarkCommonRelease'),
].join('\n');
const ctx = { console, Set, Map, Object, Array, String, Number, Math, JSON, Infinity, isNaN, Date };
vm.createContext(ctx);
vm.runInContext(code + '\nthis.__out = _filterAndDeduplicateRisks(input.risks, input.systems);', Object.assign(ctx, { input }));
console.log(JSON.stringify(ctx.__out.map(g => ({ fix: g.fix, count: g.count, descriptions: g.findings.map(f => f.description) }))));
"""


def _run(node, harness_src, args):
    with tempfile.TemporaryDirectory() as d:
        harness = Path(d) / "harness.js"
        harness.write_text(harness_src, encoding="utf-8")
        input_path = Path(d) / "input.json"
        input_path.write_text(json.dumps(args), encoding="utf-8")
        out = subprocess.run(
            [node, str(harness), str(ROOT / "app.js"), str(input_path)],
            capture_output=True, text=True, timeout=30,
        )
        if out.returncode != 0:
            raise AssertionError(out.stderr)
        return json.loads(out.stdout)


def _native_risk(risk_id, short_name, detail=""):
    # shaped like a real Active IQ risk: no description/title/advisoryId/cveDetails, ever
    return {
        "riskId": risk_id, "severity": "high", "category": "Configuration",
        "shortName": short_name, "riskDetail": detail or short_name, "ack": False,
    }


class RiskKeyOfNativeRisks(unittest.TestCase):
    def setUp(self):
        if not NODE:
            self.skipTest("node not on PATH")

    def test_distinct_native_risks_get_distinct_keys(self):
        risks = [_native_risk("100", "Unowned drives found"), _native_risk("200", "Duplicate cluster LIFs"), _native_risk("100", "Unowned drives found")]
        keys = _run(NODE, RISKKEY_HARNESS, risks)
        self.assertEqual(len(set(keys)), 2, keys)
        self.assertEqual(keys[0], keys[2])  # same riskId on two nodes -> same key (the intended dedup)

    def test_synthetic_risk_without_riskid_still_keys_by_its_own_description(self):
        synthetic = [
            {"id": 507, "severity": "high", "category": "Lifecycle", "description": "ONTAP 9.8 is past end of limited support"},
            {"id": 508, "severity": "high", "category": "Lifecycle", "description": "Different lifecycle finding"},
        ]
        keys = _run(NODE, RISKKEY_HARNESS, synthetic)
        self.assertEqual(len(set(keys)), 2, keys)


class FilterAndDeduplicateRisksNativeRisks(unittest.TestCase):
    def setUp(self):
        if not NODE:
            self.skipTest("node not on PATH")

    def test_distinct_native_findings_are_not_collapsed_and_keep_real_text(self):
        risks = [
            dict(_native_risk("1", "Unowned drives found"), severity="critical", systemName="sysA"),
            dict(_native_risk("2", "Duplicate cluster LIFs"), severity="high", systemName="sysB"),
        ]
        out = _run(NODE, DEDUPE_HARNESS, {"risks": risks, "systems": [{"systemName": "sysA"}, {"systemName": "sysB"}]})
        all_desc = [d for g in out for d in g["descriptions"]]
        self.assertEqual(len(out), 2, out)
        self.assertIn("Unowned drives found", all_desc)
        self.assertIn("Duplicate cluster LIFs", all_desc)
        self.assertNotIn(None, all_desc)


if __name__ == "__main__":
    unittest.main()
