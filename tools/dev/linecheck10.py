"""Live cache: findings whose plan names more than one upgrade release (impact line, group key, steps, options). One cluster, one release.
    python tools/dev/linecheck10.py      (counts and a few examples without names)"""
import json, os, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = r"""async () => {
  try { await _ensureDataPlaybooks(); } catch (e) {}
  const rel = t => String(t || '').match(/9\.\d+\.\d+(?:P\d+)?(?:HF\d+)?/g) || [];
  const out = []; let n = 0;
  state.systems.filter(s => _platformFamily(s) === 'ontap').forEach(s => {
    const cur = rel(s.ontapVersion || s.osVersion)[0]; if (!cur) return;
    (s.risks || []).forEach(r => {
      const p = r.remediationPlan || {}; if (!p.groupKey || !/^ONTAP upgrade to /.test(p.groupKey)) return; n++;
      const gk = rel(p.groupKey)[0]; if (!gk) return;
      const where = { impact: p.impact, steps: (p.fullSteps || p.steps || []).join(' '), options: (p.options || []).join(' ') };
      for (const [k, t] of Object.entries(where)) { const bad = rel(t).filter(v => v !== gk && v !== cur && /^9\.\d+\.\d+P/.test(v) && v.split('P')[0] === gk.split('P')[0]); if (bad.length) out.push({ pbid: p.playbookId, ser: (() => { try { const q = _dataPlaybook(r, Object.assign({}, s, { clusterName: s.clusterName || s.systemName })); return q && q.impact; } catch (e) { return 'err ' + e; } })(), k, gk, bad: [...new Set(bad)].join(','), rec: String(r.recommendation || '').slice(0, 90), impact: String(p.impact || '').slice(0, 100) }); }
    });
  });
  return { n, out };
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 0', timeout=180000); pg.wait_for_timeout(25000)
        res = pg.evaluate(JS); b.close()
finally:
    devlib.stop_server()
print('upgrade procedures:', res['n'], 'with a second release on the same line:', len(res['out']), dict(collections.Counter(o['k'] for o in res['out'])))
for o in res['out'][:6]: print(o)
sys.exit(1 if res['out'] else 0)
