"""Watchlist register and archive of systems Active IQ no longer reports.

Active IQ allows 100 watchlists per account, so watchlists get retired and swapped. A watchlist that disappears, and a system that is no longer returned by any watchlist,
must not vanish from ARIA: this module keeps (1) a register of every watchlist ever seen (name, first and last seen, members, active or retired) and (2) the last full
record of every system that stopped being reported, with the date and the watchlists it was last on.

Local runtime data in aiq_cache.db (tables wl_register and wl_archive_systems), never part of the live fleet: no total, document or count reads it unless the
user switches "include archived systems" on. A system that returns is taken out of the archive. The wording is "not reported since <date>": a system may leave a
watchlist only to free a slot and may still be running.
"""
import json
import sqlite3
import sys
import zlib
from datetime import datetime, timezone

# A read that returns far fewer systems or watchlists than before is a partial read, not a clean-up: nothing is archived or retired from it.
MIN_KEEP = 0.5
SLIM_REASON = 'kept from the daily history (no full record)'


def _today():
    return datetime.now(timezone.utc).strftime('%Y-%m-%d')


def ensure(db):
    db.execute("""CREATE TABLE IF NOT EXISTS wl_register (
        account_id TEXT NOT NULL, wl_id TEXT NOT NULL, name TEXT, level TEXT, category TEXT,
        first_seen TEXT, last_seen TEXT, status TEXT, retired_at TEXT, serials_json TEXT,
        PRIMARY KEY (account_id, wl_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS wl_archive_systems (
        account_id TEXT NOT NULL, serial TEXT NOT NULL, system_name TEXT, customer TEXT, model TEXT, version TEXT,
        first_archived TEXT, last_seen TEXT, last_watchlists_json TEXT, reason TEXT, record_z BLOB,
        PRIMARY KEY (account_id, serial))""")
    # the record a system had when it dropped out, kept after it returns: the earlier period stays part of its history (the daily snapshots are never removed)
    db.execute("""CREATE TABLE IF NOT EXISTS wl_returned (
        serial TEXT NOT NULL, returned_on TEXT NOT NULL, account_id TEXT, system_name TEXT, customer TEXT, model TEXT, version TEXT,
        first_archived TEXT, last_seen TEXT, last_watchlists_json TEXT, reason TEXT, record_z BLOB,
        PRIMARY KEY (serial, returned_on))""")


def _wls(result):
    return [w for w in ((result or {}).get('watchlists') or []) if isinstance(w, dict) and w.get('id')]


def live_elsewhere(db, account_id):
    """Serial numbers another account reports now (reporting_systems holds the current state of every account): such a system is active, never archived."""
    try:
        return {r[0] for r in db.execute("SELECT serial_number FROM reporting_systems WHERE account_id<>?", (account_id,))}
    except Exception:
        return set()


