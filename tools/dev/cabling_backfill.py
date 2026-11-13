"""Add the Cabling data to an existing stored harvest without running a full harvest.
    python tools/dev/cabling_backfill.py [--apply] [--backup-dir DIR]
Reads the CABLING_FIELDS pass from Active IQ for every watchlist of each account that has a stored harvest, matches the systems by serial number and, with --apply,
writes `cabling` into the stored result (harvest_cache_accounts.result_json). Without --apply it only fetches and reports. Before writing it saves the old result
to DIR (default: the system temp folder, never the repository: it holds customer data). The harvest time of the row and its meta row is moved on by one second so
a running server, which keeps the response it built for the old time, serves the new result without a restart. Run it when no harvest is writing the cache.
Needs the saved refresh token of the account; nothing is printed that identifies a customer."""
import json, os, sqlite3, sys, tempfile, time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import server as S

apply = '--apply' in sys.argv
bdir = sys.argv[sys.argv.index('--backup-dir') + 1] if '--backup-dir' in sys.argv else tempfile.gettempdir()
db = sqlite3.connect(str(S.DB_PATH), timeout=120)
db.execute('PRAGMA busy_timeout=120000')
rows = db.execute('select account_id, account_label, harvested_at from harvest_cache_accounts').fetchall()
accts = {str(a.get('id') or 'default'): a for a in S._get_accounts()}
print('stored accounts:', len(rows), 'configured accounts:', len(accts))


def fetch(token, wl):
    out, cursor, page = [], None, 0
    while True:
        page += 1
        q = S._Q('systems_page', after=S._A('after', cursor), scope=S._A('scope', wl), fields=S._frag('CABLING_FIELDS'))
        st, resp, failed = S._gql_page(token, q)
        if not isinstance(resp, dict):
            break
        sd = (resp.get('data') or {}).get('systems') or {}
        ps = sd.get('systems') or []
        out.extend(ps)
        nc = sd.get('cursor')
        if not ps or not nc or nc == cursor:
            break
        cursor = nc
    return out


for aid, label, hat in rows:
    acct = accts.get(str(aid))
    if not acct or not acct.get('refreshToken'):
        print('account', aid, ': no saved refresh token, skipped')
        continue
    token = S._access_token_for(acct)
    st, raw = S._rest('watchlist_list', token=token)
    wls = []
    if st == 200:
        for w in ((json.loads(raw.decode('utf-8', errors='replace')).get('results') or {}).get('watchlist')) or []:
            if isinstance(w, dict) and w.get('watchlist_id'):
                wls.append(w['watchlist_id'])
    print('account', aid, ':', len(wls), 'watchlists')
    cab = {}
    for i, wl in enumerate(wls, 1):
        t = time.time()
        got = fetch(token, wl)
        n = 0
        for r in got:
            c = S._build_cabling(r)
            if c:
                cab[r.get('serialNumber')] = c; n += 1
        print('  watchlist %d of %d: %d systems read, %d with cabling (%.0f s)' % (i, len(wls), len(got), n, time.time() - t), flush=True)
    res = json.loads(db.execute('select result_json from harvest_cache_accounts where account_id=?', (aid,)).fetchone()[0])
    hit = 0
    for s in res.get('systems') or []:
        c = cab.get(s.get('serialNumber'))
        if c:
            s['cabling'] = c; hit += 1
    print('systems in the stored result:', len(res.get('systems') or []), ' matched with cabling:', hit)
    if not apply:
        print('(dry run: nothing written; add --apply)')
        continue
    if not hit:
        print('nothing matched; nothing written')
        continue
    bk = os.path.join(bdir, 'cabling_backfill_backup_%s_%s.json' % (str(aid)[:12], datetime.now().strftime('%Y%m%d_%H%M%S')))
    old = db.execute('select result_json from harvest_cache_accounts where account_id=?', (aid,)).fetchone()[0]
    open(bk, 'w', encoding='utf-8').write(old)
    print('previous result saved to', bk)
    new_hat = (datetime.fromisoformat(hat) + timedelta(seconds=1)).isoformat()
    db.execute('update harvest_cache_accounts set result_json=?, harvested_at=? where account_id=?', (json.dumps(res, default=str), new_hat, aid))
    db.execute('update harvest_cache_meta set harvested_at=? where account_id=?', (new_hat, aid))
    db.commit()
    print('written: %d systems now carry cabling' % hit)
db.close()
