"""LUN capacity: the SAN/NAS summary counts LUNs with 90% or more of their size written, lists the fullest ones, and raises one finding (runs the real app.js through node)."""
import json, os, shutil, subprocess, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.environ.get('ARIA_APP_JS') or os.path.join(ROOT, 'app.js')
NODE = shutil.which('node')
HARNESS = r"""
const src = require('fs').readFileSync(process.argv[process.argv.length - 1], 'utf8');
const fn = name => { const i = src.indexOf('function ' + name + '('); if (i < 0) return ''; let d = 0, j = src.indexOf('{', i); for (let k = j; k < src.length; k++) { if (src[k] === '{') d++; else if (src[k] === '}' && --d === 0) return src.slice(i, k + 1); } return ''; };
const code = 'function _lunGrowthKick() {}\n' + ['_lvVolumeKiB', '_lvThinStats', '_dfPlural', '_sanNasStorageSummary'].map(fn).join('\n') + '\nreturn _sanNasStorageSummary;';
const f = new Function(code)();
const G = 1024 * 1024;   // KiB per GiB
const lv = (extra) => Object.assign({ lunCount: 4, lunUsableKiB: 400 * G, volumeCount: 2, volumeSizeKiB: 900 * G, volumeSizeUnitsFixed: true, volumeDataCount: 2, volumeDataThinCount: 2 }, extra);
const systems = [
  { systemName: 'sys-a', clusterName: 'c-a', customerName: 'Demo', lunVolumeSummary: lv({ lunUsageFetched: true, lunUsedKiB: 300 * G, lunOver90PctCount: 1, lunOver80PctCount: 2,
      lunTop: [{ name: 'lun_full', volume: 'vol_db', svm: 'svm1', usableKiB: 100 * G, usedKiB: 97 * G }, { name: 'lun_near', volume: 'vol_x', svm: 'svm1', usableKiB: 100 * G, usedKiB: 84 * G }] }) },
  { systemName: 'sys-b', clusterName: 'c-b', customerName: 'Demo', lunVolumeSummary: lv({ lunUsageFetched: true, lunUsedKiB: 100 * G, lunOver90PctCount: 0, lunOver80PctCount: 0, lunTop: [] }) },
  { systemName: 'sys-old', clusterName: 'c-o', customerName: 'Demo', lunVolumeSummary: lv({}) },   // harvested before per-LUN capacity was read
];
const r = f(systems), none = f([systems[2]]);
console.log(JSON.stringify({ over90: r.lunOver90Count, over80: r.lunOver80Count, sys90: r.lunSystemsOver90, covered: r.lunUsedSystems, usedTB: r.lunUsedTB,
  top: r.fullLuns.map(l => [l.lun, Math.round(l.pct)]), finding: r.findings.filter(x => /LUN/.test(x)), oldCovered: none.lunUsedSystems, oldFinding: none.findings.filter(x => /written/.test(x)) }));
"""
@unittest.skipUnless(NODE, 'node is not installed')
class LunCapacity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = subprocess.run([NODE, '-e', HARNESS, '--', APP], capture_output=True, text=True, encoding='utf-8', timeout=60)
        if p.returncode: raise AssertionError(p.stderr[-600:])
        cls.o = json.loads(p.stdout)
    def test_counts_and_fullest_first(self):
        o = self.o
        self.assertEqual((o['over90'], o['over80'], o['sys90'], o['covered']), (1, 2, 1, 2))
        self.assertEqual(o['top'], [['lun_full', 97], ['lun_near', 84]])
    def test_written_is_information_not_a_finding(self):
        # about a third of real LUNs have 90%+ of their blocks written, so it is shown but never raised as a finding
        self.assertEqual(self.o['finding'], [])
    def test_systems_without_per_lun_data_are_not_counted(self):
        self.assertEqual(self.o['oldCovered'], 0)
        self.assertEqual(self.o['oldFinding'], [])
if __name__ == '__main__':
    unittest.main()
