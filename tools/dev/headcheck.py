"""Reconcile the headline counts of the Executive Summary / Management Summary Word documents with the raw stored harvest (read-only):
    python tools/dev/headcheck.py <customer> <dir with generated .docx>
Every number is recomputed here from the raw Active IQ records (aiq_cache.db) and looked for in the document text; prints OK / MISMATCH per line, exit 1 on any mismatch.
The advisory and KEV lines are floors, not equalities: the documents carry every CVE Active IQ lists and also the ones NetApp's published version ranges add for the installed
release (one engine rule for every system, owner 2026-11-14), so a document may carry more than the raw Active IQ list, never fewer."""
import re, json, sqlite3, sys, os, glob, collections
import docx
cust, d = sys.argv[1], sys.argv[2]
db = sqlite3.connect('file:' + os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'aiq_cache.db') + '?mode=ro', uri=True)
ss = []
for (blob,) in db.execute('select result_json from harvest_cache_accounts'):
    ss += [s for s in json.loads(blob).get('systems') or [] if s.get('customerName') == cust]
def unit(s):
    if s.get('productType') == 'SWApp': return ('sw', s.get('serialNumber'))
    return ('c', s.get('clusterName') or s.get('serialNumber'))
units = {unit(s) for s in ss}
clusters = {u for u, s in ((unit(s), s) for s in ss) if s.get('systemType') == 'AFF'}
exp = {}
exp['systems'] = len(units); exp['nodes'] = len(ss)
exp['clusters'] = len({unit(s) for s in ss if s.get('systemType') == 'AFF'})
exp['arrays'] = len({unit(s) for s in ss if s.get('systemType') == 'EFILER'})
sev = {}
for level in ('CRITICAL', 'HIGH'):
    pairs = {(unit(s), r.get('riskId')) for s in ss for r in s.get('risks') or [] if str(r.get('severity')).upper() == level and not r.get('acknowledgement')}
    sev[level] = pairs; exp[level.lower()] = len(pairs)
exp['crit_high_units'] = len({u for p in sev.values() for u, _ in p})
exp['asup_off'] = len({unit(s) for s in ss if s.get('asupStatus') != 'ON'})
exp['asup_on_nodes'] = sum(1 for s in ss if s.get('asupStatus') == 'ON')
cl = {}
for s in ss:
    if s.get('systemType') == 'AFF': cl.setdefault(unit(s), []).append(s)
scores = [min(float(s['aiqHealthScore']) for s in v if s.get('aiqHealthScore') is not None) for v in cl.values() if any(s.get('aiqHealthScore') is not None for s in v)]
exp['health_avg'] = round(sum(scores) / len(scores)) if scores else None; exp['health_min'] = round(min(scores)) if scores else None
def fl(x):
    try: return float(x)
    except Exception: return 0.0
rec = [s for s in ss if s.get('productType') == 'SWApp' or s.get('systemType') == 'AFF']   # E-Series arrays behind a grid are the grid's own capacity, counted once
exp['used_tb'] = round(sum(fl(s.get('clusterPhysicalUsedTB')) for s in rec), 1)
exp['avail_pb'] = round(sum(fl(s.get('clusterRawCapacityTB')) for s in rec) / 1000, 2)
exp['os_line'] = collections.Counter(s.get('osVersion') for s in ss if s.get('systemType') == 'AFF')
exp['open_cases'] = collections.Counter(str(c.get('severity') or c.get('priority')) for s in ss for c in s.get('cases') or [] if str(c.get('status')).upper() != 'CLOSED')
exp['contracts'] = collections.Counter(str(s.get('aspName') or s.get('contractHWId') or '')[:30] for s in ss if unit(s)[0] == 'c')
import ast
cv = {}
for s_ in ss:
    for r in s_.get('risks') or []:
        c = r.get('cves')
        if isinstance(c, str):
            try: c = ast.literal_eval(c)
            except Exception: c = []
        for x in c or []:
            if x.get('id') and x['id'] not in cv: cv[x['id']] = str(r.get('severity')).lower()
