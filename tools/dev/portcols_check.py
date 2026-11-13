"""Port role and link partner columns of the Cabling tab: python tools/dev/portcols_check.py (real harvest of this machine: counts and the role text only). Fails if a system with ports has no portRows, or a SAS port with a shelf path shows no partner."""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright
JS = """() => {
  const out = { systems: 0, rows: 0, withRole: 0, withPartner: 0, sasNoPartner: 0, sample: [] };
  state.systems.filter(s => s.cabling && (s.cabling.ports || []).length).forEach(s => {
    const an = _cabAnalyse(s, _cabPartner(s, state.systems), _cabClusterSize(s, state.systems)); if (!an) return;
    out.systems++;
    an.portRows.forEach((r, i) => { out.rows++; if (r.role) out.withRole++; if (r.partner) out.withPartner++;
      const p = an.ports[i], reach = an.shelves.some(sh => Object.values(sh.reach).some(x => [...x.adapters].some(a => String(a).toLowerCase() === String(p.n).toLowerCase())));
      if (reach && !r.partner) out.sasNoPartner++; if (out.sample.length < 8 && (r.role || r.partner)) out.sample.push([p.n, p.proto, r.role, r.partner ? '(partner shown)' : '']); });
  });
  return out;
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context(viewport={'width': 1500, 'height': 1000})
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 100', timeout=420000); pg.wait_for_timeout(8000)
        r = pg.evaluate(JS); print(json.dumps(r, indent=1)); b.close()
finally:
    devlib.stop_server()
sys.exit(1 if (not r['rows'] or r['sasNoPartner']) else 0)
