"""For one system (name on the command line or in ARIA_SYS): the installed release, plan target, fix target and, per finding that leads to an upgrade procedure, the procedure heading and target.
    python tools/dev/linecheck7.py <system name>      (the live cache of this machine; nothing is written)
Used to find where a procedure names a release on another line than the cluster runs."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
NAME = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('ARIA_SYS', '')
JS = """async (name) => {
  try { await _ensureDataPlaybooks(); } catch (e) {}
  const out = [];
  state.systems.filter(s => String(s.systemName || '').toLowerCase().includes(name.toLowerCase())).forEach(s => {
    const o = { sys: s.systemName, ver: s.ontapVersion || s.osVersion, rec: s.recommendedOSVersion, plan: s.upgrades && s.upgrades.targetVersion, cross: s.upgrades && s.upgrades.crossLine, fix: (() => { try { const t = _sysFixTarget(s); return t && t.vtext; } catch (e) { return String(e); } })(), items: [] };
    (s.risks || []).forEach(r => {
      let pb = null; try { pb = _remedPlaybook(r, s); } catch (e) {}
      const gk = r.remediationPlan && r.remediationPlan.groupKey; if (gk && /upgrade to/i.test(gk)) o.groups = Object.assign(o.groups || {}, { [gk]: ((o.groups || {})[gk] || []).concat(String(r.id)) });
      const txt = JSON.stringify(pb || {}) + ' ' + (r.recommendation || '');
      if (/9\.\d+\.\d+P?\d*/.test(txt) && /upgrade/i.test(txt)) o.items.push({ id: r.id, adv: r.advisoryId, desc: String(r.description || '').slice(0, 70), rec: String(r.recommendation || '').slice(0, 140), title: pb && pb.title, tgt: (txt.match(/9\.\d+\.\d+(?:P\d+)?(?:HF\d+)?/g) || []).filter((v, i, a) => a.indexOf(v) === i).join(',') });
    });
    o.imp = (s.risks || []).filter(r => /CVE-2024-53580/.test(r.description || '')).map(r => ({ rec: r.recommendation, impact: r.remediationPlan && r.remediationPlan.impact, gk: r.remediationPlan && r.remediationPlan.groupKey })); o.nrisks = (s.risks || []).length; o.model = s.platform || s.model; o.src = s._direct ? 'direct' : 'active-iq'; o.advs = (s.risks || []).map(r => r.advisoryId).filter(Boolean).slice(0, 8);
    out.push(o);
  });
  return out;
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 0', timeout=180000); pg.wait_for_timeout(20000)
        res = pg.evaluate(JS, NAME); b.close()
finally:
    devlib.stop_server()
for s in res: s.pop('items', None)
print(json.dumps(res, indent=1)[:int(os.environ.get("ARIA_OUT", 6000))])