def update(db, account_id, old_result, new_result, when=None, old_when=None, others=None):
    """Compare the previous harvest of one account with the new one. Returns {'retiredWatchlists': n, 'archived': n, 'restored': n, 'skipped': reason|''}.
    The caller commits. Never raises into the harvest: errors are returned in 'error'."""
    out = {'retiredWatchlists': 0, 'archivedWatchlists': 0, 'archived': 0, 'restored': 0, 'skipped': '', 'error': ''}
    try:
        ensure(db)
        when = when or _today()
        others = live_elsewhere(db, account_id) if others is None else others
        new_wl = _wls(new_result)
        new_sys = {s.get('serialNumber'): s for s in ((new_result or {}).get('systems') or []) if s.get('serialNumber')}
        # 1. the register: seed it from the previous harvest when it is empty (first run), then apply the new one
        have = db.execute("SELECT COUNT(*) FROM wl_register WHERE account_id=?", (account_id,)).fetchone()[0]
        if not have:
            for w in _wls(old_result):
                db.execute("INSERT OR IGNORE INTO wl_register (account_id, wl_id, name, level, category, first_seen, last_seen, status, serials_json) VALUES (?,?,?,?,?,?,?,?,?)",
                           (account_id, str(w['id']), w.get('name'), w.get('level'), w.get('category'), old_when or when, old_when or when, 'active', json.dumps(w.get('systemSerials') or [])))
        before = {r[0]: (r[1], json.loads(r[2] or '[]')) for r in db.execute("SELECT wl_id, name, serials_json FROM wl_register WHERE account_id=? AND status='active'", (account_id,))}
        # the watchlists each system was on before this harvest (from the register, falling back to the previous result)
        member_of = {}
        for wid, (nm, serials) in before.items():
            for sn in serials:
                member_of.setdefault(sn, []).append(nm or wid)
        for w in new_wl:
            wid = str(w['id'])
            row = db.execute("SELECT first_seen FROM wl_register WHERE account_id=? AND wl_id=?", (account_id, wid)).fetchone()
            db.execute("INSERT OR REPLACE INTO wl_register (account_id, wl_id, name, level, category, first_seen, last_seen, status, retired_at, serials_json) VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (account_id, wid, w.get('name'), w.get('level'), w.get('category'), (row[0] if row else when), when, 'active', None, json.dumps(w.get('systemSerials') or [])))
        new_ids = {str(w['id']) for w in new_wl}
        if new_wl and len(new_wl) > MIN_KEEP * len(before):
            for wid in before:
                if wid not in new_ids:
                    db.execute("UPDATE wl_register SET status='retired', retired_at=? WHERE account_id=? AND wl_id=?", (when, account_id, wid))
                    out['retiredWatchlists'] += 1
        elif before and not new_wl:
            out['skipped'] = 'the new harvest lists no watchlists: nothing was retired'
        elif before:
            out['skipped'] = f'the new harvest lists {len(new_wl)} watchlists against {len(before)} before: treated as a partial read, nothing was retired'
        # 2. systems that are no longer reported
        old_sys = {s.get('serialNumber'): s for s in ((old_result or {}).get('systems') or []) if s.get('serialNumber')}
        # a system that returned leaves the archive
        for sn in list(new_sys) + [x for x in others if x not in new_sys]:
            db.execute("INSERT OR REPLACE INTO wl_returned (serial, returned_on, account_id, system_name, customer, model, version, first_archived, last_seen, last_watchlists_json, reason, record_z) "
                       "SELECT serial, ?, account_id, system_name, customer, model, version, first_archived, last_seen, last_watchlists_json, reason, record_z FROM wl_archive_systems WHERE serial=?", (when, sn))
            cur = db.execute("DELETE FROM wl_archive_systems WHERE serial=?", (sn,))
            out['restored'] += cur.rowcount or 0
        if old_sys and len(new_sys) >= MIN_KEEP * len(old_sys):
            retired_serials = {s.get('serialNumber') for s in ((new_result or {}).get('retiredSystems') or [])}
            for sn, s in old_sys.items():
                if sn in new_sys or sn in others:
                    continue   # still reported, here or through another account
                reason = 'Active IQ lists it as decommissioned, inactive or obsolete' if sn in retired_serials else 'no longer returned by any watchlist'
                row = db.execute("SELECT first_archived, reason FROM wl_archive_systems WHERE serial=?", (sn,)).fetchone()
                if row and row[1] != SLIM_REASON:
                    continue   # the stored record is already a full one
                if row:
                    db.execute("DELETE FROM wl_archive_systems WHERE serial=?", (sn,))   # replace the slim record by the full one
                blob = zlib.compress(json.dumps(s, default=str).encode('utf-8'), 6)
                db.execute("INSERT OR REPLACE INTO wl_archive_systems (account_id, serial, system_name, customer, model, version, first_archived, last_seen, last_watchlists_json, reason, record_z) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (account_id, sn, s.get('systemName') or s.get('hostName'), s.get('customerName') or ((s.get('customer') or {}).get('name') if isinstance(s.get('customer'), dict) else ''),
                            s.get('model'), s.get('osVersion') or s.get('santricityVersion') or s.get('version'), when, old_when or when, json.dumps(sorted(set(member_of.get(sn, [])))), reason, blob))
                out['archived'] += 1
        elif old_sys:
            out['skipped'] = (out['skipped'] + '; ' if out['skipped'] else '') + f'the new harvest has {len(new_sys)} systems against {len(old_sys)} before: treated as a partial read, nothing was archived'
    except Exception as e:   # the harvest must never fail because of the archive
        out['error'] = str(e)[:200]
    return out


