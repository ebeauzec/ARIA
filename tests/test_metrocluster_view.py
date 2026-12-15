"""MetroCluster view: every node is read for Mediator/AUSO findings, an IP configuration is not called fabric-attached, a partner Active IQ names but that is not in scope is
said so, the node count is the real one, and each finding carries what is reported, why it matters and what to do (run through node on the real app.js)."""
import json, os, shutil, subprocess, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.environ.get('ARIA_APP_JS') or os.path.join(ROOT, 'app.js')
NODE = shutil.which('node')

HARNESS = r"""
const src = require('fs').readFileSync(process.argv[process.argv.length - 1], 'utf8');
const grab = (a, b) => { const i = src.indexOf(a), j = src.indexOf(b, i); if (i < 0 || j < 0) throw new Error('missing ' + (i < 0 ? a : b)); return src.slice(i, j); };
const plural = src.slice(src.indexOf('function _dfPlural'), src.indexOf('\n', src.indexOf('function _dfPlural')));
const code = plural + '\n' + grab('const _MC_TYPE_LABEL', 'function computeFleetDRSummary');
const f = new Function('_platformFamily', '_unitOf', '_dataPlaybook', code + '; return { _mcTypeText, _dfMcFindings, _dfMcPairs, _dfMetroClusters, _dfMcSignals, _dfMcFindingsMd, _dfMcTally };')(
  () => 'ontap', s => ({ name: s.clusterName }), (r) => (/MAUSO disabled/.test(r.description) ? { impact: 'No automatic switchover.', steps: ['1. Run metrocluster show', '2. Run metrocluster configuration-settings mediator show', 'Source: https://x'], playbookId: 'p1' } : null));
const risk = (d, sev, detail) => ({ description: d, severity: sev, riskDetail: detail || '' });
const n = (cl, name, risks, extra) => Object.assign({ clusterName: cl, systemName: name, isMetroCluster: true, mcConfigType: 'FOUR_NODE_FABRIC', risks }, extra || {});
const out = {};
// the finding is on the SECOND node of the cluster only
const a1 = n('A', 'A-01', [], { mcDrClusterName: 'A2' }), a2 = n('A', 'A-02', [risk('MC-MED individual node has MAUSO disabled', 'high', 'Automatic switchover is not enabled on node A-02.'), risk('MC-MED mediator unreachable', 'high', 'Mediator at 10.0.0.1 is not reachable.')], { mcDrClusterName: 'A2' });
out.sig = f._dfMcSignals([a1, a2]);
out.typeIp = f._mcTypeText([a2]); out.typeFc = f._mcTypeText([a1]);
const b1 = n('B', 'B-01', [], { mcDrClusterName: 'B-DR' }), b2 = n('B', 'B-02', [], { mcDrClusterName: 'B-DR' });
const c1 = n('C', 'C-01', [], { mcConfigType: '' });
const d1 = n('A2', 'A2-01', [], { mcDrClusterName: 'A' });
const nodes = [a1, a2, d1, b1, b2, c1];
const v = f._dfMetroClusters(nodes, out.sig.mediator, out.sig.auso);
out.summary = v.summary; out.nodes = v.nodes; out.oos = v.outOfScope; out.noPartner = v.noPartner;
out.findings = v.findings.map(g => ({ title: g.title, impact: g.impact, steps: g.steps, clusters: g.clusters.map(c => c.cluster), detail: g.clusters[0].detail }));
out.md = f._dfMcFindingsMd(v);
out.health = v.health; out.healthClean = f._dfMetroClusters([b1], [], []).health;
out.tallyA = f._dfMcTally(v, 'A'); out.tallyB = f._dfMcTally(v, 'B');
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, 'node is not installed')
class MetroClusterView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = subprocess.run([NODE, '-e', HARNESS, '--', APP], capture_output=True, text=True, timeout=60)
        if p.returncode:
            raise AssertionError(p.stderr[-600:])
        cls.o = json.loads(p.stdout)

    def test_finding_on_a_second_node_is_seen(self):
        self.assertEqual(self.o['sig']['mediator'], ['A'])
        self.assertEqual(self.o['sig']['auso'], ['A'])

    def test_ip_is_not_called_fabric_attached(self):
        self.assertIn('MetroCluster IP', self.o['typeIp'])
        self.assertNotIn('fabric-attached', self.o['typeIp'])
        self.assertIn('four-node fabric-attached', self.o['typeFc'])

    def test_partner_named_by_active_iq_but_not_in_scope(self):
        self.assertEqual(self.o['oos'], [{'cluster': 'B', 'partner': 'B-DR'}])
        self.assertEqual(self.o['noPartner'], ['C'])
        self.assertIn('B -> B-DR', self.o['summary'])
        self.assertIn('6 nodes in all', self.o['summary'])

    def test_the_health_line_counts_the_open_findings(self):
        # a health line that says "no issue reported" while findings are open reads as healthy
        self.assertIn('Open findings: 2 on 1 of 4 clusters (2 high)', self.o['health'])
        self.assertIn('Open findings: none reported', self.o['healthClean'])

    def test_the_mediator_is_left_out_for_a_fabric_configuration(self):
        # NetApp's library: the Mediator is for MetroCluster IP. No finding names IP or the Mediator here, so the line has no Mediator part
        self.assertNotIn('Mediator', self.o['healthClean'])
        self.assertIn('Auto switchover (AUSO)', self.o['healthClean'])
        self.assertIn('for switchover this is the absence', self.o['healthClean'])
        # a Mediator finding: the Mediator stays
        self.assertIn('Mediator: UNREACHABLE (A)', self.o['health'])

    def test_cluster_tally(self):
        self.assertEqual(self.o['tallyA'], '2 high')
        self.assertEqual(self.o['tallyB'], 'none')

    def test_each_finding_says_what_why_how(self):
        g = [x for x in self.o['findings'] if 'MAUSO' in x['title']][0]
        self.assertEqual(g['detail'], 'Automatic switchover is not enabled on node A-02.')
        self.assertEqual(g['impact'], 'No automatic switchover.')
        self.assertEqual(len(g['steps']), 2)            # the "Source:" line is not a step
        md = self.o['md']
        self.assertIn('Why it matters: No automatic switchover.', md)
        self.assertIn('What to do, step 1: Run metrocluster show', md)
        self.assertIn('B reports B-DR as its DR partner, which is not among the systems in scope', md)
        self.assertIn('Flagged as MetroCluster without a partner:** C.', md)


class MausoProcedure(unittest.TestCase):
    def test_disabled_setting_gets_its_own_procedure_not_the_upgrade_one(self):
        import re
        pb = {e['id']: e for e in json.load(open(os.path.join(ROOT, 'tools', 'playbooks.json'), encoding='utf-8'))['playbooks']}
        hit = lambda i, t: re.search(pb[i]['match'], t, re.I)
        disabled = 'MC-MED individual node has MAUSO disabled Automatic switchover is not enabled on node n1-01.'
        self.assertTrue(hit('ontap.metrocluster-mauso-disabled', disabled))
        self.assertFalse(hit('ontap.upgrade-named-in-finding', disabled))
        old = 'MAUSO (Mediator Assisted Unplanned Switchover) not available. This node is running ONTAP 9.11.1P8 which does not provide the resiliency of MAUSO'
        self.assertTrue(hit('ontap.upgrade-named-in-finding', old))
        self.assertFalse(hit('ontap.metrocluster-mauso-disabled', old))
        self.assertEqual(pb['ontap.metrocluster-mauso-disabled']['status'], 'approved')


if __name__ == '__main__':
    unittest.main()
