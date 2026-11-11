"""Scope check: every deliverable and deck generated for ONE customer must name nothing that belongs only to other customers.
python tools/dev/scopecheck.py "<part of a customer name>" <out dir>     (needs python-docx, python-pptx and Playwright; demo data, never real customers)
Sets the planner scope and the account filter to the customer, generates every Word deliverable and deck, then looks for the customer names, system names,
host names, cluster names and serial numbers of the other customers' systems in the output text. Exit 1 when any is found."""
import base64, io, os, re, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib, docscan
from playwright.sync_api import sync_playwright

cust, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
IDS = """(name) => {
  const mine = new Set(), other = new Set();
  const add = (set, v) => { v = String(v || '').trim(); if (v.length >= 5) set.add(v); };
  state.systems.forEach(s => {
    const set = s.customerName === name ? mine : other;
    [s.customerName, s.systemName, s.hostName, s.clusterName, s.serialNumber].forEach(v => add(set, v));
  });
  [...mine].forEach(v => other.delete(v));
  return { mine: [...mine], other: [...other] };
}"""
DECKS = ["downloadDeck('summary')", "downloadDeck('exec')", "downloadDeck('ops')", "downloadDeck('security')", "downloadDeck('capacity')", "downloadDeck('progress')"]


def text_of(name, raw):
    if name.lower().endswith('.docx'):
        z = zipfile.ZipFile(io.BytesIO(raw)); x = z.read('word/document.xml').decode('utf-8', 'ignore')
        return re.sub(r'<[^>]+>', ' ', x)
    if name.lower().endswith('.pptx'):
        z = zipfile.ZipFile(io.BytesIO(raw)); t = []
        for n in z.namelist():
            if n.startswith('ppt/') and n.endswith('.xml'):
                t.append(re.sub(r'<[^>]+>', ' ', z.read(n).decode('utf-8', 'ignore')))
        return ' '.join(t)
    return raw.decode('utf-8', 'ignore')


devlib.start_server()
bad = 0
try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={'width': 1400, 'height': 1000})
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page()
        pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=420000); pg.wait_for_timeout(15000)
        pg.evaluate("(()=>{const m=document.getElementById('whatsNewModal'); if(m) m.remove();})()")
        r = pg.evaluate(docscan.SETUP, cust)
        if not os.environ.get('SCOPE_PLANNER_ONLY'):   # SCOPE_PLANNER_ONLY=1: only the Action Planner is pointed at the customer, the account filter stays on all
            pg.evaluate("n => { state.activeFilterType = 'CUSTOMER'; state.activeFilterValue = n; }", r['name'])
        ids = pg.evaluate(IDS, r['name'])
        print('customer:', r['name'], '| own identifiers', len(ids['mine']), '| other customers\' identifiers', len(ids['other']))
        pg.evaluate("() => { try { generateActionPlan(); } catch (e) {} }"); pg.wait_for_timeout(4000)
        steps = [f"downloadDeliverable('{t}')" for t in docscan.DELIVERABLES + ['PROGRESS_REPORT']] + [f'downloadPlanSectionWord({i})' for i in (1, 2, 3, 5, 6, 7, 8, 12, 29, 30)] + DECKS
        others = sorted(ids['other'], key=len, reverse=True)
        for code in steps:
            res = pg.evaluate(docscan.STEP, [code, 'docx'])
            if 'err' in res:
                print(f'{code[:44]:46s} ERROR {res["err"][:80]}'); continue
            for f in res['out']:
                raw = base64.b64decode(f['b64']); name = re.sub(r'[^A-Za-z0-9._-]+', '_', f['name'])
                open(os.path.join(out, name), 'wb').write(raw)
                txt = text_of(name, raw).lower()
                hits = [o for o in others if o.lower() in txt]
                scope_all = 'all_systems' in name.lower() or 'all systems' in txt[:3000]
                print(f'{name[:70]:72s} {"LEAK " + str(len(hits)) + ": " + ", ".join(hits[:6]) if hits else "clean"}{"  [titled All Systems]" if scope_all else ""}')
                bad += bool(hits) or scope_all
        b.close()
finally:
    devlib.stop_server()
sys.exit(1 if bad else 0)
