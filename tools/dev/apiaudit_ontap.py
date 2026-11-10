"""Check every ONTAP REST endpoint and requested field of the direct collectors against NetApp's public REST reference (docs.netapp.com/us-en/ontap-restapi).

    python tools/dev/apiaudit_ontap.py [out.json]

For each endpoint the reference page get-<path>.html is read. A requested field `a.b.c` is accepted when the page lists a query filter or a property for it (or for a
parent of it, which is how `fields=space` works). Private CLI passthrough paths (/api/private/cli/...) are not in the public reference and are listed separately.
Read-only: it only fetches public pages.
"""
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import library_updater as L  # noqa: E402
import direct_extra as dx  # noqa: E402
import direct_ontap as do  # noqa: E402

BASE = 'https://docs.netapp.com/us-en/ontap-restapi/'
_cache = {}


def page(path):
    slug = 'get-' + path.replace('/api/', '').strip('/').replace('/', '-') + '.html'
    if slug in _cache:
        return _cache[slug]
    t, e = L.http_get(BASE + slug)
    if not t:   # older pages carry a trailing dash for collections
        slug2 = slug.replace('.html', '-.html')
        t, e2 = L.http_get(BASE + slug2)
        if t:
            slug = slug2
    txt = html.unescape(re.sub(r'<[^>]+>', ' ', t)) if t else ''
    txt = re.sub(r'\s+', ' ', txt)
    _cache[slug] = (slug, txt, e)
    return _cache[slug]


def known(txt):
    filt = set(re.findall(r'Filter by ([A-Za-z0-9_.]+)', txt))
    keys = set(re.findall(r'"([A-Za-z0-9_]+)"\s*:', txt))
    props = set(re.findall(r'\b([a-z][a-z0-9_-]*) (?:string|integer|boolean|number|array\[[^\]]*\]|[a-z_-]+) ', txt))
    return filt, keys | props


def ok(field, filt, words):
    parts = field.split('.')
    for i in range(len(parts), 0, -1):
        if '.'.join(parts[:i]) in filt:
            return True
    return all(p in words for p in parts)


def main():
    rows = []
    allp = [(k, p, prm) for k, p, prm in do.ENDPOINTS] + [(k, p, prm) for k, p, prm, _kind in dx.ONTAP]
    for key, path, params in allp:
        if '/private/' in path:
            rows.append({'key': key, 'path': path, 'status': 'private-cli', 'bad': []})
            continue
        slug, txt, err = page(path)
        if not txt:
            rows.append({'key': key, 'path': path, 'status': 'PAGE-NOT-FOUND (%s)' % err, 'bad': []})
            continue
        filt, words = known(txt)
        req = [f for f in str(params.get('fields', '')).split(',') if f]
        bad = [f for f in req if not ok(f, filt, words)]
        other = {k: v for k, v in params.items() if k != 'fields' and not k.startswith('_') and k not in ('max_records', 'order_by', 'interval')}
        badq = [k for k in other if k not in filt and k.split('.')[0] not in words]
        rows.append({'key': key, 'path': path, 'page': slug, 'status': 'ok' if not bad and not badq else 'CHECK', 'bad': bad, 'bad_query': badq})
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'data', 'dev', 'apiaudit_ontap.json')
    json.dump(rows, open(out, 'w', encoding='utf-8'), indent=1)
    for r in rows:
        if r['status'] != 'ok':
            print(r['status'].ljust(14), r['path'], r.get('bad'), r.get('bad_query'))
    print(len(rows), 'endpoints,', sum(1 for r in rows if r['status'] == 'ok'), 'ok')


if __name__ == '__main__':
    main()
