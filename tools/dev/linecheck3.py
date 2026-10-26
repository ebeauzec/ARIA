"""Make every demo ONTAP system look like a live one whose Active IQ recommendation is on a newer line (9.19.1P3), and list every upgrade target the procedures give.  python tools/dev/linecheck3.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = r"""async () => {
  await _ensureDataPlaybooks();
  const line = v => { const m = String(v || '').match(/(9\.\d+)\.\d+/); return m ? m[1] : ''; };
  const out = [];
  const ons = state.systems.filter(s => _platformFamily(s) === 'ontap');
  ons.forEach(s => { s.recommendedOSVersion = '9.19.1P3'; if (s.upgrades) { s.upgrades.aiqTarget = '9.19.1P3'; s.upgrades.targetVersion = '9.19.1P3'; s.upgrades.source = 'active-iq'; delete s.upgrades.raisedToFix; } (s.risks || []).forEach(r => { if (r.aiqRecommendation !== undefined) { r.recommendation = r.aiqRecommendation; delete r.aiqRecommendation; } }); });
  _advResVersion++;
  try { _applyAdvisoryApplicability(ons); } catch (e) { out.push({ err: String(e) }); }
  ons.forEach(s => {
    const cur = line(s.ontapVersion || s.osVersion); if (!cur) return;
    (s.risks || []).forEach(r => {
      let pb = null; try { pb = _remedPlaybook(r, s); } catch (e) {}
      const texts = [pb && pb.groupKey, ...(((r.remediationPlan || {}).steps) || []).filter(t => /upgrade|cluster image/i.test(t)), r.recommendation];
      texts.forEach(t => (String(t || '').match(/9\.\d+\.\d+(?:P\d+)?/g) || []).forEach(v => { if (line(v) !== cur && /9\.19/.test(v)) out.push({ sys: s.systemName, cur: s.ontapVersion || s.osVersion, v, text: String(t).slice(0, 150) }); }));
    });
  });
  return out;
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
print('9.19 references off the system line:', len(res))
seen = set()
for r in res:
    k = (r.get('text') or r.get('err'), r.get('cur'))
    if k in seen: continue
    seen.add(k); print(r)
    if len(seen) > 25: break
