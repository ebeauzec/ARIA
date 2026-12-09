"""Success plan helper `_spFindingPlan` counts clusters (not nodes) and the sustainability template skips a single low cluster.

Helpers are cut out of app.js and run in node (skipped without it). ARIA_APP_JS replaces the source file for mutation checks.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
APP = os.environ.get("ARIA_APP_JS") or str(ROOT / "app.js")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const fn = n => { const i = src.indexOf('function ' + n + '('); if (i < 0) throw new Error('missing ' + n); return src.slice(i, src.indexOf('\n}\n', i) + 3); };
const ctx = { console, Set, Map, Array, String,
  _unitOf: s => ({ key: s.unit }), _rrText: () => '', _uniqueSteps: a => [...new Set(a)] };
vm.createContext(ctx);
vm.runInContext(fn('_spFindingPlan') + '\nthis.f = _spFindingPlan;', ctx);
const systems = JSON.parse(process.argv[3]);
const r = ctx.f(systems, (r) => r.description === 'bad' ? 'Not in place' : '', { min: 1, metricLabel: 'm', challenges: (n) => 'c' + n, objectives: n => ['o' + n] });
console.log(JSON.stringify(r && { v: r.metricValue, a: r.affectedSystems.length }));
"""


def run(systems):
    d = tempfile.mkdtemp()
    h = Path(d) / "h.js"
    h.write_text(HARNESS, encoding="utf-8")
    out = subprocess.run([NODE, str(h), APP, json.dumps(systems)], capture_output=True, text=True, encoding="utf-8")
    shutil.rmtree(d, ignore_errors=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "node not installed")
class FindingPlan(unittest.TestCase):
    def test_two_nodes_of_one_cluster_count_once(self):
        r = run([{"serialNumber": "A", "systemName": "n1", "unit": "u1", "risks": [{"description": "bad"}]},
                 {"serialNumber": "B", "systemName": "n2", "unit": "u1", "risks": [{"description": "bad"}]}])
        self.assertEqual(r, {"v": 1, "a": 2})

    def test_no_finding_gives_no_plan(self):
        self.assertIsNone(run([{"serialNumber": "A", "systemName": "n1", "unit": "u1", "risks": [{"description": "ok"}]}]))


class AllObjectivesHaveSections(unittest.TestCase):
    def test_plan_document_does_not_cap_objective_sections(self):
        src = Path(APP).read_text(encoding="utf-8")
        self.assertNotIn("shown = objs.slice(0, 6)", src)
        self.assertNotIn("objs.slice(0, 10).forEach", src)

    def test_cotermination_plan_wording_and_goal(self):
        src = Path(APP).read_text(encoding="utf-8")
        self.assertNotIn("instead of ${groups.length} separate ones", src)
        self.assertIn("goal: 'one agreed co-term date and one renewal quote'", src)
        self.assertIn("const hold = tgt === base && !!spec.goal", src)

    def test_held_plans_have_a_goal_and_harvest_wording_is_not_doubled(self):
        src = Path(APP).read_text(encoding="utf-8")
        self.assertIn("goal: 'an approved replacement plan for each system'", src)
        self.assertIn("Active IQ harvests?", src)
        self.assertIn("goal: 'every new system taken through the onboarding checklist'", src)


class TrendIndex(unittest.TestCase):
    def test_trend_cache_key_uses_a_covering_index(self):
        src = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn("idx_snapshots_date_cap ON system_snapshots(snapshot_date, captured_at)", src)
        self.assertNotIn('db.execute("CREATE INDEX IF NOT EXISTS idx_snapshots_date ON system_snapshots(snapshot_date)")', src)


class PlanTextEdges(unittest.TestCase):
    def test_position_lines_do_not_double_the_full_stop(self):
        src = open(APP, encoding="utf-8").read()
        self.assertEqual(src.count("w.map(x => String(x).replace(/[.\s]+$/, ''))"), 2)
        self.assertIn("factors.map(x => String(x).replace(/[.\s]+$/, ''))", src)
        self.assertIn(".replace(/^Not in place: /, '').replace(/[.\s]+$/, '')", src)

    def test_ontap_only_sales_lines_need_an_ontap_system(self):
        src = open(APP, encoding="utf-8").read()
        self.assertIn("${targetSystems.some(s => _platformFamily(s) === 'ontap') ? `  Data reduction (ONTAP):", src)
        self.assertIn("${targetSystems.some(s => _platformFamily(s) === 'ontap') ? `  → Upgrade-cadence review".replace("\u2192", "→"), src)


class CommonStepsTable(unittest.TestCase):
    def test_common_steps_table_layout(self):
        with open(APP, encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("These steps apply to every objective and are done once for the whole plan.", src)
        self.assertIn("Milestone M2 is specific to each objective and is listed with it.", src)
        self.assertIn("const msCell = i === _prevMs ? '' :", src)
        self.assertIn("'Monthly, from '", src)
        self.assertIn("A('Report the outcome to the customer (what was fixed, what remains and why), then close the plan or agree the next one for what remains'", src)
        self.assertNotIn("A('Share the result with the customer", src)


class AbbreviatedDates(unittest.TestCase):
    def test_every_date_helper_uses_the_short_month(self):
        with open(APP, encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("return +d + ' ' + names[+mo - 1].slice(0, 3) + ' ' + y;", src)
        self.assertNotIn("l.trimStart()[0] === '|' ? names[+mo - 1].slice(0, 3)", src)
        i = src.index("function _dfLongDay")
        self.assertIn("'Jan', 'Feb', 'Mar'", src[i:i + 400])
        i = src.index("function _dxLongDate")
        self.assertIn("'Jan', 'Feb', 'Mar'", src[i:i + 400])
        self.assertNotIn("doc.date = d.getDate() + ' ' + ['January'", src)
        i = src.index("function _dlFilename")
        self.assertIn("{ month: 'short' }", src[i:i + 400])
        self.assertNotIn("{ month: 'long' })} ${d.getFullYear()}", src)


class ServerNoteDates(unittest.TestCase):
    def test_risk_list_note_uses_the_short_month(self):
        with open(ROOT / "server.py", encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("are recorded from 12 Oct 2026 onward", src)
        self.assertNotIn("12 October 2026 onward; older snapshots", src)


if __name__ == "__main__":
    unittest.main()
