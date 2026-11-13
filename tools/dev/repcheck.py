"""Reality check for the cabling views against the real stored harvest (read-only): python tools/dev/repcheck.py
Takes every system of the stored Active IQ harvest, maps its raw risks the way the page does (shortName -> description, systemRiskDetail -> riskDetail), runs the cabling
logic of app.js and reconciles it with the raw data:
  * every system whose raw risks include a cabling or connectivity risk (the rules in app.js _CAB_AIQ_RULES) is in a flagged row, or its cluster sibling shows the same risk;
  * no flagged row exists without such a raw risk;
  * the representation guard _cabConsistency reports nothing.
Prints counts only, no customer data. Exit 1 on any disagreement."""
import json, os, re, sqlite3, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
import test_cabling_representation as T

db = sqlite3.connect('file:' + os.path.join(ROOT, 'aiq_cache.db') + '?mode=ro', uri=True)
rules = re.search(r"const _CAB_AIQ_RULES = \[(.*?)\n\];", open(os.path.join(ROOT, 'app.js'), encoding='utf-8').read(), re.S).group(1)
rx = [re.compile(m.group(1), re.I) for m in re.finditer(r"rx: /(.*?)/i", rules)]
bad, total_sys, raw_flag, shown_flag = [], 0, 0, 0
for (blob,) in db.execute('select result_json from harvest_cache_accounts'):
    systems = json.loads(blob).get('systems') or []
    mapped, raw_by = [], {}
    for s in systems:
        rk = []
        for r in s.get('risks') or []:
            rk.append({'id': r.get('riskId'), 'description': r.get('shortName') or '', 'riskDetail': r.get('systemRiskDetail') or r.get('riskDetail') or '', 'severity': str(r.get('severity') or '').lower(),
                       'guidance': [{'displayName': x.get('displayName')} for x in (r.get('correctiveAction') or []) if isinstance(x, dict)], 'ack': bool(r.get('acknowledgement'))})
        m = {'systemName': s.get('systemName') or s.get('serialNumber'), 'serialNumber': s.get('serialNumber'), 'customerName': s.get('customerName') or '', 'clusterName': s.get('clusterName') or '',
             'haConfigured': bool(s.get('isHAConfigured')), 'haPartner': s.get('haPartner'), 'risks': rk, 'cabling': s.get('cabling'), 'switches': s.get('switches')}
        mapped.append(m)
        n = sum(1 for r in rk if any(x.search(r['description']) for x in rx))
        if n: raw_by[(m['customerName'], m['clusterName'] or m['systemName'])] = raw_by.get((m['customerName'], m['clusterName'] or m['systemName']), 0) + n
    total_sys += len(mapped)
    out = T.run(op='fleet', systems=mapped)
    shown_clusters = {}
    for r in out['rows']:
        if r['issues']: shown_flag += 1
    flagged_names = {r['name'] for r in out['rows'] if r['issues']}
    raw_flag += len(raw_by)
    # reconcile per cluster: a cluster with a raw cabling risk must have a flagged row, and a flagged row must belong to such a cluster
    by_name = {m['systemName']: (m['customerName'], m['clusterName'] or m['systemName']) for m in mapped}
    shown_clusters = {by_name[n] for n in flagged_names if n in by_name}
    for k in raw_by:
        if k not in shown_clusters: bad.append('cluster with an Active IQ cabling risk not shown')
    for k in shown_clusters:
        if k not in raw_by: bad.append('flagged cluster with no Active IQ cabling risk')
    bad += out['problems']
print('systems read: %d | clusters with an Active IQ cabling or connectivity risk: %d | flagged rows: %d | disagreements: %d' % (total_sys, raw_flag, shown_flag, len(bad)))
for b in sorted(set(bad))[:10]: print(' -', re.sub(r'^[^:]+:', 'system:', b))
sys.exit(1 if bad else 0)
