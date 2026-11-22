"""Generate every deliverable and Action Planner section as Word through the browser code, seed one adopted Success Plan, and check that each .docx opens
and has headings.  python tools/dev/wordcheck.py "<part of a customer name>" <out dir> [quick]   (needs python-docx and Playwright; "quick" only checks the Plan Tracking tab).
"""
import base64, io, os, re, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib, docscan, wordlint
from playwright.sync_api import sync_playwright
out = sys.argv[2]; cust = sys.argv[1]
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
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={'width': 1400, 'height': 1000})
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');%s}catch(e){}" % (devlib.version(), '' if os.environ.get('WORDCHECK_REAL') else "localStorage.setItem('aiq_mock_mode','true')"))
        pg = ctx.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=420000); pg.wait_for_timeout(15000)
        pg.evaluate("(()=>{const m=document.getElementById('whatsNewModal'); if(m) m.remove();})()")
        if os.environ.get('WORDCHECK_DIRECT'):   # direct-only mode: Active IQ's systems are replaced by the directly read ones (dark site mode)
            pg.wait_for_function('window.DirectFleet && DirectFleet.loaded && DirectFleet.systems.length', timeout=60000)
            pg.evaluate("(()=>{Object.defineProperty(DirectFleet,'dark',{get:()=>true});DirectAdapter.lastSig='';DirectAdapter.merge();})()")
        r = pg.evaluate(docscan.SETUP, cust); print(r)
        pg.evaluate("n => { window.__custName = n; }", r['name'])
        if os.environ.get('WORDCHECK_REAL'): pg.evaluate("n => { state.activeFilterType = 'CUSTOMER'; state.activeFilterValue = n; }", r['name'])   # the deliverables follow the account filter, not the planner scope
        if not os.environ.get('WORDCHECK_DIRECT'):
            print(pg.evaluate(SEED))
        pg.evaluate("() => { try { generateActionPlan(); } catch (e) { window.__genErr = String(e); } }")
        pg.wait_for_timeout(4000)
        steps = [(f"downloadDeliverable('{t}')", t) for t in docscan.DELIVERABLES + ['PROGRESS_REPORT']] + [(f'downloadPlanSectionWord({i})', f'tab {i}') for i in (1, 2, 3, 5, 6, 7, 8, 12, 29, 30, 32, 36, 37)]
        import docx
        lint_all = []
        if len(sys.argv) > 3:
            steps = []
            print(pg.evaluate("() => { switchPlanTab(30); const s = document.querySelector('.plan-section[data-section-index=\"30\"]'); return s ? s.innerText.slice(0, 1800) : 'NO SECTION'; }"))
            print('tab button', pg.evaluate("() => !!document.querySelector('[data-tab-index=\"30\"]')"))
        for code, label in steps:
            res = pg.evaluate(docscan.STEP, [code, 'docx'])
            if 'err' in res:
                print(f'{label:26s} ERROR {res["err"][:90]}'); continue
            for f in res['out']:
                raw = base64.b64decode(f['b64'])
                name = re.sub(r'[^A-Za-z0-9._-]+', '_', f['name'])
                open(os.path.join(out, name), 'wb').write(raw)
                if not name.lower().endswith('.docx'):
                    print(f'{label:26s} {name[:40]} (not docx, {len(raw)//1024} kB)'); continue
                try:
                    d = docx.Document(io.BytesIO(raw))
                    hs = [p.style.name for p in d.paragraphs if p.style.name.startswith('Heading')]
                    lv = {k: hs.count(k) for k in sorted(set(hs))}
                    xml = zipfile.ZipFile(io.BytesIO(raw)).read('word/document.xml').decode('utf-8', 'ignore')
                    toc = 'TOC' in xml
                    heads = [p.text for p in d.paragraphs if p.style.name.startswith('Heading 1')]
                    texts = [p.text.strip().lower() for p in d.paragraphs]
                    ci = texts.index('document control') if 'document control' in texts else -1
                    stop = min([i for i, p in enumerate(d.paragraphs) if p.style.name.startswith('Heading') or p.style.name == 'TOC Heading'] or [10 ** 6])
                    first = 'no-control' if ci < 0 else ('control-on-title-page' if ci < stop else 'control-in-body')
                    lint_all.extend(wordlint.lint(name, raw))
                    print(f'{label:26s} OK {len(raw)//1024:>5} kB  paragraphs={len(d.paragraphs)} tables={len(d.tables)} headings={lv} toc={toc} {first}')
                except Exception as e:
                    print(f'{label:26s} INVALID {e}')
        print('layout findings:', len(lint_all))
        for f_ in lint_all[:40]:
            print('  ', f_)
        print('page errors', errs[:3])
        b.close()
finally:
    devlib.stop_server()
sys.exit(1 if lint_all else 0)
