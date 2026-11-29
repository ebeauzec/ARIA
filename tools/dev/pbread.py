"""Read one procedure next to the pages it cites: python tools/dev/pbread.py <id> [term ...]
Prints every step in full, the cited pages, and for each term (default: the issues of tools/playbook_pages.py) the lines of the cited pages that hold it.
A person reads this and decides: the sentence is on the page, or it is corrected or removed (CLAUDE.md: procedures must be correct)."""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import playbook_pages as pp  # noqa: E402
import docs_mirror as dm  # noqa: E402

ROOT = pp.ROOT


def main(argv):
    sys.stdout.reconfigure(encoding='utf-8')
    pid, terms = argv[0], argv[1:]
    e = pp.load_entries(ROOT)[pid]
    print('#', pid, '|', e.get('title') or e.get('name') or '', '| matchOn', e.get('matchOn'), '| match', str(e.get('match'))[:80])
    for k in ('cause', 'impact'):
        print(f'  {k}:', str(e.get(k))[:400])
    for i, s in enumerate(e.get('steps') or []):
        print(f'  S{i + 1}:', s)
    if (e.get('belowMin') or {}).get('steps'):
        print('  belowMin:', e['belowMin'].get('min') or '')
        for i, s in enumerate(e['belowMin']['steps']):
            print(f'  B{i + 1}:', s)
    for o in e.get('options') or []:
        print('  option:', o)
    urls = [u for u in e.get('sources') or []]
    print('  sources:')
    for u in urls:
        print('   ', u, '' if dm.text_of(ROOT, u.split('#')[0]) else '(NOT in mirror)')
    if not terms:
        r = pp.check_entry(ROOT, e)
        terms = [i['what'] for i in r['issues']]
        print('  issues:', r['issues'])
    for t in terms:
        key = t.split()[-1] if t.startswith(('set ', 'volume ')) and len(t.split()) > 2 else t
        print(f'  -- "{t}" on the cited pages:')
        for u in urls:
            tx = dm.text_of(ROOT, u.split('#')[0])
            if not tx:
                continue
            for line in tx.split('\n'):
                if key.lower() in line.lower():
                    print('     ', u.rsplit('/', 1)[-1], '|', line.strip()[:260])
                    break


if __name__ == '__main__':
    main(sys.argv[1:])
