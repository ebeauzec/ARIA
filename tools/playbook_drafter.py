"""Native procedure drafter: writes a draft procedure for a finding that has none, from the NetApp EMS event page the finding links.

A procedure is drafted only where NetApp's own page gives the steps: an ONTAP EMS event page (docs.netapp.com/us-en/ontap-ems) has a "Corrective Action" text, and
the drafter turns it into numbered steps (NetApp's sentences, the commands it quotes written out as commands) with the event log command to see the event first.
Nothing is invented and nothing is fetched from anywhere else. A draft goes into data/playbooks_local.json with status "draft"; the upkeep run then approves it
only when every command in it checks out against the ONTAP command reference (playbook_verify.promote), exactly like a hand-written one. A finding whose linked
pages have no steps (a command page, a knowledge-base question and answer) is left for a person and noted once in the review queue.

    python tools/playbook_drafter.py            # draft for the open gaps
    python tools/playbook_drafter.py --promote  # ... and approve what passes the checks
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import playbooks as pb  # noqa: E402
import playbook_verify as pv  # noqa: E402
import library_updater as lu  # noqa: E402
import source_finder as sf  # noqa: E402

STATE_NAME = 'playbook_drafter.json'
RETRY_DAYS = 7
MAX_PER_RUN = 5
_EMS = re.compile(r'^https://docs\.netapp\.com/us-en/ontap-ems(?:-\d+)?/([a-z0-9]+(?:-[a-z0-9]+)*)-events\.html')
_ROOT_RE = '|'.join(pv.ROOTS)
_QUOTED = re.compile(r'"((?:%s)(?: [a-z][a-z0-9-]*)+)"' % _ROOT_RE)


def _jload(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _page_text(fetch, url):
    html, err = fetch(url)
    if not html:
        return ''
    t = lu.html_to_text(html)
    return str((t[1] if isinstance(t, tuple) else t) or '')


def _ems_url(url):
    """The current-release address of an EMS page (a finding may link an older release's copy)."""
    m = _EMS.match(url or '')
    return f'https://docs.netapp.com/us-en/ontap-ems/{m.group(1)}-events.html' if m else ''


def _sentences(text):
    t = re.sub(r'\s+', ' ', text).strip()
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+(?=[A-Z])', t) if len(s.strip()) > 12]


def parse_ems(text):
    """{'event': 'ic.HAInterconnectDown', 'severity': 'ERROR', 'actions': [sentence, ...]} from an EMS event page's text, or None."""
    m = re.search(r'^#+\s*([a-z0-9]+\.[A-Za-z0-9_.]+)\s*$', text, re.M)
    c = re.search(r'Corrective Action\s*\n+(.+?)(?:\n\s*(?:Syslog Message|Parameters|Severity|Description)\b|\Z)', text, re.S)
    if not m or not c:
        return None
    sev = re.search(r'Severity\s*\n+\s*([A-Z_]+)', text)
    acts = _sentences(c.group(1))
    return {'event': m.group(1), 'severity': sev.group(1) if sev else '', 'actions': acts} if acts else None


def _step(n, sentence):
    """One of NetApp's sentences as a numbered step; the commands it quotes follow as commands (the check reads those)."""
    cmds = []
    for q in _QUOTED.findall(sentence):
        if q not in cmds:
            cmds.append(q)
    return f"{n}. {sentence.rstrip()}" + (' Commands: ' + ' ; '.join(cmds) if cmds else '')


def build(gap, ems):
    """The draft entry for one gap from a parsed EMS page, or (None, reason)."""
    title = gap['key'].split('|')[-1].strip()
    if len(title) < 12:
        return None, 'finding title too short to match safely'
    ev = ems['event']
    steps = [f"1. See the event on the system: event log show -message-name {ev}"]
    for s in ems['actions'][:6]:
        steps.append(_step(len(steps) + 1, s))
    steps.append(f"{len(steps) + 1}. Confirm that the event is no longer logged and that the finding clears on the next AutoSupport upload: event log show -message-name {ev}")
    if len(steps) < 3:
        return None, 'the page gives too few steps'
    slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')[:40].strip('-')
    fam = (gap.get('families') or ['ontap'])[0]
    src = []
    for u in [_ems_url(u) for u in gap.get('urls') or []] + [u for u in gap.get('urls') or [] if 'docs.netapp.com' in u or 'kb.netapp.com' in u]:
        if u and u not in src:
            src.append(u)
    return {
        'id': f'{fam}.auto-{slug}', 'status': 'draft', 'family': fam, 'drafted': 'automatic, from the NetApp EMS page',
        'match': r'\s+'.join(re.escape(w) for w in title.lower().split()),
        'cause': (gap.get('detail') or f'{title} on {{cluster}}.')[:300],
        'impact': (gap.get('recommendation') or f'NetApp rates the event {ems["severity"] or "as an error"}; see the event description.').strip()[:400],
        'steps': steps,
        'options': ['Option A: Follow the steps in order and stop at the first one that clears the event (recommended).'],
        'thirdParty': 'None outside NetApp.',
        'security': False,
        'ticket': {'risk': 'Medium', 'window': 'Maintenance window where a step turns a link or service off', 'rollback': 'Turn back on whatever a step turned off, with the same command and "on" in place of "off"'},
        'sources': src[:6],
    }, ''


MAX_CANDIDATE_READS = 12   # pages read per run to check candidate sources


def candidate_pages(index, gap, fetch, budget):
    """Public documentation pages that may hold the fix for a gap the EMS route cannot draft: the finder ranks them from the sitemap file names, then each one is read
    and kept only when its title covers the finding's words and it has steps. Returns (list of {url, pageTitle, overlap, ok}, reads used). Nothing is drafted from these:
    they go on the review item so a reviewer starts from a page, not from a blank search."""
    fam = (gap.get('families') or ['ontap'])[0]
    title = gap['key'].split('|')[-1].strip()
    out, used = [], 0
    for c in index.find(title, fam, 3):
        if used >= budget:
            break
        used += 1
        v = sf.verify(title, c['url'], fetch)
        if v.get('ok'):
            out.append({'url': c['url'], 'pageTitle': v['pageTitle'], 'overlap': v['overlap']})
    return out, used


def _attach_candidates(data_dir, key, cands):
    """The review item of the gap lists the verified pages (the item keeps its own text; only the 'candidates' field is set)."""
    q = lu.load_queue(data_dir)
    qid = pb._gap_id(key)
    if qid in q and q[qid].get('status') == 'open':
        q[qid]['candidates'] = cands
        lu.save_queue(data_dir, q)


def run(base_dir, fetch=None, now=None, log=print, limit=MAX_PER_RUN):
    """Draft for the largest open ONTAP gaps that link an EMS page. Returns {'drafted': [ids], 'left': {key: reason}}."""
    fetch = fetch or lu.http_get
    data = os.path.join(base_dir, 'data')
    gaps = (_jload(os.path.join(data, pb.GAPS_NAME)).get('gaps') or {})
    state_path = os.path.join(data, STATE_NAME)
    state = _jload(state_path)
    now = now or time.time()
    lp = os.path.join(data, pb.LOCAL_NAME)
    doc = _jload(lp) or {}
    doc.setdefault('playbooks', [])
    have = {e.get('id') for e in doc['playbooks']}
    out = {'drafted': [], 'left': {}}
    todo = sorted(gaps.values(), key=lambda g: (-g.get('count', 0), g.get('key', '')))
    index, reads = None, MAX_CANDIDATE_READS
    for g in todo:
        prev = state.get(g['key']) or {}
        if prev.get('at') and now - prev['at'] < RETRY_DAYS * 86400:
            continue
        if 'ontap' not in (g.get('families') or []) or len(out['drafted']) >= limit:
            if reads > 0 and prev.get('candidates') is None:
                index = index or sf.Index(base_dir)
                cands, used = candidate_pages(index, g, fetch, reads)
                reads -= used
                state[g['key']] = dict(prev, candidates=cands, candidatesAt=now)
                _attach_candidates(data, g['key'], cands)
            continue
        reason = 'no EMS event page linked by the finding'
        entry = None
        for u in [_ems_url(x) for x in g.get('urls') or [] if _ems_url(x)][:2]:
            ems = parse_ems(_page_text(fetch, u))
            if not ems:
                reason = 'the linked event page has no corrective action'
                continue
            entry, reason = build(g, ems)
            if entry:
                break
        state[g['key']] = {'at': now, 'result': 'drafted' if entry else reason}
        if not entry:
            out['left'][g['key']] = reason
            if reads > 0:   # no EMS steps: look for a public page a reviewer can start from
                index = index or sf.Index(base_dir)
                cands, used = candidate_pages(index, g, fetch, reads)
                reads -= used
                state[g['key']]['candidates'] = cands
                _attach_candidates(data, g['key'], cands)
            continue
        if entry['id'] in have:
            out['left'][g['key']] = 'a procedure with that id exists'
            continue
        doc['playbooks'].append(entry)
        have.add(entry['id'])
        out['drafted'].append(entry['id'])
        log(f"  drafted {entry['id']}")
    if out['drafted']:
        tmp = lp + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, indent=1, ensure_ascii=False)
        os.replace(tmp, lp)
    with open(state_path + '.tmp', 'w', encoding='utf-8') as fh:
        json.dump(state, fh, indent=1)
    os.replace(state_path + '.tmp', state_path)
    return out


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    res = run(base)
    print(f"drafted {len(res['drafted'])}: {', '.join(res['drafted']) or '-'}; left for a person: {len(res['left'])}")
    if '--promote' in argv:
        ok, kept = pv.promote(base)
        print('approved: ' + (', '.join(ok) or 'none') + ''.join(f'\n  stays a draft: {k}: {v[0]}' for k, v in kept.items()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