def _hidden(db):
    try:
        return {r[0] for r in db.execute("SELECT DISTINCT serial_number FROM reporting_systems")}
    except Exception:
        return set()


def backfill_from_snapshots(db):
    """Every system ever harvested stays in ARIA: a serial number that has daily history (system_snapshots) but is reported by no account now, and is not archived yet,
    is archived from its latest daily snapshot (a slim record: customer, name, release, contract, risk counts, watchlists). A full record replaces it when one exists.
    Returns the number added. The caller commits."""
    ensure(db)
    try:
        live = {r[0] for r in db.execute("SELECT DISTINCT serial_number FROM reporting_systems")}
        have = {r[0] for r in db.execute("SELECT serial FROM wl_archive_systems")}
        rows = db.execute("SELECT s.serial_number, s.snapshot_json, s.snapshot_date, f.first FROM system_snapshots s JOIN (SELECT serial_number sn, MAX(snapshot_date) last, MIN(snapshot_date) first FROM system_snapshots GROUP BY serial_number) f ON f.sn = s.serial_number AND f.last = s.snapshot_date").fetchall()
    except Exception:
        return 0
    n = 0
    for sn, js, last, first in rows:
        if not sn or sn in live or sn in have:
            continue
        try:
            d = json.loads(js or '{}')
        except Exception:
            continue
        cfg = d.get('cfg') or {}
        rec = {'serialNumber': sn, 'systemName': d.get('systemName') or cfg.get('systemName'), 'customerName': d.get('customerName'), 'platform': d.get('platform'), 'model': cfg.get('model') or d.get('model'),
               'osVersion': d.get('osVersion'), 'clusterName': cfg.get('cluster'), 'contractEndDate': d.get('contractEndDate'), 'contractActive': d.get('contractActive'),
               'riskCounts': d.get('riskCounts'), 'caseCount': d.get('caseCount'), 'watchlists': d.get('watchlists'), 'risks': [], 'cases': [], 'slim': True, 'firstHarvested': first}
        db.execute("INSERT OR IGNORE INTO wl_archive_systems (account_id, serial, system_name, customer, model, version, first_archived, last_seen, last_watchlists_json, reason, record_z) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   ('', sn, rec['systemName'], rec['customerName'], rec['model'], rec['osVersion'], _today(), last, json.dumps(sorted(set(d.get('watchlists') or []))), SLIM_REASON, zlib.compress(json.dumps(rec, default=str).encode('utf-8'), 6)))
        n += 1
    return n


def backfill_from_backups(db, backups_dir, log=print):
    """Full records for systems that are no longer reported: read the scheduled backups (newest first) and take the last full record of every serial number that is
    historical but has only a slim record (or none). Stops when every wanted serial has one. Returns the number replaced or added."""
    import glob
    import os
    import tempfile
    import zipfile
    ensure(db)
    live = {r[0] for r in db.execute("SELECT DISTINCT serial_number FROM reporting_systems")} if db.execute("SELECT name FROM sqlite_master WHERE name='reporting_systems'").fetchone() else set()
    wanted = {r[0] for r in db.execute("SELECT serial FROM wl_archive_systems WHERE reason=?", (SLIM_REASON,))} - live
    done = 0
    for z in sorted(glob.glob(os.path.join(backups_dir, '*.zip')), reverse=True):
        if not wanted:
            break
        with tempfile.TemporaryDirectory() as td:
            try:
                with zipfile.ZipFile(z) as zf:
                    name = next((n for n in zf.namelist() if n.replace(chr(92), '/').split('/')[-1] == 'aiq_cache.db'), None)
                    if not name:
                        continue
                    zf.extract(name, td)
                path = os.path.join(td, name)
                src = sqlite3.connect('file:' + path.replace(chr(92), '/') + '?mode=ro', uri=True)
            except Exception as e:
                log('skipped %s: %s' % (os.path.basename(z), str(e)[:80]))
                continue
            when = (os.path.basename(z).split('-')[2] if os.path.basename(z).count('-') >= 2 else '')
            when = '%s-%s-%s' % (when[:4], when[4:6], when[6:8]) if len(when) == 8 else _today()
            try:
                for aid, rj in src.execute("SELECT account_id, result_json FROM harvest_cache_accounts"):
                    res = json.loads(rj)
                    for s in res.get('systems') or []:
                        sn = s.get('serialNumber')
                        if sn in wanted:
                            db.execute("DELETE FROM wl_archive_systems WHERE serial=?", (sn,))
                            db.execute("INSERT INTO wl_archive_systems (account_id, serial, system_name, customer, model, version, first_archived, last_seen, last_watchlists_json, reason, record_z) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                       (aid, sn, s.get('systemName') or s.get('hostName'), s.get('customerName'), s.get('model'), s.get('osVersion') or s.get('santricityVersion') or s.get('version'), _today(), when,
                                        json.dumps(sorted({w.get('name') or str(w.get('id')) for w in _wls(res) if sn in (w.get('systemSerials') or [])})), 'no longer returned by any watchlist (full record from the backup of ' + when + ')',
                                        zlib.compress(json.dumps(s, default=str).encode('utf-8'), 6)))
                            wanted.discard(sn)
                            done += 1
                    del res
                db.commit()
            finally:
                src.close()
        log('%s: %d full records so far, %d still slim' % (os.path.basename(z), done, len(wanted)))
    return done


