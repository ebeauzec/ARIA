"""Tests every approved procedure's `match` against the risk catalogue in the local cache (title, then title + detail text, the way the page matches).
Lists procedures set to `matchOn: description` whose pattern only occurs in the detail text (they never fire), and procedures that match nothing in this fleet's catalogue.
Run after adding or editing a procedure: python tools/dev/matchscan.py   (the session-start report runs the same check and names any procedure that cannot fire)."""
import json
import os
import re
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def check(root=ROOT):
    """-> {'catalogue': n, 'procedures': n, 'ok': n, 'never': [(id, n, title, pattern)], 'untested': [(id, pattern, titleOnly)]}"""
    for d in (root, os.path.join(root, 'tools')):
        if d not in sys.path:
            sys.path.insert(0, d)
    import server as S
    db = sqlite3.connect(str(S.DB_PATH)); db.row_factory = sqlite3.Row
    allc = S._load_all_accounts_cached(db)
    risks = [r for _a, rr, _m in allc if isinstance(rr, dict) for r in (rr.get('risks') or []) if isinstance(r, dict)]
    norm = lambda x: re.sub(r'\s+', ' ', str(x or '')).strip()
    cat = [(norm(r.get('shortName') or r.get('riskDetail')), norm(r.get('riskDetail'))) for r in risks]   # the page uses the detail when a risk has no title
    by = {}
    for f in ('tools/playbooks.json', 'data/playbooks_local.json'):
        try:
            for e in json.load(open(os.path.join(root, f), encoding='utf-8'))['playbooks']:
                if e.get('status', 'approved') == 'approved':
                    by[e['id']] = e
        except Exception:
            pass
    never, untested, ok = [], [], 0
    for i, e in sorted(by.items()):
        try:
            rx = re.compile(e['match'], re.I)
        except re.error:
            continue
        title_only = e.get('matchOn') == 'description'
        ti = [t for t, d in cat if rx.search(t)]
        td = [t for t, d in cat if rx.search(t + ' ' + d)]
        if title_only and not ti and td:
            never.append((i, len(td), td[0][:80], e['match'][:90]))
        elif (title_only and not ti) or (not title_only and not td):
            untested.append((i, e['match'][:90], title_only))
        else:
            ok += 1
    return {'catalogue': len(cat), 'procedures': len(by), 'ok': ok, 'never': never, 'untested': untested}


def main():
    r = check()
    print('catalogue', r['catalogue'], 'procedures', r['procedures'], 'ok', r['ok'])
    print('\nNEVER FIRES ON TITLE (matchOn description, matches only the detail):', len(r['never']))
    for b in r['never']:
        print(' ', b)
    print('\nMATCH NOTHING IN THE CATALOGUE:', len(r['untested']))
    for i, m, t in r['untested']:
        print('  ', i, '|', m, '[TITLE-ONLY]' if t else '[title+detail]')


if __name__ == '__main__':
    main()
