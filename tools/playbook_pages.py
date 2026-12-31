"""Check every approved procedure against the NetApp pages it cites, as kept in the documentation mirror, and audit how it names the customer's objects.

    python tools/playbook_pages.py            check all procedures, write data/playbook_page_check.json, print a summary
    python tools/playbook_pages.py --id ID    one procedure, with the details
    python tools/playbook_pages.py --strict   exit 1 when a procedure has an unsupported claim (the nightly job uses this)

Why: playbook_verify proves that a command exists in the ONTAP command reference. It does not prove that the procedure got the command, its options or its
numbers from the pages it cites. A step that came from memory is the risk. This reads each cited page (text and parsed record, no network) and reports:

  command-off-page   the command words are on none of the cited pages (it may exist in the command reference, but no cited page says to use it)
  option-off-page    the command is on a cited page but one of its -options is not on any cited page
  number-off-page    a release, port, time or size in a step occurs on none of the cited pages
  source-not-read    a cited page is not (yet) in the mirror: the claims it could back are "unconfirmed", never "supported"

A procedure with an unsupported claim is "review": a person reads the page and corrects the procedure or removes the claim. Nothing here edits a procedure.

The object audit (`objects`) lists, per command, how each customer object is named: a declared {placeholder} that AutoTAM fills from the finding, an <angle> placeholder the
operator completes, or a literal name that would be wrong on every other system.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import playbook_verify as pv  # noqa: E402
import docs_mirror as dm  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..'))
RECORD = 'playbook_page_check.json'
OBJECT_PARAMS = ('vserver', 'volume', 'node', 'aggregate', 'lif', 'policy', 'snapshot', 'ofnode', 'destination-aggregate', 'source-path', 'destination-path', 'peer-cluster',
                 'peer-vserver', 'lun', 'path', 'igroup', 'disk', 'port', 'home-node', 'home-port', 'cluster', 'name')
GENERIC_VALUES = {'*', 'Cluster', 'cluster', 'true', 'false', 'enabled', 'disabled', 'all', 'local', 'on', 'off'}
KNOWN = {'cluster', 'node', 'svm', 'policy', 'version', 'model', 'ref', 'detail', 'target', 'recommended', 'finding', 'cve', 'advisory', 'severity', 'bug', 'what', 'fixes',
         'recommendation', 'scope', 'metrocluster', 'target2Note', 'sameLineNote', 'lineNote'}
_NUM = re.compile(r'(?<![\w.<{/-])(\d+\.\d+(?:\.\d+)?(?:P\d+)?|\d{4,5}|\d+\s?(?:hours?|days?|minutes?|seconds?|months?|years?|GB|TB|MB|KB|%|percent))(?![\w-]|\.\d)', re.I)


_WORDS = {'1': 'one', '2': 'two', '3': 'three', '4': 'four', '5': 'five', '6': 'six', '7': 'seven', '8': 'eight', '9': 'nine', '10': 'ten'}
_ABBR = {'second': 's', 'minute': 'm', 'hour': 'h', 'day': 'd'}


def _number_on_page(n, blob):
    """A figure of a step is on the page when the page writes it the same way, without the space, spelled out ("one second") or abbreviated ("1s")."""
    tight = lambda x: re.sub(r'(?<=\d)\s+(?=[A-Za-z%])', '', x)   # "100 GB" and "100GB" are one figure
    if re.search(r'(?<![\w.])' + re.escape(n), blob) or re.search(r'(?<![\w.])' + re.escape(tight(n)), tight(blob)):   # not inside a longer figure (2 hours is not on a page that says 12 hours)
        return True
    m = re.fullmatch(r'(\d+)\s?(second|minute|hour|day)s?', n)
    if not m:
        return False
    num, unit = m.groups()
    word = _WORDS.get(num)
    if word and re.search(r'\b' + word + r'\s+' + unit + r's?\b', blob):
        return True
    return bool(re.search(r'(?<![\w.])' + num + _ABBR[unit] + r'(?![\w])', blob))


def load_entries(base_dir):
    """Approved procedures; a local entry replaces a shipped one with the same id, as at run time."""
    out = {}
    for f in ('tools/playbooks.json', 'data/playbooks_local.json'):
        p = os.path.join(base_dir, f)
        if not os.path.exists(p):
            continue
        d = json.load(open(p, encoding='utf-8'))
        for e in (d.get('playbooks') if isinstance(d, dict) else d) or []:
            if e.get('status') == 'approved':
                out[e['id']] = e
    return out


def _norm(s):
    s = re.sub(r'(\d)\s*percent\b', r'\1%', str(s))   # "5 percent" and "5%" are the same figure
    return re.sub(r'\s+', ' ', re.sub(r'[`*]', '', s)).lower()


_SUMMARY_MEMO = {}
_TEXT_MEMO = {}


def _is_summary(base_dir, u):
    """A knowledge-base article the mirror holds only as the public summary: what is on it is real, but a step that is not on it is not proof of anything."""
    # many procedures cite the same page, and every lookup opened the 220 MB mirror again (the nightly step timed out at 1800 s): one answer per page and run
    k = (base_dir, u)
    if k not in _SUMMARY_MEMO:
        _SUMMARY_MEMO[k] = _is_summary_uncached(base_dir, u)
    return _SUMMARY_MEMO[k]


def _text_of(base_dir, u):
    k = (base_dir, u)
    if k not in _TEXT_MEMO:
        _TEXT_MEMO[k] = dm.text_of(base_dir, u)
    return _TEXT_MEMO[k]


def _is_summary_uncached(base_dir, u):
    con = dm.connect(base_dir)
    try:
        r = con.execute('select status from pages where url = ?', (_kb_alias(base_dir, u) or u.split('#')[0],)).fetchone()
        if r is None:
            r = con.execute('select status from pages where url = ?', (u.split('#')[0],)).fetchone()
    finally:
        con.close()
    return bool(r and r[0] == 'summary')


_KB_BY_NAME = {}


def _kb_alias(base_dir, u):
    """A knowledge-base article is cited by an older address (kb.netapp.com/Advice_and_Troubleshooting/...) than the one the mirror holds (kb.netapp.com/on-prem/...): the article's file name is the same."""
    if 'kb.netapp.com' not in u:
        return None
    if not _KB_BY_NAME.get(base_dir):
        con = dm.connect(base_dir)
        try:
            m = {}
            for (x,) in con.execute("select url from pages where url like 'https://kb.netapp.com/%' and status in ('ok', 'summary')"):
                m.setdefault(x.rstrip('/').split('/')[-1].lower(), x)
        finally:
            con.close()
        _KB_BY_NAME[base_dir] = m
    return _KB_BY_NAME[base_dir].get(u.split('#')[0].rstrip('/').split('/')[-1].lower())


