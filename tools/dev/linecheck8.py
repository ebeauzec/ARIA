"""Live cache of this machine: every ONTAP release a finding's procedure, recommendation or resolution names as an upgrade target on another release line than the cluster runs.
    python tools/dev/linecheck8.py      (prints counts per place and the first examples; nothing is written; customer names are printed as system numbers only)"""
import json, os, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = """async () => {
  try { await _ensureDataPlaybooks(); } catch (e) {}
  const line = v => { const m = String(v || '').match(/(9\.\d+)\.\d+/); return m ? m[1] : ''; };
  const rel = t => String(t || '').match(/9\.\d+\.\d+(?:P\d+)?(?:HF\d+)?/g) || [];
  const out = []; let n = 0;
  state.systems.filter(s => _platformFamily(s) === 'ontap').forEach((s, si) => {
    const cur = line(s.ontapVersion || s.osVersion); if (!cur) return; n++;
    const tl = (s.upgrades && s.upgrades.crossLine && s.upgrades.targetVersion) ? line(s.upgrades.targetVersion) : '';   // a system whose own line has no fix is moved to its plan's other line: that one is allowed
    const hit = (where, text, ctx) => rel(text).forEach(v => { if (line(v) !== cur && line(v) !== tl) out.push({ si, cur: s.ontapVersion, where, v, ctx: String(ctx || text).slice(0, 160) }); });
    const u = s.upgrades || {};
    if (u.targetVersion && u.targetVersion !== 'Up to Date') hit('plan target', u.targetVersion);
    (s.risks || []).forEach(r => {
      const p = r.remediationPlan || {};
      if (p.groupKey) hit('group key', p.groupKey);
      if (p.impact) hit('plan impact', p.impact);
      (p.options || []).forEach(t => hit('plan option', t));
      (p.fullSteps || p.steps || []).forEach(t => { if (/target release|cluster image|upgrade (?:to|ontap)/i.test(t) && !/different release line|new release line|optional|suggests/i.test(t)) hit('procedure step', t); });
      if (/upgrade to|at least|update to/i.test(r.recommendation || '')) hit('recommendation', r.recommendation);
      try { const x = riskResolution(s, r); if (x && x.minVersion) hit('resolution', x.minVersion); } catch (e) {}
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
c = collections.Counter(o['where'] for o in res['out'])
print('ONTAP systems:', res['n'], 'off-line mentions:', len(res['out']), dict(c))
seen = set()
for o in res['out']:
    k = (o['where'], o['ctx'][:60])
    if k in seen: continue
    seen.add(k)
    if len(seen) <= 14: print(o['where'], '| cluster on', o['cur'], '| names', o['v'], '|', o['ctx'])
sys.exit(1 if res['out'] else 0)
