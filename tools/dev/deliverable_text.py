"""Write the text form of one deliverable for one customer, to look at its structure.
    python tools/dev/deliverable_text.py "<part of a customer name>" RISK_REMEDIATION_BRIEF out.txt   (demo data; add WORDCHECK_DIRECT=1 for direct-only mode)
"""
import base64, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib, docscan
from playwright.sync_api import sync_playwright
cust, kind, out = sys.argv[1], sys.argv[2], sys.argv[3]
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context(viewport={'width': 1400, 'height': 1000})
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page(); pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000); pg.wait_for_timeout(15000)
        pg.evaluate("(()=>{const m=document.getElementById('whatsNewModal'); if(m) m.remove();})()")
        r = pg.evaluate(docscan.SETUP, cust); print(r)
        pg.evaluate("() => { try { generateActionPlan(); } catch (e) {} }"); pg.wait_for_timeout(4000)
        res = pg.evaluate(docscan.STEP, ["downloadDeliverable('%s')" % kind, 'txt'])
        for f in res.get('out', []):
            open(out, 'wb').write(base64.b64decode(f['b64'])); print('wrote', f['name'])
        b.close()
finally:
    devlib.stop_server()
