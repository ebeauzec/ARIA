"""Regression baseline for the deliverables: capture what AutoTAM generates from its demo data, and compare a later run against it.

    python tools/dev/baseline.py capture <tag>      generate every deliverable and planner section for the demo customers, save them under data/dev/baseline/<tag>
    python tools/dev/baseline.py compare <tag>      generate again and report every document whose text differs from the saved one
    python tools/dev/baseline.py selfcheck <tag>    capture twice and compare, to see which documents are not stable from one run to the next

The demo data (mock mode) is used, so no customer data is involved and the output is the same from run to run. Dates and times are normalised before
comparing. The point: a change that adds a new data source must leave every existing document exactly as it was when that source is not configured.
Used before and after every step of the direct-collection work (see the handoff notes, owner's rule: do not break what is in place).
"""
import base64
import difflib
import io
import json
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib  # noqa: E402
import docscan  # noqa: E402

DEMO_CUSTOMERS = ['Global Bank', 'Harbourview', 'AutoDrive']
OUT = os.path.join(devlib.OUT, 'baseline')

DATE_RX = [
    (re.compile(r'\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?Z?)?\b'), 'DATE'),
    (re.compile(r'\b\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{4}\b'), 'DATE'),
    (re.compile(r'\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]* \d{1,2},? \d{4}\b'), 'DATE'),
    (re.compile(r'\b\d{1,2}/\d{1,2}/\d{4}\b'), 'DATE'),
    (re.compile(r'\b\d{1,2}:\d{2}(?::\d{2})?\s?(?:AM|PM)?\b'), 'TIME'),
    (re.compile(r'\b\d+ days? (?:ago|left|remaining)\b'), 'N days'),
]


def normalise(text):
    for rx, to in DATE_RX:
        text = rx.sub(to, text)
    return text


def docx_text(raw):
    z = zipfile.ZipFile(io.BytesIO(raw))
    xml = z.read('word/document.xml').decode('utf-8', 'ignore') if 'word/document.xml' in z.namelist() else ''
    xml = re.sub(r'</w:p>', '\n', xml)
    return re.sub(r'<[^>]+>', '', xml)


def generate():
    """{customer: {label: text}} for every deliverable and planner section."""
    from playwright.sync_api import sync_playwright
    result = {}
    devlib.start_server()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            ctx = b.new_context(viewport={'width': 1400, 'height': 1000})
            ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true');localStorage.setItem('autotam_direct_demo','off')}catch(e){}" % devlib.version())
            pg = ctx.new_page()
            pg.goto(devlib.URL)
            pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=120000)
            pg.wait_for_timeout(12000)
            pg.evaluate("(()=>{const m=document.getElementById('whatsNewModal'); if(m) m.remove();})()")
            for cust in DEMO_CUSTOMERS:
                r = pg.evaluate(docscan.SETUP, cust)
                if r.get('error'):
                    print('  (no demo customer matches', cust + ')')
                    continue
                pg.wait_for_timeout(3000)
                docs = {}
                for code, fmt, label in docscan.STEPS:
                    res = pg.evaluate(docscan.STEP, [code, fmt])
                    if 'err' in res:
                        docs[label] = 'ERROR ' + res['err'][:200]
                        continue
                    for i, f in enumerate(res['out']):
                        raw = base64.b64decode(f['b64'])
                        txt = docx_text(raw) if f['name'].lower().endswith('.docx') else raw.decode('utf-8', 'ignore')
                        docs[label + (f' #{i}' if i else '')] = normalise(txt)
                result[cust] = docs
                print(f'  {cust}: {len(docs)} documents')
            b.close()
    finally:
        devlib.stop_server()
    return result


def save(tag, result):
    d = os.path.join(OUT, tag)
    os.makedirs(d, exist_ok=True)
    for cust, docs in result.items():
        slug = re.sub(r'[^A-Za-z0-9]+', '_', cust)
        with open(os.path.join(d, slug + '.json'), 'w', encoding='utf-8') as fh:
            json.dump(docs, fh, ensure_ascii=False)


def load(tag):
    d = os.path.join(OUT, tag)
    out = {}
    for cust in DEMO_CUSTOMERS:
        p = os.path.join(d, re.sub(r'[^A-Za-z0-9]+', '_', cust) + '.json')
        if os.path.isfile(p):
            with open(p, encoding='utf-8') as fh:
                out[cust] = json.load(fh)
    return out


def compare(old, new, show=6, loose=False):
    """loose: ignore runs of spaces and table rules, for a change that can only move column padding (such as a renamed product)."""
    norm = (lambda t: re.sub(r'[ 	─]+', ' ', t)) if loose else (lambda t: t)
    changed = 0
    for cust in sorted(set(old) | set(new)):
        a, b = old.get(cust, {}), new.get(cust, {})
        for label in sorted(set(a) | set(b)):
            if (norm(a[label]) == norm(b[label])) if (label in a and label in b) else (a.get(label) == b.get(label)):
                continue
            changed += 1
            print(f'DIFFERENT  {cust} / {label}' + ('  (missing now)' if label not in b else '  (new)' if label not in a else ''))
            if label in a and label in b:
                diff = [l for l in difflib.unified_diff(a[label].split('\n'), b[label].split('\n'), lineterm='', n=0) if not l.startswith(('---', '+++', '@@'))]
                for l in diff[:show]:
                    print('     ', l[:160])
                if len(diff) > show:
                    print(f'      ... {len(diff) - show} more changed lines')
    return changed


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ('capture', 'compare', 'selfcheck'):
        sys.exit(__doc__)
    cmd, tag = sys.argv[1], sys.argv[2]
    if cmd == 'capture':
        save(tag, generate())
        print('saved to', os.path.join(OUT, tag))
    elif cmd == 'compare':
        old = load(tag)
        if not old:
            sys.exit('no baseline named ' + tag)
        n = compare(old, generate(), loose=len(sys.argv) > 3 and sys.argv[3] == 'loose')
        print('RESULT: ' + ('identical to the baseline' if not n else f'{n} document(s) differ'))
        sys.exit(1 if n else 0)
    else:
        save(tag, generate())
        n = compare(load(tag), generate())
        print('RESULT: ' + ('stable between runs' if not n else f'{n} document(s) differ between two runs: not stable'))


if __name__ == '__main__':
    main()
