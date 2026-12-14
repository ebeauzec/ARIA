"""Active IQ performance report (CSV): import, store and summarise.

The Active IQ reporting section exports a performance report with one row per cluster and hour:
CLUSTER NAME, CUSTOMER NAME, TIME, IOPS OPS/SEC, INS MB/SEC, OUTS MB/SEC (a latency column is read when a report has one).
Active IQ's GraphQL API has no such series, so this file is the only source of throughput.

The columns are found by their names, not their positions. A column that is not recognised is reported back, never guessed.
A time that cannot be read is counted and skipped. Times are kept exactly as the report states them (no time zone is applied).
The store is data/aiq_perf.json (git-ignored with the rest of data/): clusters -> hourly points. Importing again merges by cluster and hour.
"""
import csv
import io
import json
import os
import re
import time
from datetime import datetime

STORE_NAME = 'aiq_perf.json'
MAX_CSV_BYTES = 60_000_000
_TIME_FORMATS = ('%a, %d %b %Y %H:%M:%S', '%d %b %Y %H:%M:%S', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%SZ', '%Y-%m-%dT%H:%M:%S.%fZ')


def _norm(h):
    return re.sub(r'[^A-Z0-9]+', ' ', str(h or '').upper()).strip()


def match_columns(header):
    """{field: index} for cluster, customer, time, iops, inMBs, outMBs, latMs, plus 'unused': names of the columns that were not recognised."""
    found, used = {}, set()
    for i, h in enumerate(header):
        n = _norm(h)
        if not n:
            continue
        field = None
        if 'CLUSTER' in n:
            field = 'cluster'
        elif 'CUSTOMER' in n:
            field = 'customer'
        elif n.startswith('TIME') or n in ('DATE', 'DATE TIME', 'TIMESTAMP') or 'TIMESTAMP' in n:
            field = 'time'
        elif 'LATENCY' in n:
            field = 'latMs'
        elif 'IOPS' in n:
            field = 'iops'
        elif re.search(r'\bINS?\b', n) and 'MB' in n:
            field = 'inMBs'
        elif re.search(r'\bOUTS?\b', n) and 'MB' in n:
            field = 'outMBs'
        if field and field not in found:
            found[field] = i
            used.add(i)
    found['unused'] = [str(header[i]).strip() for i in range(len(header)) if i not in used and str(header[i]).strip()]
    return found


def _num(v):
    s = str(v if v is not None else '').strip().replace(',', '')
    if not s:
        return None
    try:
        x = float(s)
    except ValueError:
        return None
    return x if x == x and abs(x) != float('inf') else None


def parse_time(v):
    s = str(v or '').strip()
    for f in _TIME_FORMATS:
        try:
            return datetime.strptime(s, f).strftime('%Y-%m-%dT%H:%M:%S')
        except ValueError:
            continue
    return None


def parse_csv(text):
    """{'ok', 'points': [{cluster, customer, t, iops, inMBs, outMBs, latMs}], 'columns', 'unused', 'skipped', 'rows'} or {'ok': False, 'error'}."""
    text = (text or '').lstrip('﻿')
    if not text.strip():
        return {'ok': False, 'error': 'The file is empty.'}
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=',;\t')
    except csv.Error:
        dialect = csv.excel
    rd = list(csv.reader(io.StringIO(text), dialect))
    rd = [r for r in rd if any(c.strip() for c in r)]
    if len(rd) < 2:
        return {'ok': False, 'error': 'The file has no data rows.'}
    cols = match_columns(rd[0])
    missing = [k for k in ('cluster', 'time', 'iops') if k not in cols]
    if missing:
        names = {'cluster': 'cluster name', 'time': 'time', 'iops': 'IOPS'}
        return {'ok': False, 'error': 'The report has no ' + ' column, no '.join(names[m] for m in missing) + ' column. Columns found: ' + ', '.join(str(h).strip() for h in rd[0] if str(h).strip()) + '.'}
    pts, skipped = [], 0
    for r in rd[1:]:
        def g(k):
            i = cols.get(k)
            return r[i] if i is not None and i < len(r) else ''
        t, cl, iops = parse_time(g('time')), g('cluster').strip(), _num(g('iops'))
        if not t or not cl or iops is None:
            skipped += 1
            continue
        pts.append({'cluster': cl, 'customer': g('customer').strip(), 't': t, 'iops': iops, 'inMBs': _num(g('inMBs')), 'outMBs': _num(g('outMBs')), 'latMs': _num(g('latMs'))})
    if not pts:
        return {'ok': False, 'error': 'No row could be read: the time must look like "Mon, 07 Dec 2026 02:00:00" or "2026-12-07 02:00:00", and each row needs a cluster name and an IOPS number.'}
    return {'ok': True, 'points': pts, 'columns': {k: rd[0][v] for k, v in cols.items() if k != 'unused'}, 'unused': cols['unused'], 'skipped': skipped, 'rows': len(rd) - 1}


def _path(data_dir):
    return os.path.join(data_dir, STORE_NAME)


def load(data_dir):
    try:
        with open(_path(data_dir), encoding='utf-8') as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) and isinstance(d.get('clusters'), dict) else {'clusters': {}, 'imports': []}
    except (OSError, ValueError):
        return {'clusters': {}, 'imports': []}


def _save(data_dir, store):
    tmp = _path(data_dir) + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(store, fh, separators=(',', ':'))
    os.replace(tmp, _path(data_dir))


