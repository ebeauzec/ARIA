"""Real-data release check: every deliverable and Action Planner tab of one customer is generated as Word, and each file is scanned for the ONTAP releases it names.
It lists, per file, the releases named for the line given (default 9.15.1) and every sentence that tells the reader to upgrade to the release given as "stray"
(default 9.16.1P9: a release that fixes one finding only and must not be the plan target of a 9.15.1 system).

    python tools/dev/relcheck2.py "<part of a customer name>" [line] [stray release] [out_dir]
"""
import base64
import io
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
import docscan
from playwright.sync_api import sync_playwright

cust = sys.argv[1]
line = sys.argv[2] if len(sys.argv) > 2 else '9.15.1'
stray = sys.argv[3] if len(sys.argv) > 3 else '9.16.1P9'
out = sys.argv[4] if len(sys.argv) > 4 else ''
devlib.start_server()
bad = 0
try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={'width': 1400, 'height': 1000})
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        pg = ctx.new_page()
        pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000)
        pg.wait_for_timeout(8000)
        pg.evaluate("(()=>{const m=document.getElementById('whatsNewModal'); if(m) m.remove();})()")
        print(pg.evaluate(docscan.SETUP, cust))
        pg.evaluate("() => { try { generateActionPlan(); } catch (e) { window.__genErr = String(e); } }")
        pg.wait_for_timeout(4000)
        steps = [(f"downloadDeliverable('{t}')", t) for t in docscan.DELIVERABLES] + [(f'downloadPlanSectionWord({i})', f'tab {i}') for i in range(0, 32)]
        rx = re.compile(r'\b' + re.escape(line) + r'P\d+(?:HF\d+)?\b')
        for code, label in steps:
            res = pg.evaluate(docscan.STEP, [code, 'docx'])
            if 'err' in res:
                continue
            for f in res['out']:
                if not f['name'].lower().endswith('.docx'):
                    continue
                raw = base64.b64decode(f['b64'])
                xml = zipfile.ZipFile(io.BytesIO(raw)).read('word/document.xml').decode('utf-8', 'ignore')
                txt = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', xml))
                rels = {}
                for m in rx.finditer(txt):
                    rels[m.group(0)] = rels.get(m.group(0), 0) + 1
                hits = [txt[max(0, m.start() - 70):m.end() + 40] for m in re.finditer(r'(?i)(upgrade|update|move|target|plan)[^.]{0,60}' + re.escape(stray), txt)]
                if hits:
                    bad += 1
                print(('STRAY ' if hits else 'ok    ') + f"{label:30s} {f['name'][:40]:40s} {rels}")
                for h in hits[:3]:
                    print('        ...' + h)
                if out:
                    os.makedirs(out, exist_ok=True)
                    open(os.path.join(out, re.sub(r'[^A-Za-z0-9._-]+', '_', f['name'])), 'wb').write(raw)
        b.close()
finally:
    devlib.stop_server()
print('files that tell the reader to move to', stray, ':', bad)
sys.exit(1 if bad else 0)
