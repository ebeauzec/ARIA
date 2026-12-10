"""Demo mode: the volume inventory, management software, monthly history, cabling and contract dates the demo fleet carries (run through node on the real app.js)."""
import json, os, re, shutil, subprocess, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.environ.get('ARIA_APP_JS') or os.path.join(ROOT, 'app.js')
NODE = shutil.which('node')

HARNESS = r"""
const src = require('fs').readFileSync(process.argv[process.argv.length - 1], 'utf8');
const grab = (a, b) => { const i = src.indexOf(a), j = src.indexOf(b); if (i < 0 || j < 0) throw new Error('missing ' + (i < 0 ? a : b)); return src.slice(i, j); };
const code = grab('function _demoHash(str)', 'const _demoDateOnly') + grab('function _demoRelativeContract', 'function _demoSynthOps(');
const f = new Function(code + '; return { _demoRng, _demoRelativeContract, _demoSynthVolumes, _demoSynthMgmt, _demoSynthMonthly, _demoSynthCabling, _demoRiskFixMeta, _demoSynthOps2, _demoHash };')();
const out = {};
const v = {}; f._demoSynthVolumes(v, f._demoRng('a'), 40, ['nfs', 'iscsi']); out.lv = v.lunVolumeSummary;
out.mgmt = f._demoSynthMgmt('cl1', Date.UTC(2026, 11, 10)); out.mgmtAgain = f._demoSynthMgmt('cl1', Date.UTC(2026, 11, 10));
const m = {}; f._demoSynthMonthly(m, f._demoRng('b'), Date.UTC(2026, 11, 10)); out.monthly = m.monthlyStats;
const shelves = [{ shelfId: '10', hardwareModel: { name: 'DS224C' }, drives: { totalCount: 24 } }, { shelfId: '11', hardwareModel: { name: 'DS224C' }, drives: { totalCount: 12 } }];
const c0 = { shelves }, c1 = { shelves }; f._demoSynthCabling(c0, () => 0.9, 0, 2, false); f._demoSynthCabling(c1, () => 0.9, 1, 2, false); out.cab0 = c0.cabling; out.cab1 = c1.cabling;
out.rel = f._demoRelativeContract({ contracts: { daysRemaining: -10, endDate: '2020-01-01' } }, Date.UTC(2026, 11, 10)).contracts.endDate;
out.relNaN = f._demoRelativeContract({ contracts: { daysRemaining: NaN, endDate: '2020-01-01' } }, Date.UTC(2026, 11, 10)).contracts.endDate;
out.fix = ['Update ONTAP to a release that fixes CVE-2024-1', 'Service processor firmware is out of date', 'Failed fan in shelf 3', 'AutoSupport transport is HTTP', 'Cable missing on port 1b'].map(d => f._demoRiskFixMeta({ description: d }));
const o2 = { originalShipDate: '2021-01-01', shelves: [{ serialNumber: 'SH1', shelfId: '10', hardwareModel: { name: 'DS224C' }, moduleHardwareModel: { name: 'IOM12' }, drives: { totalCount: 24, drives: [{ firmwareRevision: 'NA01', hardwareModel: { name: 'X1' } }] } }],
  vservers: [{ name: 'svm1', logicalInterfaces: [{ name: 'l1', serviceConfiguration: { dataProtocols: ['NFS'] } }] }], aggregateDetail: { aggregateCount: 1 }, isMetroCluster: true, risks: [], osVersion: '9.14.1' };
const sy = { serialNumber: 'S1', systemName: 'n1', clusterName: 'c1', platform: 'AFF A400', customerName: 'X' };
f._demoSynthOps2(o2, { s: sy, rng: f._demoRng('z'), now: Date.UTC(2026, 11, 10), nodes: [sy], eff: { physicalUsedTB: 20, rawCapacityTB: 60, usableCapacityTB: 45 }, fam: 'ontap', isCvo: false });
out.ops2 = o2;
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, 'node is not installed')
class DemoTelemetry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = subprocess.run([NODE, '-e', HARNESS, '--', APP], capture_output=True, text=True, timeout=60)
        if p.returncode:
            raise AssertionError(p.stderr[-600:])
        cls.o = json.loads(p.stdout)

    def test_volume_inventory_adds_up(self):
        lv = self.o['lv']; w = lv['workload']
        self.assertGreater(lv['volumeCount'], 8)
        self.assertEqual(sum(x['vols'] for x in w['byWorkload'].values()), lv['volumeCount'])
        self.assertEqual(sum(x['vols'] for x in w['svm'].values()), lv['volumeCount'])
        self.assertGreater(lv['lunCount'], 0)          # iscsi is among the protocols
        self.assertLessEqual(lv['volumeThinProvisionedCount'], lv['volumeCount'])

    def test_management_software_is_stable_and_known(self):
        self.assertEqual(self.o['mgmt'], self.o['mgmtAgain'])
        for a in self.o['mgmt']['apps']:
            self.assertIn(a['name'], ('OCUM', 'OCCM', 'CI'))
            self.assertRegex(a['lastCheckin'], r'^\d{4}-\d\d-\d\d$')

    def test_monthly_history_has_six_months(self):
        m = self.o['monthly']
        for k in ('uptime', 'arp', 'risks', 'cases'):
            self.assertEqual(len(m[k]), 6)
        self.assertTrue(all(x['totalVolumesCount'] >= x['totalVolumesWithArpEnabled'] for x in m['arp']))

    def test_ha_pair_reaches_each_shelf_through_both_modules(self):
        for i, sh in enumerate(self.o['cab0']['shelves']):
            a, b = sh['paths'][0], self.o['cab1']['shelves'][i]['paths'][0]
            self.assertEqual({a['pm'], a['sm']}, {'A', 'B'})
            self.assertNotEqual(a['pm'], b['pm'])      # the partner takes the other module first

    def test_risk_fix_metadata_kinds(self):
        kinds = [x['fixAction'] for x in self.o['fix']]
        self.assertEqual(kinds, ['OS_UPGRADE', 'FIRMWARE_UPGRADE', 'HW_REPLACEMENT', 'SW_CONFIG_CHANGE', 'HW_CONFIG_CHANGE'])
        self.assertEqual(self.o['fix'][1]['fixActionSub'], 'SP')
        self.assertEqual(self.o['fix'][2]['fixCategory'], 'DISRUPTIVE')

    def test_other_per_system_fields(self):
        o = self.o['ops2']
        p = o['capacitySplit']['physical']
        self.assertAlmostEqual((p['usedNASKiB'] + p['usedSANKiB'] + p['usedSnapshotsKiB']) / 1024 ** 3, 20, delta=0.01)
        self.assertEqual(len(o['energyForecast']), 12)
        self.assertEqual(o['driveDetail']['shelves'][0]['drives'], 24)
        self.assertEqual(o['shelfDetail']['SH1']['moduleType'], 'IOM12')
        self.assertEqual(o['lifFailover']['lifs'], 1)
        f = o['aggregateDetail']['forecasts'][0]
        self.assertTrue(f['name'].startswith('n1_aggr'))
        self.assertTrue(o['eosShelf'] > o['originalShipDate'] and o['eosDisk'] > o['originalShipDate'])
        self.assertEqual(o['mcDrClusterName'], 'c1-DR')
        self.assertTrue(0 < o['aiqHealthScore'] <= 99)
        self.assertEqual(len(o['perfTierHistory']), 12)

    def test_contract_end_date_follows_days_remaining(self):
        self.assertEqual(self.o['rel'], '2026-11-30')
        self.assertEqual(self.o['relNaN'], '2020-01-01')


if __name__ == '__main__':
    unittest.main()