def _page_texts(base_dir, urls):
    got, missing = [], []
    for u in urls:
        t = _text_of(base_dir, u.split('#')[0]) or _text_of(base_dir, u)
        if not t:
            a = _kb_alias(base_dir, u)
            t = _text_of(base_dir, a) if a else ''
        (got if t else missing).append(_norm(t) if t else u)
    return got, missing


def _claim_text(step):
    """The words of a step that are claims: not the source lines, not the references."""
    s = re.sub(r'^\s*\d+\.\s*', '', str(step))
    return re.sub(r'https?://\S+', ' ', s)


def check_entry(base_dir, e):
    urls = [u for u in e.get('sources') or [] if re.match(r'https?://(docs|kb|security)\.netapp\.com/', u)]   # public NetApp pages the mirror can hold
    pages, missing = _page_texts(base_dir, urls)
    others = [u for u in e.get('sources') or [] if u not in urls]
    partial = [u for u in urls if u not in missing and _is_summary(base_dir, u)]   # only the public summary of the article was available
    res = {'id': e['id'], 'pages': len(pages), 'sourceNotRead': missing + others + partial, 'issues': []}
    if not pages:
        res['status'] = 'unchecked'
        return res
    blob = ' '.join(pages)
    complete = not missing and not others and not partial
    is_ontap = str(e.get('id', '')).split('.', 1)[0] == 'ontap'   # pv.commands_in()'s ROOTS are ONTAP CLI roots only; on an E-Series/StorageGRID step (no ONTAP CLI)
    steps = [str(s) for s in e.get('steps') or []] + [str(s) for s in (e.get('belowMin') or {}).get('steps') or []]   # a root word opening a prose phrase ("volume group candidates table shows") is not a command
    for st in steps:
        if is_ontap:
            for words, params in pv.commands_in(st):
                cmd = ' '.join(words)
                if cmd not in blob:
                    res['issues'].append({'kind': 'command-off-page', 'what': cmd, 'sure': complete})
                    continue
                for p in params:
                    if '-' + p not in blob:
                        res['issues'].append({'kind': 'option-off-page', 'what': f'{cmd} -{p}', 'sure': complete})
        if re.search(r"\bfinding\b", st, re.I):
            continue   # a figure the step attributes to the finding (Active IQ's own text), not to a page
        for m in _NUM.finditer(_claim_text(st)):
            n = _norm(m.group(1))
            if not _number_on_page(n, blob):
                res['issues'].append({'kind': 'number-off-page', 'what': m.group(1), 'sure': complete})
    seen, uniq = set(), []
    for i in res['issues']:
        k = (i['kind'], i['what'])
        if k not in seen:
            seen.add(k)
            uniq.append(i)
    res['issues'] = uniq
    res['status'] = 'review' if any(i['sure'] for i in uniq) else ('unconfirmed' if uniq or res['sourceNotRead'] else 'supported')
    return res