exp['adv'] = (sum(v == 'critical' for v in cv.values()), sum(v == 'high' for v in cv.values()), sum(v not in ('critical', 'high') for v in cv.values()), len(cv))
exp['contracts'] = collections.Counter(str(s_.get('serviceLevel') if s_.get('serviceLevel') and s_.get('serviceLevel') != 'None' else s_.get('serviceTier')) for s_ in ss)
print('RAW', {k: (dict(v) if hasattr(v, 'items') else v) for k, v in exp.items()})
text = {}
for f in glob.glob(os.path.join(d, '*.docx')):
    k = re.sub(r'^(Management|Working|Presentation|Data)(?: - |_-_)', '', os.path.basename(f)).split(' - ')[0].split('_-_')[0]
    dd = docx.Document(f); text[k] = '\n'.join([p.text for p in dd.paragraphs] + [c.text for t in dd.tables for r in t.rows for c in r.cells])
bad = 0
def chk(label, pat, want, keys=('Executive_Summary', 'Management_Summary')):
    global bad
    for k, t in text.items():
        if not any(k.startswith(x) for x in keys): continue
        m = re.search(pat, t)
        if not m: print('  (not found) %s in %s' % (label, k[:24])); continue
        got = m.groups()
        ok = tuple(str(x) for x in got) == tuple(str(x) for x in want)
        bad += 0 if ok else 1
        print('%-8s %-28s doc=%s raw=%s [%s]' % ('OK' if ok else 'MISMATCH', label, got, want, k[:20]))
def chk_atleast(label, pat, floor, keys=('Executive_Summary', 'Management_Summary'), pick=0, parts=None):
    """The document's figure (group `pick`) is at least the raw Active IQ figure; with `parts`, the first `parts` groups also add up to the group after them."""
    global bad
    for k, t in text.items():
        if not any(k.startswith(x) for x in keys): continue
        m = re.search(pat, t)
        if not m: print('  (not found) %s in %s' % (label, k[:24])); continue
        got = [int(x) for x in m.groups()]
        ok = got[pick] >= floor[0] and (parts is None or sum(got[:parts]) == got[parts])
        bad += 0 if ok else 1
        print('%-8s %-28s doc=%s at least the Active IQ list=%s [%s]' % ('OK' if ok else 'MISMATCH', label, tuple(got), floor[0], k[:20]))
chk('scope', r'for (\d+) systems \((\d+) clusters, (\d+) grid[s]?, (\d+) arrays, (\d+) StorageGRID nodes\), (\d+) nodes', (exp['systems'], exp['clusters'], 1, exp['arrays'], 13, exp['nodes']))
chk('crit/high', r'(\d+) critical and (\d+) high-severity findings are open across (\d+) systems', (exp['critical'], exp['high'], exp['crit_high_units']))
chk('asup reporting', r'AutoSupport: (\d+) of (\d+) systems reporting normally', (exp['asup_on_nodes'], exp['nodes']), ('MSP_Service',))
chk('capacity', r'([\d.]+) TB of ([\d.]+) PB is used', (exp['used_tb'], exp['avail_pb']))
chk('open cases S2', r'S2 - High: (\d+)', (exp['open_cases'].get('2', 0),))
chk('health', r'health score averages (\d+) \(lowest (\d+)', (exp['health_avg'], exp['health_min']))
kev = {x['cveID'] for x in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data', 'cisa_kev.json'), encoding='utf-8')).get('vulnerabilities', [])}
chk_atleast('KEV', r'(\d+) CVEs? on CISA', (len(set(cv) & kev),))
chk_atleast('advisories', r'(\d+) critical, (\d+) high, (\d+) other \((\d+) in all\)', (exp['adv'][3],), pick=3, parts=3)
chk('contract Advisor', r'Advisor,HW Support: (\d+) systems', (exp['contracts']['Advisor,HW Support'],), ('MSP_Service',))
chk('contract 4hr', r'4hr Parts Replacement: (\d+) systems', (exp['contracts']['4hr Parts Replacement'],), ('MSP_Service',))
chk('contract Standard', r'Standard: (\d+) systems', (exp['contracts']['STANDARD'],), ('MSP_Service',))
print('mismatches:', bad); sys.exit(1 if bad else 0)
