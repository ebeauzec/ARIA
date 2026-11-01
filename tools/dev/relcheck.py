"""One release per system in every document: a system with a published fix (a security advisory), the plan's target on the same line higher than that fix
(Active IQ's hot-fix release), and every deliverable and Action Planner tab generated as text. Reports each file that names a fix release of the line
(9.x.y P..) that differs from the others, so a heading and a procedure option can never name two releases for one upgrade.

    python tools/dev/relcheck.py "<part of a customer name>" [out_dir]
"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib, docscan
from playwright.sync_api import sync_playwright
cust = sys.argv[1]; out = sys.argv[2] if len(sys.argv) > 2 else ''
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
rec = json.load(open(os.path.join(root, 'data', 'advisory_resolutions.json'), encoding='utf-8'))['ntap-20260501-0005']
SCEN = """(r) => {
  ADVISORY_RES['ntap-20260501-0005'] = r; _advResVersion++;
  const name = window.__custName;
  const s = state.systems.find(x => x.customerName === name && _platformFamily(x) === 'ontap');
  if (!s) return { err: 'no ONTAP system' };
  s.ontapVersion = '9.17.1P9'; s.osVersion = '9.17.1P9'; s.upgrades = Object.assign({}, s.upgrades || {}, { targetVersion: '9.17.1P11HF1', aiqTarget: '9.17.1P11HF1' });
  s.risks = [{ id: 'x1', severity: 'high', category: 'Security', description: 'CVE-2026-42511 FreeBSD Vulnerability in NetApp Products (CVSS 7.3)', recommendation: 'Upgrade to ONTAP 9.17.1P11HF1', advisoryId: 'ntap-20260501-0005', advisoryUrl: 'https://security.netapp.com/advisory/ntap-20260501-0005/', cveDetails: [{ id: 'CVE-2026-42511' }], systemName: s.systemName, serialNumber: s.serialNumber }].concat(s.risks || []);
  try { _raiseTargetsToFixes(state.systems); _alignRecommendationLines(state.systems); } catch (e) {}
  return { sys: s.systemName, fix: (_sysFixTarget(s) || {}).vtext, head: (_sysHeadTarget(s) || {}).vtext };
}"""
devlib.start_server()
bad = 0
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context(viewport={'width': 1400, 'height': 1000})
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000); pg.wait_for_timeout(8000)
        pg.evaluate("(()=>{const m=document.getElementById('whatsNewModal'); if(m) m.remove();})()")
        r = pg.evaluate(docscan.SETUP, cust); print(r)
        pg.evaluate("n => { window.__custName = n; }", r['name'])
        print(pg.evaluate(SCEN, rec))
        pg.evaluate("() => { try { generateActionPlan(); } catch (e) { window.__genErr = String(e); } }"); pg.wait_for_timeout(4000)
        steps = [(f"downloadDeliverable('{t}')", t) for t in docscan.DELIVERABLES] + [(f'downloadPlanSectionWord({i})', f'tab {i}') for i in range(0, 32)]
        import base64, io, zipfile
        for code, label in steps:
            res = pg.evaluate(docscan.STEP, [code, 'docx'])
            if 'err' in res: continue
            for f in res['out']:
                raw = base64.b64decode(f['b64'])
                if not f['name'].lower().endswith('.docx'): continue
                xml = zipfile.ZipFile(io.BytesIO(raw)).read('word/document.xml').decode('utf-8', 'ignore')
                txt = re.sub(r'<[^>]+>', ' ', xml)
                rels = {}
                for m in re.finditer(r'\b9\.17\.1P\d+(?:HF\d+)?\b', txt): rels[m.group(0)] = rels.get(m.group(0), 0) + 1
                flag = len([k for k in rels if k != '9.17.1P9']) > 1
                if flag: bad += 1
                print(('DIFF ' if flag else 'ok   ') + f"{label:34s} {f['name'][:44]:44s} {rels}")
                if out:
                    os.makedirs(out, exist_ok=True); open(os.path.join(out, re.sub(r'[^A-Za-z0-9._-]+', '_', f['name'])), 'wb').write(raw)
        b.close()
finally:
    devlib.stop_server()
print('files naming more than one release of the line:', bad)
sys.exit(1 if bad else 0)