def objects(e):
    """[(command, option, value, kind)] for every customer object a command names. kind: filled (declared {name}), operator (<angle>), generic, literal (a name that is wrong elsewhere)."""
    declared = set((e.get('vars') or {}).keys()) | KNOWN
    out = []
    for st in e.get('steps') or []:
        t = re.sub(r'^\s*\d+\.\s*', '', str(st))
        for m in re.finditer(r'-(%s)\s+("[^"]*"|<[^>]*>|\{[^}]*\}|[^\s;,)]+)' % '|'.join(re.escape(o) for o in OBJECT_PARAMS), t):
            opt, val = m.group(1), m.group(2).strip('"')
            if val.startswith('{'):
                name = val.strip('{}').split('|')[0]
                kind = 'filled' if name in declared else 'undeclared'
            elif val.startswith('<'):
                kind = 'operator'
            elif val in GENERIC_VALUES or re.fullmatch(r'-?\d+', val) or val.startswith('-'):
                kind = 'generic'
            else:
                kind = 'literal'
            out.append((opt, val, kind))
    return out


def run(base_dir=ROOT):
    ents = load_entries(base_dir)
    rows, objs = [], {}
    for i, e in sorted(ents.items()):
        rows.append(check_entry(base_dir, e))
        o = objects(e)
        if o:
            objs[i] = o
    counts = {}
    for r in rows:
        counts[r['status']] = counts.get(r['status'], 0) + 1
    rep = {'at': dm._now(), 'counts': counts, 'entries': rows,
           'objects': {i: {'literal': [x for x in o if x[2] in ('literal', 'undeclared')], 'operator': [x for x in o if x[2] == 'operator'], 'filled': [x for x in o if x[2] == 'filled']} for i, o in objs.items()}}
    with open(os.path.join(base_dir, 'data', RECORD), 'w', encoding='utf-8') as fh:
        json.dump(rep, fh, indent=1)
    return rep


def main(argv=None):
    a = list(argv if argv is not None else sys.argv[1:])
    rep = run(ROOT)
    only = a[a.index('--id') + 1] if '--id' in a else None
    print('Procedures against their cited pages:', ', '.join(f'{k} {v}' for k, v in sorted(rep['counts'].items())))
    for r in rep['entries']:
        if only and r['id'] != only:
            continue
        if r['status'] == 'review' or only:
            print(f"  {r['id']}: {r['status']} ({r['pages']} page(s) read, {len(r['sourceNotRead'])} not read)")
            for i in r['issues'][:12 if not only else 99]:
                print(f"      {i['kind']}: {i['what']}" + ('' if i['sure'] else '  (a cited source is not read: unconfirmed)'))
    bad = [i for i, o in rep['objects'].items() if o['literal']]
    print(f'Customer objects: {len(rep["objects"])} procedures name objects; {len(bad)} have a literal or undeclared name')
    return 1 if '--strict' in a and rep['counts'].get('review') else 0


if __name__ == '__main__':
    sys.exit(main())