def summary(db):
    """Light view for the interface: watchlists with their status, and the archived systems without their records."""
    ensure(db)
    live = _hidden(db)
    wl = []
    for aid, wid, nm, lvl, first, last, st, ret, ser in db.execute("SELECT account_id, wl_id, name, level, first_seen, last_seen, status, retired_at, serials_json FROM wl_register ORDER BY (status='retired') DESC, retired_at DESC, name"):
        serials = json.loads(ser or '[]')
        wl.append({'accountId': aid, 'id': wid, 'name': nm, 'level': lvl, 'firstSeen': first, 'lastSeen': last, 'status': st, 'retiredAt': ret, 'systems': len(serials)})   # the member list stays in the database: the page only needs the count
    sy = []
    for aid, sn, nm, cu, mo, ve, fa, ls, wls, rs in db.execute("SELECT account_id, serial, system_name, customer, model, version, first_archived, last_seen, last_watchlists_json, reason FROM wl_archive_systems ORDER BY customer, system_name"):
        if sn in live:
            continue   # reported again, by any account
        sy.append({'accountId': aid, 'serial': sn, 'name': nm, 'customer': cu, 'model': mo, 'version': ve, 'archivedOn': fa, 'lastSeen': ls, 'watchlists': json.loads(wls or '[]'), 'reason': rs})
    ret = []
    for sn, ro, nm, cu, mo, ve, fa, ls, wls in db.execute("SELECT serial, returned_on, system_name, customer, model, version, first_archived, last_seen, last_watchlists_json FROM wl_returned ORDER BY returned_on DESC, customer, system_name"):
        if sn not in live:
            continue   # dropped out again: it is in the archive list with its newer record
        try:
            first, last, cnt = db.execute("SELECT MIN(snapshot_date), MAX(snapshot_date), COUNT(*) FROM system_snapshots WHERE serial_number=?", (sn,)).fetchone()
        except Exception:
            first = last = cnt = None
        ret.append({'serial': sn, 'name': nm, 'customer': cu, 'model': mo, 'returnedOn': ro, 'archivedOn': fa, 'lastSeenBefore': ls, 'watchlists': json.loads(wls or '[]'), 'firstMonitored': first, 'snapshots': cnt or 0})
    return {'watchlists': wl, 'systems': sy, 'returned': ret, 'activeSystems': len(live), 'slim': sum(1 for x in sy if x['reason'] == SLIM_REASON)}


