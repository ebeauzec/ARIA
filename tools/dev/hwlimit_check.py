"""Platform capacity-limit finding is judged per cluster (Active IQ's maximum is one figure shared by the nodes), not per node: python tools/dev/hwlimit_check.py
Two nodes of 45 TB raw each against a 100 TB maximum are 90% -> one 'Approaching platform capacity limit' finding for the cluster; 20 TB each -> none; one node of 96 TB -> high.
Exit 1 on any mismatch."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = """() => {
  const node = (n, raw, max) => ({ serialNumber: n, systemName: n, hostName: n, customerName: 'T', clusterName: 'C' + max + raw, platformType: 'ONTAP', platform: 'AFF A400', clusterRawCapacityTB: raw, platformExtras: { hwLimits: { maxCapacityTB: max } } });
  const f = sy => _dfPlatformInsights(sy).findings.filter(x => /platform capacity limit/.test(x.title)).map(x => x.severity + ':' + x.title);
  return { pairNear: f([node('a1', 45, 100), node('a2', 45, 100)]), pairLow: f([node('b1', 20, 100), node('b2', 20, 100)]), singleHigh: f([node('c1', 96, 100)]) };
}"""
pid = devlib.start_server(); bad = []
try:
    with sync_playwright() as pw:
        b = pw.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=420000)
        r = pg.evaluate(JS); print(r)
        want = {'pairNear': ['medium:Approaching platform capacity limit'], 'pairLow': [], 'singleHigh': ['high:At platform capacity limit']}
        bad = [k for k in want if r[k] != want[k]]; b.close()
finally:
    devlib.stop_server()
print('FAIL ' + ','.join(bad) if bad else 'OK'); sys.exit(1 if bad else 0)
