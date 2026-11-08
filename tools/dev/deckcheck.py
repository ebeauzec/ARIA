"""Build the monthly decks for one customer through the browser code, lint the specs, save the .pptx files and (on Windows with PowerPoint) export every slide to a PNG.
    python tools/dev/deckcheck.py "<part of a customer name>" <out dir> [png]   (WORDCHECK_DIRECT=1: direct-only mode)
Real customer names must not appear in this repository, so the customer is an argument.
"""
import base64, os, sys, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib, docscan
from playwright.sync_api import sync_playwright
cust, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
SEED = """() => {
  const nagp = state.systems.filter(s => s.customerName === window.__custName && s.nagpId)[0];
  if (!nagp) return { seeded: false };
  const sys = state.systems.filter(s => s.nagpId === nagp.nagpId);
  const tmpl = SUCCESS_PLAN_TEMPLATES.find(t => { try { const r = t.evaluate(sys); return r && (r.affectedSystems||[]).filter(a=>a.serial).length >= 3; } catch(e){ return false; } });
  if (!tmpl) return { seeded: false, why: 'no template' };
  const r = tmpl.evaluate(sys); const serials = [...new Set(r.affectedSystems.map(a => a.serial).filter(Boolean))];
  const model = _spComposePlan(Object.assign({ nagpId: nagp.nagpId, nagpName: 'Demo', templateKey: tmpl.key, title: tmpl.title, stage: tmpl.stage, metrics: tmpl.metrics }, r));
  const pushed = { opts: {}, milestones: model.milestones.map(m => ({ id: 'm' + m.key, actions: m.actions.map(a => ({ name: a.name, id: 'a' + a.name.length })) })), failed: [] };
  const spec = _spSpecRecord(model, pushed); spec.tracking = _spInitialTracking(r); spec.milestones[1].due = '2026-10-01'; spec.milestones[1].actions[0].dueDay = '2026-10-05';
  state.tamSuccessPlans = [{ id: 'p-test', name: model.name, status: 'ACTIVE', health: 'YELLOW', lifecycleStage: model.stage, nagpId: nagp.nagpId, tamNotes: '[template:' + tmpl.key + ']' }];
  state.planProgress = [{ planId: 'p-test', nagpId: nagp.nagpId, templateKey: tmpl.key, metricLabel: r.metricLabel, baselineValue: r.metricValue, targetDirection: r.targetDirection, createdAt: '2026-09-18T00:00:00Z', baselineSerials: serials, spec }];
  const v = sys.find(s => serials.includes(s.serialNumber)); v.risks = []; v.isARPEnabled = true;
  const tr = _spTrackPlan(state.tamSuccessPlans[0], state.planProgress[0]); spec.tracking = tr.tracking;
  return { seeded: true, plan: model.name, systems: serials.length };
}"""
BUILD = """async ([kind]) => {
  const sc = { systems: state.systems.filter(s => s.customerName === window.__custName), title: 'Customer_' + window.__custName };
  const spec = deckSpec(kind, sc.systems, sc.title);
  const problems = deckLint(spec);
  const blob = await deckBlob(spec);
  const b64 = await new Promise(r => { const fr = new FileReader(); fr.onload = () => r(String(fr.result).split(',')[1]); fr.readAsDataURL(blob); });
  return { slides: spec.slides.map(s => s.type + ': ' + s.title), problems, b64 };
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={'width': 1400, 'height': 1000})
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')%s}catch(e){}" % (devlib.version(), '' if os.environ.get('WORDCHECK_REAL') else ";localStorage.setItem('aiq_mock_mode','true')"))
        pg = ctx.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=420000); pg.wait_for_timeout(15000)
        pg.evaluate("(()=>{const m=document.getElementById('whatsNewModal'); if(m) m.remove();})()")
        if os.environ.get('WORDCHECK_MIXED'):   # Active IQ systems plus the directly read ones of the same customer (the product never merges them on its own)
            pg.wait_for_function('window.DirectFleet && DirectFleet.loaded && DirectFleet.systems.length', timeout=60000)
            print('merged', pg.evaluate("(() => { const n = state.systems.length; DirectAdapter.merge(true); return [n, state.systems.length]; })()"))
        if os.environ.get('WORDCHECK_DIRECT'):   # direct-only mode, as in wordcheck.py
            pg.wait_for_function('window.DirectFleet && DirectFleet.loaded && DirectFleet.systems.length', timeout=60000)
            pg.evaluate("(()=>{Object.defineProperty(DirectFleet,'dark',{get:()=>true});DirectAdapter.lastSig='';DirectAdapter.merge();})()")
        r = pg.evaluate(docscan.SETUP, cust); print(r)
        pg.evaluate("n => { window.__custName = n; }", r['name'])
        if os.environ.get('WORDCHECK_REAL'): pg.evaluate("n => { state.activeFilterType = 'CUSTOMER'; state.activeFilterValue = n; }", r['name'])
        if not os.environ.get('WORDCHECK_DIRECT'): print(pg.evaluate(SEED))
        bad = 0
        for kind in ('summary', 'exec', 'ops', 'security', 'capacity', 'progress'):
            res = pg.evaluate(BUILD, [kind])
            print(kind, len(res['slides']) + 1, 'slides'); [print('   ', s) for s in res['slides']]
            for m in res['problems']: print('   LINT', m)
            bad += len(res['problems'])
            open(os.path.join(out, kind + '.pptx'), 'wb').write(base64.b64decode(res['b64']))
        print('page errors:', errs[:3]); print('lint problems:', bad)
finally:
    devlib.stop_server()
if len(sys.argv) > 3 and os.name == 'nt':
    ps = os.path.join(out, 'export.ps1')
    open(ps, 'w').write("$o=New-Object -ComObject PowerPoint.Application; Get-ChildItem '%s' -Filter *.pptx | ForEach-Object { $pr=$o.Presentations.Open($_.FullName,$true,$false,$false); $pr.Export(($_.FullName -replace '\\.pptx$','_png'),'PNG',1600,900); $pr.Close() }; $o.Quit()" % os.path.abspath(out))
    subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ps])
