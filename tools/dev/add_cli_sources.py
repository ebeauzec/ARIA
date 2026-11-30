"""Procedures flagged 'review' because a command or option is on none of their cited pages: when the ONTAP command reference page for that command (in the mirror) shows the
command (and the option), add that page to the procedure's sources. This makes the source list say where each command comes from. It does NOT prove that the sentence around
the command is right: every procedure is still read by hand (CLAUDE.md, 'Procedures must be CORRECT').

    python tools/dev/add_cli_sources.py            report what would be added
    python tools/dev/add_cli_sources.py --apply    write it (tools/playbooks.json and data/playbooks_local.json, same formatting), then rerun tools/playbook_pages.py
"""
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import docs_mirror as dm  # noqa: E402
import playbook_pages as pp  # noqa: E402
import playbook_verify as pv  # noqa: E402

CLI = 'https://docs.netapp.com/us-en/ontap-cli/%s.html'


def _norm(t):
    return pp._norm(t)


def plan(base=ROOT):
    """{id: [urls to add]} and {id: [issues no reference page settles]}."""
    ents = pp.load_entries(base)
    add, left = {}, {}
    for eid, e in ents.items():
        r = pp.check_entry(base, e)
        if r.get('status') != 'review':
            continue
        steps = [str(s) for s in e.get('steps') or []] + [str(s) for s in (e.get('belowMin') or {}).get('steps') or []]
        have = set(e.get('sources') or [])
        for st in steps:
            for words, params in pv.commands_in(st):
                url = CLI % '-'.join(words)
                txt = _norm(dm.text_of(base, url) or '')
                cmd = ' '.join(words)
                if not txt or cmd not in txt:
                    continue
                bad = [p for p in params if ('-' + p) not in txt]
                if bad:
                    continue
                if url not in have and url not in add.setdefault(eid, []):
                    add[eid].append(url)
        for i in r['issues']:
            if i['sure']:
                left.setdefault(eid, []).append(f"{i['kind']}: {i['what']}")
    return add, left


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    add, left = plan()
    n_before = len(left)
    # what is still flagged once the added pages count
    ents = pp.load_entries(ROOT)
    import copy
    still = {}
    for eid, urls in add.items():
        e = copy.deepcopy(ents[eid])
        e['sources'] = list(e.get('sources') or []) + urls
        r = pp.check_entry(ROOT, e)
        still[eid] = r['status']
    cleared = [i for i, s in still.items() if s != 'review']
    print(f'{n_before} procedures in review; {len(add)} get source pages added; {len(cleared)} would leave review; {n_before - len(cleared)} stay in review')
    for eid in sorted(set(left) - set(cleared)):
        print('  still review:', eid, '|', '; '.join(left[eid])[:200])
    if '--apply' not in a:
        return 0
    for f in ('tools/playbooks.json', 'data/playbooks_local.json'):
        p = os.path.join(ROOT, f)
        if not os.path.exists(p):
            continue
        raw = open(p, encoding='utf-8', newline='').read()
        crlf = '\r\n' in raw
        d = json.loads(raw.replace('\r\n', '\n'))
        items = d.get('playbooks') if isinstance(d, dict) else d
        changed = 0
        for e in items or []:
            if e.get('id') in add and e.get('status') == 'approved':
                for u in add[e['id']]:
                    if u not in (e.get('sources') or []):
                        e.setdefault('sources', []).append(u)
                        changed += 1
        if changed:
            out = json.dumps(d, indent=1, ensure_ascii=False)
            if crlf:
                out = out.replace('\n', '\r\n')
            open(p, 'w', encoding='utf-8', newline='').write(out)
        print(f'{f}: {changed} source(s) added')
    return 0


if __name__ == '__main__':
    sys.exit(main())
