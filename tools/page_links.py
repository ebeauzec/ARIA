"""Build data/page_links.json: exact-id links from a finding to the public NetApp page that carries the same id.

    python tools/page_links.py            build from the documentation mirror (no network)
    python tools/page_links.py --check    build and print a summary only

A finding that names a knowledge-base article (CONTAP-399814, CFBMC-10251 ...) or a technical report (TR-4733) gets a pointer to that page. The match is the id itself,
read from the page address or title; nothing is guessed from similar words. The page title (a short fact) is kept so the pointer can say what the page is; NetApp's text is not.
Pages that are not public (status gated) are left out.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import docs_mirror as dm  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..'))
OUT = 'page_links.json'
KB_ID = re.compile(r'^\s*([A-Z]{2,10})[-_ ](\d{2,8})(?!\d)')
CVE_ID = re.compile(r'^\s*(CVE-\d{4}-\d{3,7})(?!\d)', re.I)
TR_ID = re.compile(r'^\s*TR[-\s]?(\d{4})\b', re.I)


def kb_key(title, url):
    """CONTAP-399814 from the title ('CONTAP-399814: ...') or the address (.../CONTAP_399814__...); '' when the page carries no id."""
    for s in (title or '', (url or '').rstrip('/').rsplit('/', 1)[-1].replace('_', '-')):
        c = CVE_ID.match(s)
        if c:
            return c.group(1).upper()      # a CVE article is keyed by the whole id: 'CVE-2026' alone would match every CVE of that year
    m = KB_ID.match(title or '')
    if not m:
        m = KB_ID.match((url or '').rstrip('/').rsplit('/', 1)[-1])
    return f'{m.group(1)}-{m.group(2)}' if m else ''


def tr_key(title):
    m = TR_ID.match(title or '')
    return f'TR-{m.group(1)}' if m else ''


def build(base_dir=ROOT):
    con = dm.connect(base_dir)
    try:
        rows = con.execute("select section, url, title, status from pages where section in ('kb', 'pdf') and status in ('ok', 'summary')").fetchall()
    finally:
        con.close()
    kb, tr = {}, {}
    for sec, url, title, st in rows:
        title = re.sub(r'\s+', ' ', title or '').strip()
        if sec == 'kb':
            k = kb_key(title, url)
            if k and k not in kb:
                kb[k] = {'t': title, 'u': url}
        else:
            k = tr_key(title)
            if k and k not in tr:
                tr[k] = {'t': title, 'u': url}
    return {'_comment': 'Exact-id links: a finding that names one of these ids points to the public NetApp page that carries it. Built from the documentation mirror by tools/page_links.py.',
            '_lastUpdated': dm._now()[:10], 'kb': dict(sorted(kb.items())), 'tr': dict(sorted(tr.items()))}


def main(argv=None):
    a = list(argv if argv is not None else sys.argv[1:])
    t = build(ROOT)
    print(f"{len(t['kb'])} knowledge-base ids, {len(t['tr'])} technical-report ids")
    if '--check' not in a:
        p = os.path.join(ROOT, 'data', OUT)
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump(t, fh, ensure_ascii=False, separators=(',', ':'))
        print('written data/' + OUT, os.path.getsize(p) // 1024, 'KB')
    return 0


if __name__ == '__main__':
    sys.exit(main())
