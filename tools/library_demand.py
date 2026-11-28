"""Library demand: what the fleet runs that the reference library does not cover.

    python tools/library_demand.py          print the report and write data/library_demand.json

The library grows from the fleet instead of from a fixed list of pages. After each harvest the report lists, from the harvested systems (aiq_cache.db) and the reference
files already on the machine (no network, no AI):
  - ONTAP release lines installed in the fleet that have no latest-release row (derived_reference.latestByBranch), and installed releases above that row;
  - SANtricity OS and StorageGRID release lines installed in the fleet that the version catalog does not list;
  - platform models in the fleet with no lifecycle row (the platform check of tools/currency_scan.py holds the full test and is read from its last result).
Each row says how many systems are affected and names where the answer would be found, so the next step (the page finder, the version scraper, a person) starts from
the demand. An empty report means the fleet is fully covered by the library.
"""
import collections
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def _j(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _vt(v):
    m = re.match(r'^(\d+(?:\.\d+){1,3})(?:P(\d+))?(?:HF(\d+))?', str(v or ''))
    if not m:
        return None
    return tuple(int(x) for x in m.group(1).split('.')) + (int(m.group(2) or 0), int(m.group(3) or 0))


def _line(v, depth):
    """The release line of a version text: 9.16.1P16HF1 -> 9.16.1 (depth 3), 11.90R6 -> 11.90 (depth 2); a P number is a patch, not part of the line."""
    m = re.match(r'^\D*(\d+(?:\.\d+)*)', str(v or ''))
    n = m.group(1).split('.')[:depth] if m else []
    return '.'.join(n) if len(n) == depth else ''


def fleet_versions(db_path):
    """{platform: Counter(os_version)} over the harvested systems."""
    out = collections.defaultdict(collections.Counter)
    if not os.path.exists(db_path):
        return out
    con = sqlite3.connect(db_path)
    try:
        for plat, v, n in con.execute("select upper(coalesce(platform,'')), coalesce(os_version,''), count(*) from reporting_systems group by 1,2"):
            if v:
                out[plat][v] += n
    finally:
        con.close()
    return out


def report(base_dir=ROOT):
    data = os.path.join(base_dir, 'data')
    fv = fleet_versions(os.path.join(base_dir, 'aiq_cache.db'))
    derived = _j(os.path.join(data, 'derived_reference.json'))
    cat = _j(os.path.join(data, 'version_catalog.json'))
    rows = []
    latest = derived.get('latestByBranch') or {}
    ont = collections.Counter()
    for p in ('ONTAP', 'CLOUD VOLUMES ONTAP', 'CVO'):
        ont.update(fv.get(p) or {})
    by_line = collections.defaultdict(lambda: {'n': 0, 'top': ''})
    for v, n in ont.items():
        ln = _line(v, 3)
        if not ln:
            continue
        r = by_line[ln]
        r['n'] += n
        if not r['top'] or (_vt(v) or ()) > (_vt(r['top']) or ()):
            r['top'] = v
    for ln, r in sorted(by_line.items()):
        if ln not in latest and latest and (_vt(ln) or ()) >= min((_vt(k) or (99,)) for k in latest):   # a line older than every row is out of support and covered by the lifecycle data
            rows.append({'kind': 'ontap-line-unknown', 'what': f'ONTAP {ln}', 'systems': r['n'], 'where': 'release notes and the version catalog (tools/netapp_docs_versions.py), then derived_reference'})
        elif (_vt(r['top']) or ())[:-1] > (_vt(latest[ln]) or ())[:-1]:   # a hot fix (HF) on the newest patch is not a new patch release
            rows.append({'kind': 'ontap-release-above-reference', 'what': f"ONTAP {r['top']} (reference stops at {latest[ln]})", 'systems': r['n'], 'where': 'ONTAP release notes for that line'})
    def _san(ln):   # SANtricity writes the minor with two digits (11.90); the catalogue also holds the short form (11.9): compare them alike
        a, _, b = ln.partition('.')
        return f'{a}.{b.ljust(2, "0")}' if b else ln

    sg, san = collections.Counter(), collections.Counter()
    for p in ('STORAGEGRID', 'E-SERIES'):
        for v, n in (fv.get(p) or {}).items():
            ln = _line(v, 2)
            if not ln:
                continue
            minor = int(ln.split('.')[1])
            if p == 'E-SERIES' or minor >= 10:   # an appliance controller filed under StorageGRID runs SANtricity (11.90); StorageGRID minors are single digits
                san[_san(ln)] += n
            else:
                sg[ln] += n
    for label, key, c, norm in (('SANtricity OS', 'santricity', san, _san), ('StorageGRID', 'storagegrid', sg, str)):
        known = {norm(_line(x, 2)) for x in (cat.get(key) or [])}
        for ln, n in sorted(c.items()):
            if known and ln not in known and (_vt(ln) or ()) >= min((_vt(k) or (99,)) for k in known):   # older than the catalogue: out of support, covered by the lifecycle data
                rows.append({'kind': key + '-line-unknown', 'what': f'{label} {ln}', 'systems': n, 'where': f'{label} release notes (version catalog)'})
    cs = _j(os.path.join(data, 'currency_scan.json'))
    for i in cs.get('issues') or []:
        if i.get('code') == 'platform-unknown':
            rows.append({'kind': 'platform-unknown', 'what': i.get('text') or i.get('message') or '', 'systems': 0, 'where': 'platform pages (docs.netapp.com ontap-systems), then eoa_database / platform_hardware'})
    rows.sort(key=lambda r: -r['systems'])
    rep = {'at': datetime.now(timezone.utc).isoformat(), 'rows': rows, 'systemsRead': sum(sum(c.values()) for c in fv.values())}
    tmp = os.path.join(data, 'library_demand.json.tmp')
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(rep, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, os.path.join(data, 'library_demand.json'))
    return rep


def summary(rep):
    rows = rep.get('rows') or []
    if not rows:
        return f"Library demand: the fleet ({rep.get('systemsRead', 0)} systems with a release) is fully covered by the reference library."
    return f'Library demand: {len(rows)} thing(s) the fleet runs that the library does not cover: ' + '; '.join(f"{r['what']} ({r['systems']} systems)" for r in rows[:6])


def main(argv=None):
    rep = report()
    print(summary(rep))
    for r in rep['rows']:
        print(f"  {r['kind']}: {r['what']} - {r['systems']} system(s); look in: {r['where']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
