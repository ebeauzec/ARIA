"""Compare the fixed releases ARIA holds for each security advisory with the advisory as the mirror read it from NetApp's advisory feed.

    python tools/advisory_crosscheck.py          print the differences and write data/advisory_crosscheck.json
    python tools/advisory_crosscheck.py --stale  also list the advisory ids whose cached copy is older than the feed's (the server re-reads these on next use)

ARIA caches an advisory (data/advisory_resolutions.json) when a finding first refers to it. NetApp revises advisories afterwards (a fix added for another
release line, a product moved to 'no fix planned'). A fix floor taken from an old copy can then be wrong. This compares, per advisory and product, the set
of fixed releases and the 'no fix planned' flag, and the revision date. It changes nothing; the difference list is what to refresh."""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import docs_mirror as dm  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..'))


def mirror_fixes(text):
    """{product: 'wontfix' | 'rel1,rel2'} from the Fixes block of a mirrored advisory."""
    out = {}
    if '\nFixes\n' not in text:
        return out
    block = re.split(r'\n(?:Workarounds|Under investigation|Products not affected|Revision history)\n', text.split('\nFixes\n', 1)[1])[0]
    for line in block.replace('\r', '').split('\n'):
        m = re.match(r'(.+?): (no fix planned|see the advisory|\d[\w.-]*(?:, \d[\w.-]*)*)(?:\. .*)?$', line)
        if m and not re.match(r'(?i)first fixed|fixed in|note|see ', m.group(1)):      # a line of an instruction text, not a product
            v = m.group(2)
            out[m.group(1).strip()] = 'wontfix' if v == 'no fix planned' else ('' if v.startswith('see the advisory') else v.replace(', ', ','))
    return out


def cached_fixes(rec):
    out = {}
    for f in rec.get('fixes') or []:
        out[str(f.get('product') or '').strip()] = 'wontfix' if f.get('wontfix') else ','.join(f.get('versions') or [])
    return out


def compare(cached, mirrored_text, mirrored_rec):
    """List of differences between one cached advisory and its mirrored copy."""
    a, b = cached_fixes(cached), mirror_fixes(mirrored_text)
    diff = []
    for p in sorted(set(a) | set(b)):
        if a.get(p) != b.get(p):
            diff.append({'product': p, 'cached': a.get(p), 'feed': b.get(p)})
    return diff


def run(base_dir=ROOT):
    path = os.path.join(base_dir, 'data', 'advisory_resolutions.json')
    cache = json.load(open(path, encoding='utf-8')) if os.path.exists(path) else {}
    con = dm.connect(base_dir)
    try:
        rows = con.execute("select url, struct from pages where section = 'advisory' and status = 'ok'").fetchall()
    finally:
        con.close()
    rep = {'at': dm._now(), 'cached': len(cache), 'mirrored': len(rows), 'compared': 0, 'same': 0, 'differ': [], 'older': []}
    for url, st in rows:
        aid = url.rstrip('/').rsplit('/', 1)[-1].lower()
        if aid not in cache:
            continue
        text = dm.text_of(base_dir, url) or ''
        import zlib
        mrec = json.loads(zlib.decompress(st)) if st else {}
        rep['compared'] += 1
        d = compare(cache[aid], text, mrec)
        if str(mrec.get('modified') or '')[:10] > str(cache[aid].get('modified') or '')[:10]:
            rep['older'].append(aid)
        if d:
            rep['differ'].append({'id': aid, 'differences': d})
        else:
            rep['same'] += 1
    with open(os.path.join(base_dir, 'data', 'advisory_crosscheck.json'), 'w', encoding='utf-8') as fh:
        json.dump(rep, fh, indent=1)
    return rep


def main(argv=None):
    a = list(argv if argv is not None else sys.argv[1:])
    rep = run(ROOT)
    print(f"Advisories: {rep['cached']} cached by ARIA, {rep['mirrored']} mirrored, {rep['compared']} compared: {rep['same']} the same, {len(rep['differ'])} differ, {len(rep['older'])} revised since ARIA cached them")
    for d in rep['differ'][:25]:
        print(' ', d['id'])
        for x in d['differences'][:4]:
            print(f"      {x['product']}: cached {x['cached']!r}, feed {x['feed']!r}")
    if '--stale' in a:
        print('Revised since cached:', ', '.join(rep['older']) or 'none')
    return 0


if __name__ == '__main__':
    sys.exit(main())