def import_csv(data_dir, filename, text, now=None):
    """Parse and merge. Returns the parse result plus what was added."""
    r = parse_csv(text)
    if not r['ok']:
        return r
    store = load(data_dir)
    added, touched = 0, set()
    for p in r['points']:
        key = p['cluster'].lower()
        c = store['clusters'].setdefault(key, {'cluster': p['cluster'], 'customer': p['customer'], 'points': {}})
        if p['customer']:
            c['customer'] = p['customer']
        if p['t'] not in c['points']:
            added += 1
        c['points'][p['t']] = [p['iops'], p['inMBs'], p['outMBs'], p['latMs']]
        touched.add(key)
    store['imports'] = (store.get('imports') or [])[-49:] + [{'file': os.path.basename(str(filename or 'report.csv'))[:120], 'at': now or time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                                                              'rows': r['rows'], 'skipped': r['skipped'], 'clusters': len(touched)}]
    _save(data_dir, store)
    return {'ok': True, 'rows': r['rows'], 'imported': len(r['points']), 'added': added, 'skipped': r['skipped'], 'clusters': len(touched), 'columns': r['columns'], 'unused': r['unused']}


def delete(data_dir, cluster=None):
    store = load(data_dir)
    if cluster is None:
        n = len(store['clusters']); store['clusters'] = {}
    else:
        n = 1 if store['clusters'].pop(str(cluster).lower(), None) is not None else 0
    _save(data_dir, store)
    return n


def _pct(vals, p):
    s = sorted(vals)
    if not s:
        return None
    return s[min(len(s) - 1, max(0, int(-(-p * len(s) // 100)) - 1))]


def summarize(entry):
    """What an engineer reads from one cluster's hourly series. Throughput is the sum of the report's two MB/s columns."""
    pts = sorted(entry['points'].items())
    if not pts:
        return None
    rows = []
    for t, v in pts:
        iops, i, o, lat = v
        tot = (i or 0) + (o or 0) if (i is not None or o is not None) else None
        rows.append((t, iops, i, o, tot, lat))
    ior = [r for r in rows if r[1] is not None]
    peak = max(ior, key=lambda r: r[1])
    totr = [r for r in rows if r[4] is not None]
    tpeak = max(totr, key=lambda r: r[4]) if totr else None
    out = {'cluster': entry['cluster'], 'customer': entry.get('customer') or '', 'hours': len(rows), 'start': rows[0][0], 'end': rows[-1][0],
           'peakIops': {'value': round(peak[1], 1), 'at': peak[0]}, 'avgIops': round(sum(r[1] for r in ior) / len(ior), 1), 'p95Iops': round(_pct([r[1] for r in ior], 95), 1)}
    out['atPeakIops'] = {'inMBs': _r(peak[2]), 'outMBs': _r(peak[3]), 'totalMBs': _r(peak[4]), 'latMs': _r(peak[5])}
    if totr:
        ins, outs = [r[2] for r in rows if r[2] is not None], [r[3] for r in rows if r[3] is not None]
        out['peakInMBs'] = {'value': _r(max(ins)), 'at': max((r for r in rows if r[2] is not None), key=lambda r: r[2])[0]} if ins else None
        out['peakOutMBs'] = {'value': _r(max(outs)), 'at': max((r for r in rows if r[3] is not None), key=lambda r: r[3])[0]} if outs else None
        out['peakTotalMBs'] = {'value': _r(tpeak[4]), 'at': tpeak[0]}
        out['avgInMBs'] = _r(sum(ins) / len(ins)) if ins else None
        out['avgOutMBs'] = _r(sum(outs) / len(outs)) if outs else None
        out['avgTotalMBs'] = _r(sum(r[4] for r in totr) / len(totr))
        out['p95TotalMBs'] = _r(_pct([r[4] for r in totr], 95))
        out['atPeakThroughput'] = {'iops': _r(tpeak[1], 1), 'latMs': _r(tpeak[5])}
        io = [(r[4] * 1024.0 / r[1]) for r in totr if r[1] and r[1] > 0]
        out['avgIoSizeKiB'] = _r(sum(r[4] for r in totr if r[1] and r[1] > 0) * 1024.0 / sum(r[1] for r in totr if r[1] and r[1] > 0)) if io else None
        out['ioSizeAtPeakIopsKiB'] = _r(peak[4] * 1024.0 / peak[1]) if peak[4] is not None and peak[1] else None
    lat = [r for r in rows if r[5] is not None]
    if lat:
        w = [r for r in lat if r[1] and r[1] > 0]
        out['latency'] = {'avgMs': _r(sum(r[5] for r in lat) / len(lat)), 'p95Ms': _r(_pct([r[5] for r in lat], 95)), 'maxMs': _r(max(r[5] for r in lat)), 'maxAt': max(lat, key=lambda r: r[5])[0],
                          'iopsWeightedMs': _r(sum(r[1] * r[5] for r in w) / sum(r[1] for r in w)) if w else None}
    return out


def _r(x, n=2):
    return None if x is None else round(x, n)


def series(entry):
    """Hourly points as rows [time, iops, inMBs, outMBs, latMs], oldest first."""
    return [[t] + v for t, v in sorted(entry['points'].items())]


def overview(data_dir, with_series=False):
    st = load(data_dir)
    out = []
    for c in st['clusters'].values():
        s = summarize(c)
        if s:
            if with_series:
                s['rows'] = series(c)
            out.append(s)
    return {'ok': True, 'clusters': out, 'imports': st.get('imports') or [], 'columns': ['time', 'iops', 'inMBs', 'outMBs', 'latMs']}
