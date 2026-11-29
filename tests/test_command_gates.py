"""Command matrix (tools/command_matrix.py): which ONTAP commands and parameters exist on which release, and a procedure step that names one a release lacks is left out for a
system on that release (app.js _dataPlaybook, `_notOn`). The page part needs Playwright (skipped without it)."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8110")
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "dev"))
import command_matrix as cm  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None

PAGE = """
# volume modify

Modify volume attributes

## Description

x

## Parameters

-vserver <vserver name> - Vserver Name

[-is-dir-index-transfer-enabled {true|false}] - Directory Index Transfer Enabled

| [-volume <volume name>] - Volume Name

## Examples

volume modify -vserver vs1 -volume v1
"""

MX = {'releases': ['9.15.1', '9.16.1', '9.17.1'], 'commands': {
    'volume modify': {'r': 7, 'p': {'vserver': 7, 'volume': 7, 'is-dir-index-transfer-enabled': 4}},
    'security login group create': {'r': 6, 'p': {}}}}


class MatrixTests(unittest.TestCase):
    def test_a_command_page_gives_its_name_and_parameters(self):
        name, params = cm.parse_page('\n' + PAGE.strip('\n') + '\n')
        self.assertEqual(name, 'volume modify')
        self.assertEqual(params, {'vserver', 'is-dir-index-transfer-enabled', 'volume'})      # not the example's options, only the Parameters section

    def test_availability_per_release(self):
        self.assertEqual(cm.available(MX, ['volume', 'modify'], ['vserver'], '9.15.1')[0], True)
        self.assertEqual(cm.available(MX, ['volume', 'modify'], ['is-dir-index-transfer-enabled'], '9.16.1')[0], False)
        self.assertEqual(cm.available(MX, ['volume', 'modify'], ['is-dir-index-transfer-enabled'], '9.17.1')[0], True)
        self.assertEqual(cm.available(MX, ['security', 'login', 'group', 'create'], [], '9.15.1')[0], False)
        self.assertIsNone(cm.available(MX, ['volume', 'modify'], [], '9.12.1')[0])             # a release the matrix does not cover: nothing is claimed
        self.assertIsNone(cm.available(MX, ['volume', 'prose', 'words'], [], '9.16.1')[0])       # not a command of any release: nothing is claimed

    def test_gates_name_the_steps_and_releases(self):
        e = {'steps': ['1. Check: volume modify -vserver {svm}', '2. Change: volume modify -vserver {svm} -volume {volume} -is-dir-index-transfer-enabled true', '3. Confirm.'],
             'belowMin': {'steps': ['1. security login group create -vserver x']}}
        g = cm.gates_for(e, MX)
        self.assertEqual(g['steps'], {'1': ['9.15.1', '9.16.1']})
        self.assertEqual(g['belowMin'], {'0': ['9.15.1']})

    def test_only_steps_approved_by_hand_are_ever_left_out(self):
        e = {'id': 'x.y', 'steps': ['1. Check: volume show', '2. Change: volume modify -vserver {svm} -volume {volume} -is-dir-index-transfer-enabled true', '3. Confirm.']}
        self.assertEqual(cm.reviewed_gates(e, MX, {'reviewed': []}), {})                                              # nothing approved: nothing left out
        self.assertEqual(cm.reviewed_gates(e, MX, {'reviewed': [{'id': 'x.y', 'kind': 'steps', 'index': 1, 'releases': ['9.16.1']}]}), {'steps': {'1': ['9.16.1']}})
        self.assertEqual(cm.reviewed_gates(e, MX, {'reviewed': [{'id': 'x.y', 'kind': 'steps', 'index': 1, 'releases': ['9.17.1']}]}), {})   # approved for a release the step works on: not left out
        self.assertEqual(cm.reviewed_gates(e, MX, {'reviewed': [{'id': 'other', 'kind': 'steps', 'index': 1, 'releases': ['9.16.1']}]}), {})

    def test_the_shipped_review_list_never_removes_a_remediation_step(self):
        import json
        import playbooks as pbk
        mx = ROOT / 'data' / 'command_matrix.json'
        if not mx.exists():
            self.skipTest('command matrix not built')
        matrix = json.loads(mx.read_text(encoding='utf-8'))
        reviewed = cm.load_reviewed(str(ROOT))
        for e in pbk.load(str(ROOT / 'data'))['playbooks']:
            g = cm.reviewed_gates(e, matrix, reviewed)
            if e['id'] == 'ontap.max-directory-size':
                self.assertEqual(g, {}, 'the step that raises the limit must stay on every release')
            for kind, d in g.items():
                for i in d:
                    self.assertTrue(any(r.get('id') == e['id'] and str(r.get('index')) == i and r.get('why') for r in reviewed['reviewed']), (e['id'], kind, i))   # every entry says why


JS = r"""() => {
  const sys0 = Object.assign({}, state.systems.find(s => typeof _platformFamily === 'function' && _platformFamily(s) === 'ontap'));
  _DATA_PLAYBOOKS.push({ id: 'test.gate', status: 'approved', family: 'ontap', match: 'zzgatetest', noVerify: true, sources: [], cause: 'c', impact: 'i', options: [],
    steps: ['1. Check: volume show', '2. Change: volume modify -is-dir-index-transfer-enabled true', '3. Confirm: volume show'], _notOn: { steps: { '1': ['9.15.1', '9.16.1'] } } });
  const run = v => { const s = Object.assign({}, sys0, { ontapVersion: v, osVersion: v }); const pb = _dataPlaybook({ description: 'zzgatetest', riskDetail: '', severity: 'High', category: 'x' }, s); return pb ? pb.steps.filter(x => /^\d+\. /.test(x)) : null; };
  const out = { old: run('9.15.1P4'), new: run('9.17.1P2'), unknown: run('9.12.1P3') };
  _DATA_PLAYBOOKS.pop();
  return out;
}"""


@unittest.skipIf(sync_playwright is None, "Playwright is not available")
class GateInThePageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        devlib.start_server()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        ctx = cls.browser.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        cls.page = ctx.new_page()
        cls.page.goto(devlib.URL)
        cls.page.wait_for_function("window.state && state.systems && state.systems.length > 5", timeout=420000)
        cls.r = cls.page.evaluate(JS)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def test_a_step_the_release_lacks_is_left_out_and_the_rest_renumbered(self):
        self.assertEqual(self.r['old'], ['1. Check: volume show', '2. Confirm: volume show'])

    def test_a_release_that_has_it_keeps_every_step(self):
        self.assertEqual(len(self.r['new']), 3)
        self.assertEqual(self.r['new'][1], '2. Change: volume modify -is-dir-index-transfer-enabled true')

    def test_a_release_the_matrix_does_not_name_keeps_every_step(self):
        self.assertEqual(len(self.r['unknown']), 3)


if __name__ == '__main__':
    unittest.main()
