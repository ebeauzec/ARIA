"""Decks and release lines: with every ONTAP system made to look as if Active IQ recommended 9.19.1P3, no deck may name that release for a system on another line,
and every deck of a customer with systems on 9.12.1 or older must say so.  python tools/dev/deckline.py   (demo data; prints counts and slide titles only)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = r"""async () => {
  await _ensureDataPlaybooks();
  const ons = state.systems.filter(s => _platformFamily(s) === 'ontap');
  ons.forEach(s => { s.recommendedOSVersion = '9.19.1P3'; if (s.upgrades) { s.upgrades.aiqTarget = '9.19.1P3'; s.upgrades.targetVersion = '9.19.1P3'; s.upgrades.source = 'active-iq'; delete s.upgrades.raisedToFix; } (s.risks || []).forEach(r => { if (r.aiqRecommendation !== undefined) { r.recommendation = r.aiqRecommendation; delete r.aiqRecommendation; } }); });
  _advResVersion++; try { _applyAdvisoryApplicability(ons); } catch (e) {}
  const out = [];
  const custs = [...new Set(state.systems.map(s => s.customerName))].filter(Boolean);
  for (const c of custs) {
    const sy = state.systems.filter(s => s.customerName === c);
    const old = sy.filter(s => _platformFamily(s) === 'ontap' && /^9\.(\d|1[0-2])\./.test(String(s.ontapVersion || s.osVersion || '')) ).length;
    for (const kind of ['summary', 'exec', 'ops', 'security', 'capacity', 'progress']) {
      let spec; try { spec = deckSpec(kind, sy, 'Customer_' + c); } catch (e) { out.push({ c: '#', kind, err: String(e) }); continue; }
      const txt = JSON.stringify(spec);
      const lint = deckLint(spec);
      out.push({ idx: custs.indexOf(c), kind, old, n919: (txt.match(/9\.19\.1P3/g) || []).length, unsupported: /out of support|unsupported/i.test(txt), lint: lint.length, titles919: spec.slides.filter(s => /9\.19\.1P3/.test(JSON.stringify(s))).map(s => (s.rows || []).filter(r => /9\.19\.1P3/.test(JSON.stringify(r))).slice(0, 2).map(r => r.cells.join(' | ')).join(' // ')).slice(0, 3) });
    }
  }
  return out;
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context(viewport={'width': 1400, 'height': 1000})
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000); pg.wait_for_timeout(15000)
        res = pg.evaluate(JS); b.close()
finally:
    devlib.stop_server()
bad = [r for r in res if r.get('err') or r.get('n919') or r.get('lint') or (r.get('old') and not r.get('unsupported') and r['kind'] in ('summary', 'exec', 'ops'))]
print('deck builds', len(res), 'with a problem', len(bad))
for r in bad[:40]: print(r)
