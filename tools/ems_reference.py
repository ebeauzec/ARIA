"""Build data/ems_events.json: one record per ONTAP EMS event, from NetApp's public EMS reference as kept in the documentation mirror.

    python tools/ems_reference.py            build the table from the mirror (no network)
    python tools/ems_reference.py --check    build and print a summary only

A record holds facts, not NetApp's wording (the mirror is never quoted): the event name, its severity, the commands the corrective action tells the operator to run,
whether the corrective action says to contact NetApp technical support or says no action is needed, and the page that documents it. The reference is written per ONTAP release; docVersion is the release the table was built from, and a finding uses the commands only for a system on that release. A finding that names the event
uses the page as the source and says "see the linked page" for the rest.
"""
import json
import os
import re
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import docs_mirror as dm  # noqa: E402
import playbook_verify as pv  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..'))
OUT = 'ems_events.json'
_NAME = re.compile(r'^[a-z][\w]*(?:\.[\w]+)+$')
_SEV = {'EMERGENCY', 'ALERT', 'ERROR', 'NOTICE', 'INFORMATIONAL', 'DEBUG'}


def parse_page(text):
    """[(event name, severity, corrective action text)] of one EMS reference page."""
    out = []
    for b in re.split(r'\n## ', text or '')[1:]:
        name = b.split('\n', 1)[0].strip()
        if not _NAME.match(name):
            continue
        s = re.search(r'\nSeverity\s*\n+\s*([A-Z]+)', '\n' + b)
        m = re.search(r'\nCorrective Action\s*\n+(.*?)(?=\n\n(?:Syslog Message|Parameters|Severity|Description)\s*\n|\Z)', '\n' + b, re.S)
        sev = s.group(1) if s and s.group(1) in _SEV else ''
        out.append((name, sev, (m.group(1).strip() if m else '')))
    return out


def commands_of(action):
    """The commands a corrective action names: the quoted strings that read as an ONTAP command."""
    cmds = []
    for q in re.findall(r'"([^"\n]{6,200})"', action or ''):
        found = pv.commands_in(q)
        if found and q.split()[0] in pv.ROOTS and q not in cmds:
            cmds.append(q.strip())
    return cmds


def record(name, sev, action, url):
    a = re.sub(r'\s+', ' ', action or '').strip()
    rec = {'severity': sev, 'url': url}
    cmds = commands_of(a)
    if cmds:
        rec['commands'] = cmds
    if re.search(r'contact\s+(?:netapp\s+)?(?:technical\s+)?support', a, re.I):
        rec['contactSupport'] = True
    if re.match(r'(?i)^(?:none|no action|no corrective action|n/a)\b', a):
        rec['noAction'] = True
    return rec


def _version_of(rows):
    for url, body in rows[:50]:
        m = re.search(r'\nVersion\s*\n+(\d+\.\d+(?:\.\d+)?)', zlib.decompress(body).decode('utf-8'))
        if m:
            return m.group(1)
    return ''


def _events_of(rows):
    events = {}
    for url, body in rows:
        for name, sev, action in parse_page(zlib.decompress(body).decode('utf-8')):
            if name not in events:      # the first page that documents an event wins
                events[name] = record(name, sev, action, url)
    return events


def _same(a, b):
    """Two records say the same thing (the page address differs per release by design)."""
    return {k: v for k, v in a.items() if k != 'url'} == {k: v for k, v in b.items() if k != 'url'}


def compress(latest, events):
    """What an older release changes against the latest one: {'changed': {name: record without url}, 'absent': [names the release does not document]}.
    The page address of an event in an archived release is the latest one with the section name swapped (urlBase)."""
    changed = {n: {k: v for k, v in r.items() if k != 'url'} for n, r in events.items() if n not in latest or not _same(latest[n], r)}
    absent = sorted(n for n in latest if n not in events)
    return {'changed': dict(sorted(changed.items())), 'absent': absent}


def build(base_dir=ROOT):
    """The table of the current release plus, for every archived release whose EMS section is fully mirrored, what that release changes. A release read only in part
    is left out: a step is never written from a half-read reference (it would take an unread event's record from another release)."""
    con = dm.connect(base_dir)
    try:
        secs = {r[0] for r in con.execute("select distinct section from pages where section = 'ontap-ems' or section glob 'ontap-ems-[0-9]*'")}
        by = {}
        have = {}
        for s in secs:
            by[s] = con.execute("select url, body from pages where section = ? and status = 'ok' and body is not null", (s,)).fetchall()
            have[s] = {r[0] for r in con.execute('select url from pages where section = ?', (s,))}
    finally:
        con.close()
    listed = dm.sections_in_scope(base_dir, only=set(secs))
    rows = by.get('ontap-ems', [])
    latest_ver = _version_of(rows)
    latest = _events_of(rows)
    releases = {}
    skipped = []
    for s in sorted(secs - {'ontap-ems'}):
        ver = dm._section_line(s.rsplit('-', 1)[-1])
        want = {f'https://docs.netapp.com/us-en/{s}/{p}' for p in (listed.get(s) or {}) if p.endswith('.html') and not dm.SKIP_PAGE.search(p)}
        if not want or want - have[s] or _version_of(by[s]) != ver:
            skipped.append(ver)
            continue
        releases[ver] = dict(urlBase=s, **compress(latest, _events_of(by[s])))
    out = {'docVersion': latest_ver, '_comment': 'ONTAP EMS events from the public EMS reference (docs.netapp.com/us-en/ontap-ems): severity, commands named by the corrective action, a pointer to the documenting page. NetApp wording is not copied. events = the current release; releases = for each archived release read in full, the events it changes or does not document.',
           '_lastUpdated': dm._now()[:10], 'pages': len(rows), 'events': dict(sorted(latest.items())), 'releases': dict(sorted(releases.items()))}
    if skipped:
        out['_notYetComplete'] = sorted(skipped)
    return out


def main(argv=None):
    a = list(argv if argv is not None else sys.argv[1:])
    t = build(ROOT)
    ev = t['events']
    print('releases (changed, absent):', {v: (len(r['changed']), len(r['absent'])) for v, r in t['releases'].items()}, 'not complete yet:', t.get('_notYetComplete', []))
    print(f"{len(ev)} EMS events (reference for ONTAP {t.get('docVersion')}) from {t['pages']} pages: {sum(1 for e in ev.values() if e.get('commands'))} name commands, "
          f"{sum(1 for e in ev.values() if e.get('contactSupport'))} say to contact support, {sum(1 for e in ev.values() if e.get('noAction'))} need no action")
    if '--check' not in a:
        with open(os.path.join(ROOT, 'data', OUT), 'w', encoding='utf-8') as fh:
            json.dump(t, fh, ensure_ascii=False, indent=0, separators=(',', ':'))
        print('written data/' + OUT, os.path.getsize(os.path.join(ROOT, 'data', OUT)) // 1024, 'KB')
    return 0


if __name__ == '__main__':
    sys.exit(main())
