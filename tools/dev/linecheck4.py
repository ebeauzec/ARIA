"""Hot-fix releases (9.15.1P20HF1) must parse, compare after their P-release, stay on their line, and never turn a same-line plan into a new-line one.
Forces a hot-fix recommendation on a newer line (9.16.1P16HF1) on every demo ONTAP system on 9.15 and lists any plan target or finding text that leaves the line."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = r"""async () => {
  const out = [], P = _dfVerParse;
  const chk = (c, m) => { if (!c) out.push({ unit: m }); };
  chk(P('9.15.1P20HF1') && P('9.15.1P20HF1').text === '9.15.1P20HF1', 'parse keeps the hot fix');
  chk(_dfVerCmp(P('9.15.1P20HF1'), P('9.15.1P20')) > 0, 'HF1 is after its P-release');
  chk(_dfVerCmp(P('9.15.1P20HF1'), P('9.15.1P21')) < 0, 'HF1 is before the next P-release');
  const pick = _advPickFix(P('9.15.1P17'), ['9.14.1P18HF1', '9.15.1P20HF1', '9.16.1P16HF1', '9.17.1P11HF1']);
  chk(pick.pick && pick.pick.text === '9.15.1P20HF1', 'the fix is taken on the installed line');
  const s0 = state.systems.find(s => _platformFamily(s) === 'ontap');
  const adv = Object.keys(ADVISORY_RES).filter(id => (ADVISORY_RES[id].fixes || []).some(f => _advClass(f.product) === 'ontap' && (f.versions || []).some(v => /^9\.15\.\d+P\d+HF\d+$/.test(v)) && (f.versions || []).some(v => /^9\.16\.\d+P\d+HF\d+$/.test(v))));
  chk(adv.length > 0, 'the data holds an advisory fixed by a hot fix on both 9.15 and 9.16 (' + adv.length + ')');
  const ons = [];
  if (s0 && adv.length) {
    const fake = JSON.parse(JSON.stringify(s0)); fake.ontapVersion = '9.15.1P17'; fake.osVersion = '9.15.1P17';
    fake.risks = [{ id: 1, severity: 'critical', category: 'Security', advisoryId: adv[0], description: 'test', recommendation: 'Upgrade to ONTAP 9.16.1P16HF1 which includes the patch for this vulnerability.' }];
    fake.upgrades = { source: 'active-iq', aiqTarget: '9.16.1P16HF1', targetVersion: '9.16.1P16HF1' }; fake.recommendedOSVersion = '9.16.1P16HF1';
    _advResVersion++;
    try { _applyAdvisoryApplicability([fake]); _applyUpgradeLineTargets([fake]); _raiseTargetsToFixes([fake]); _alignRecommendationLines([fake]); } catch (e) { out.push({ err: String(e) }); }
    ons.push(fake);
    const t = _sysFixTarget(fake);
    chk(t && /^9\.15\./.test(t.vtext), 'fix target stays on 9.15 (' + (t && t.vtext) + ')');
    ons.forEach(s => { const u = s.upgrades;
      if (!/^9\.15\./.test(String(u.targetVersion))) out.push({ target: u.targetVersion });
      (s.risks || []).forEach(r => { if (/9\.16\./.test(String(r.recommendation || ''))) out.push({ rec: String(r.recommendation).slice(0, 100) }); }); });
  }
  return { n: ons.length, out };
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000); pg.wait_for_timeout(15000)
        res = pg.evaluate(JS); b.close()
finally:
    devlib.stop_server()
print('9.15 systems checked:', res['n'], '| problems:', len(res['out']))
for r in res['out'][:25]:
    print(r)
sys.exit(1 if res['out'] else 0)
