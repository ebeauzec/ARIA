"""Build data/advisory_seed.json: the fix lists of every NetApp security advisory, from the advisory feed as kept in the documentation mirror.

    python tools/advisory_seed.py            build from the mirror (no network)
    python tools/advisory_seed.py --check    build and print a summary only

ARIA fetches an advisory from NetApp the first time a finding names it and keeps the result (data/advisory_resolutions.json). A system with no route to NetApp
(a dark site) never gets that fetch. This file holds the same compact record for every advisory the feed lists, so the server can answer from it when the live fetch is
not possible; when the live fetch works, the live record replaces it. Records here carry no download links and no per-product instruction text (the mirror does not keep them);
the fixed releases, the 'no fix planned' flags, the affected and unaffected lists, the severity, score and dates are the feed's.
"""
import json
import os
import re
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import docs_mirror as dm  # noqa: E402
import advisory_crosscheck as ac  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..'))
OUT = 'advisory_seed.json'
HEADS = ('Summary', 'Impact', 'Affected products', 'Fixes', 'Workarounds', 'Under investigation', 'Products not affected', 'Revision history')
_SPLIT = re.compile(r'\n\n(%s)\n' % '|'.join(re.escape(h) for h in HEADS))


def sections(text):
    """{heading: body} of a mirrored advisory, plus '' for the lines above the first heading."""
    parts = _SPLIT.split('\n\n' + (text or '').replace('\r', '') + '\n')
    out = {'': parts[0].strip()}
    for i in range(1, len(parts) - 1, 2):
        out[parts[i]] = parts[i + 1].strip()
    return out


def _lines(s):
    return [x.strip() for x in (s or '').split('\n') if x.strip()]


def compact(aid, text, rec):
    """The record the server keeps for an advisory (the shape of server._adv_compact), from the mirrored text."""
    sec = sections(text)
    head = sec.get('', '')
    hl = head.split('\n')
    title = hl[0].strip() if hl else aid
    score = sev = None
    m = re.search(r'^Severity: (.+)$', head, re.M)
    if m:
        first = m.group(1).split(',')[0]
        mm = re.search(r'\b(Low|Medium|High|Critical)\s+([\d.]+)\s*$', first.strip())
        if mm:
            sev, score = mm.group(1).lower(), float(mm.group(2))
    pub = (re.search(r'^Published: (\d{4}-\d\d-\d\d)', head, re.M) or [None, ''])[1]
    cves = [c.strip() for c in ((re.search(r'^CVE: (.+)$', head, re.M) or [None, ''])[1]).split(',') if c.strip()] or list(rec.get('cve') or [])
    fixes = []
    for prod, v in ac.mirror_fixes('\nFixes\n' + sec.get('Fixes', '') + '\n').items():
        fixes.append({'product': prod, 'versions': [] if v in ('wontfix', '') else v.split(','), 'links': [], 'wontfix': v == 'wontfix', 'instructions': '', 'eos': ''})
    return {'id': aid, 'cve': cves, 'title': title, 'score': score, 'severity': sev or (rec.get('severity') or [''])[0],
            'modified': str(rec.get('modified') or '')[:10], 'published': pub or str(rec.get('published') or '')[:10],
            'workaround': sec.get('Workarounds', ''), 'fixes': fixes, 'affected': _lines(sec.get('Affected products')),
            'unaffected': _lines(sec.get('Products not affected')), 'investigating': _lines(sec.get('Under investigation')),
            'fetched': dm._now()[:19], 'seed': True}


def build(base_dir=ROOT):
    con = dm.connect(base_dir)
    try:
        rows = con.execute("select url, body, struct from pages where section = 'advisory' and status = 'ok' and body is not null").fetchall()
    finally:
        con.close()
    out = {}
    for url, body, st in rows:
        aid = url.rstrip('/').rsplit('/', 1)[-1].lower()
        rec = json.loads(zlib.decompress(st)) if st else {}
        out[aid] = compact(aid, zlib.decompress(body).decode('utf-8'), rec)
    return {'_comment': 'Fix lists of the NetApp security advisories from the advisory feed (public). Used only when the live fetch is not possible; a live record replaces it.',
            '_lastUpdated': dm._now()[:10], 'advisories': dict(sorted(out.items()))}


def main(argv=None):
    a = list(argv if argv is not None else sys.argv[1:])
    t = build(ROOT)
    adv = t['advisories']
    withfix = sum(1 for r in adv.values() if any(f['versions'] for f in r['fixes']))
    wont = sum(1 for r in adv.values() if any(f['wontfix'] for f in r['fixes']))
    print(f'{len(adv)} advisories; {withfix} list fixed releases, {wont} carry a "no fix planned" product, {sum(1 for r in adv.values() if r["score"] is not None)} have a score')
    if '--check' not in a:
        p = os.path.join(ROOT, 'data', OUT)
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump(t, fh, ensure_ascii=False, separators=(',', ':'))
        print('written data/' + OUT, os.path.getsize(p) // 1024, 'KB')
    return 0


if __name__ == '__main__':
    sys.exit(main())
