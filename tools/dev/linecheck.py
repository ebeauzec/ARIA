"""Per system: is any upgrade target a procedure or plan gives on another ONTAP release line than the cluster runs?
    python tools/dev/linecheck.py      (demo data; add WORDCHECK_DIRECT=1 for direct-only mode)
Prints, for every ONTAP system, the targets on a different line (plan target, fix target, procedure group target, steps of each finding's plan) and the total.
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright

JS = """async () => {
  try { await _ensureDataPlaybooks(); } catch (e) {}
  const line = v => { const m = String(v || '').match(/(9\\.\\d+)\\.\\d+/); return m ? m[1] : ''; };
  const out = [];
  state.systems.filter(s => _platformFamily(s) === 'ontap').forEach(s => {
    const cur = line(s.ontapVersion || s.osVersion); if (!cur) return;
    const hit = (where, text) => { String(text || '').match(/9\\.\\d+\\.\\d+(?:P\\d+)?/g) && String(text).match(/9\\.\\d+\\.\\d+(?:P\\d+)?/g).forEach(v => { if (line(v) !== cur) out.push({ sys: s.systemName, cur: s.ontapVersion || s.osVersion, where, v, text: String(text).slice(0, 170) }); }); };
    const u = s.upgrades || {};
    if (u.targetVersion && u.targetVersion !== 'Up to Date') hit('plan target' + (u.crossLine ? ' (crossLine)' : ''), u.targetVersion);
    const ft = _sysFixTarget(s); if (ft) hit('fix target', ft.vtext);
    (s.risks || []).forEach(r => {
      let pb = null; try { pb = _remedPlaybook(r, s); } catch (e) {}
      const plan = r.remediationPlan || {};
      if (pb && pb.groupKey) hit('procedure group', pb.groupKey);
      (plan.steps || []).forEach(t => { if (/upgrade|cluster image/i.test(t) && !/optional|suggests|different release line|new release line/i.test(t)) hit('plan step', t); });
    });
  });
  return out;
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context(viewport={'width': 1400, 'height': 1000})
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000); pg.wait_for_timeout(15000)
        if os.environ.get('WORDCHECK_DIRECT'):
            pg.wait_for_function('window.DirectFleet && DirectFleet.loaded && DirectFleet.systems.length', timeout=60000)
            pg.evaluate("(()=>{Object.defineProperty(DirectFleet,'dark',{get:()=>true});DirectAdapter.lastSig='';DirectAdapter.merge();})()")
        res = pg.evaluate(JS)
        b.close()
finally:
    devlib.stop_server()
seen = {}
for r in res:
    seen.setdefault((r['where'], r['sys'], r['cur'], r['v']), r['text'])
print('systems with a target off their line:', len({k[1] for k in seen}), ' entries:', len(seen), ' raw:', len(res))
by = {}
for k in seen: by.setdefault(k[0], []).append(k)
for w, ks in by.items():
    print('==', w, len(ks))
    for k in ks[:8]: print('   ', k[1], k[2], '->', k[3], '|', seen[k][:120])
