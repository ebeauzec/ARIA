"""Tests every approved procedure's `match` against the risk catalogue in the local cache (title, then title + detail text, the way the page matches).
Lists procedures set to `matchOn: description` whose pattern only occurs in the detail text (they never fire), and procedures that match nothing in this fleet's catalogue.
Run after adding or editing a procedure: python tools/dev/matchscan.py"""
import sys, sqlite3, json, re
sys.path.insert(0,'.'); sys.path.insert(0,'tools')
import server as S
db=sqlite3.connect(str(S.DB_PATH)); db.row_factory=sqlite3.Row
allc=S._load_all_accounts_cached(db)
res={'risks':[r for a,rr,m in allc for r in (rr.get('risks') or []) if isinstance(rr,dict)]}
print('accounts',len(allc))
norm=lambda x: re.sub(r'\s+',' ',str(x or '')).strip()
cat=[(norm(r.get('shortName') or r.get('riskDetail')), norm(r.get('riskDetail'))) for r in res['risks']]
by={}
for f in ('tools/playbooks.json','data/playbooks_local.json'):
    for e in json.load(open(f,encoding='utf-8'))['playbooks']:
        if e.get('status','approved')=='approved': by[e['id']]=e
bad=[]; dead=[]; ok=0
for i,e in sorted(by.items()):
    try: rx=re.compile(e['match'],re.I)
    except re.error as x: print('REGEX?',i,x); continue
    ti=[t for t,d in cat if rx.search(t)]; td=[t for t,d in cat if rx.search(t+' '+d)]
    if e.get('matchOn')=='description':
        if not ti and td: bad.append((i,len(td),td[0][:80],e['match'][:90]))
        elif not ti: dead.append((i,e['match'][:90]+'  [TITLE-ONLY]'))
        else: ok+=1
    else:
        if not td: dead.append((i,e['match'][:90]+'  [title+detail]'))
        else: ok+=1
print('catalogue',len(cat),'procedures',len(by),'ok',ok)
print('\nNEVER FIRES ON TITLE (matchOn description, matches only the detail):',len(bad))
for b in bad: print(' ',b)
print('\nMATCH NOTHING IN THE CATALOGUE:',len(dead))
for d in dead: print(' ',d)