def record(db, serial, account_id=None):
    ensure(db)
    q, a = "SELECT record_z, last_seen, first_archived FROM wl_archive_systems WHERE serial=?", [serial]
    if account_id:
        q += " AND account_id=?"; a.append(account_id)
    r = db.execute(q, a).fetchone()
    if not r:   # a system that came back: the record it had before the gap
        r = db.execute("SELECT record_z, last_seen, first_archived FROM wl_returned WHERE serial=? ORDER BY returned_on DESC", (serial,)).fetchone()
    if not r:
        return None
    rec = json.loads(zlib.decompress(r[0]).decode('utf-8'))
    rec['archived'] = True
    rec['archivedAsOf'] = r[1] or r[2]
    return rec


def all_records(db, customers=None):
    """Every archived record, or only those of the named customers (the interface loads a historical customer when it is opened, not the whole archive)."""
    ensure(db)
    live = _hidden(db)
    out = []
    sql, args = "SELECT record_z, last_seen, first_archived, serial FROM wl_archive_systems", []
    if customers is not None:
        names = [c for c in customers if c]
        if not names:
            return out
        sql += " WHERE customer IN (%s)" % ",".join("?" * len(names)); args = names
    for blob, ls, fa, sn in db.execute(sql, args):
        if sn in live:
            continue
        rec = json.loads(zlib.decompress(blob).decode('utf-8'))
        rec['archived'] = True
        rec['archivedAsOf'] = ls or fa
        out.append(rec)
    return out


def bootstrap(db_path, old_db_path, old_date=None):
    """One-off: compare the harvests held in an older copy of the cache with the current ones, per account (used when the watchlists were changed before this
    module existed). Returns one result per account."""
    new = sqlite3.connect(db_path, timeout=60)
    old = sqlite3.connect('file:' + old_db_path + '?mode=ro', uri=True)
    res = {}
    try:
        olds = {a: (json.loads(j), h) for a, j, h in old.execute("SELECT account_id, result_json, harvested_at FROM harvest_cache_accounts")}
        news = {aid: (json.loads(j), h) for aid, j, h in new.execute("SELECT account_id, result_json, harvested_at FROM harvest_cache_accounts")}
        serials = {aid: {s.get('serialNumber') for s in (r.get('systems') or []) if s.get('serialNumber')} for aid, (r, _h) in news.items()}
        for aid, (nr, h) in news.items():
            if aid not in olds:
                continue
            o, oh = olds[aid]
            others = set().union(*[v for k, v in serials.items() if k != aid]) if len(serials) > 1 else set()
            res[aid] = update(new, aid, o, nr, when=(h or '')[:10] or None, old_when=old_date or (oh or '')[:10] or None, others=others)
        new.commit()
    finally:
        new.close(); old.close()
    return res


if __name__ == '__main__':
    if len(sys.argv) >= 4 and sys.argv[1] == 'bootstrap':
        print(json.dumps(bootstrap(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None), indent=1))
    elif len(sys.argv) >= 3 and sys.argv[1] == 'backfill-backups':
        _db = sqlite3.connect(sys.argv[2], timeout=60)
        print(backfill_from_backups(_db, sys.argv[3] if len(sys.argv) > 3 else 'backups'))
        _db.commit(); _db.close()
    else:
        print('usage: python tools/watchlist_archive.py backfill-backups <cache.db> [backups dir] | bootstrap <current cache.db> <older cache copy.db> [old date]')
