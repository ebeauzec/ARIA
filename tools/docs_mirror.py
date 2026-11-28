"""Documentation mirror: a local, searchable copy of the public NetApp documentation pages the library works from.

    python tools/docs_mirror.py status                       what is mirrored and what is still due
    python tools/docs_mirror.py crawl [--max N] [--minutes M] [--sections a,b]   read due pages politely, resumable
    python tools/docs_mirror.py list-sections                the sections the crawl covers

Why: the reference updater reads about 620 chosen pages; the section sitemaps list about 66,000 (data/library_sitemap_state.json, with each page's last-modified
date). A full-text copy of the current-release pages lets the finder and the parsers work offline, with the exact text in hand, and makes change detection cheap: a page
is read again only when its sitemap date is newer than the one stored. Public pages only (docs.netapp.com/us-en, no sign-in; robots.txt blocks only /test/, /demo/ and
the translated sites). The versioned archives (ontap-cli-9161, ontap-ems-9151, storagegrid-117, ...) repeat the current pages and are left out.

The mirror is a private working copy in data/docs_mirror.db (git-ignored, never shipped in the seed pack, never quoted in a deliverable: documents cite and link).
"""
import json
import os
import re
import sqlite3
import sys
import time
import zlib
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import library_updater as lu  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
DB_NAME = 'docs_mirror.db'
STATUS_NAME = 'docs_mirror_status.json'
RATE_SECONDS = 1.0                 # between two page requests
MAX_FAILS_IN_A_ROW = 6             # stop the run: the site or the network is not answering
SKIP_PAGE = re.compile(r'^(?:index|sidebar|lang-dropdown|pdf-entries|legal-notices)\b|(?:^|/)(?:test|demo)/', re.I)
VERSIONED = re.compile(r'^(?:ontap-cli|ontap-ems)-\d+$|-(?:\d{3,4})$|^snapcenter-60$|^active-iq-unified-manager-\d+$|^astra-.*-\d{4}$')
FIRST = ['ontap-metrocluster', 'ontap-systems', 'ontap-systems-switches', 'ontap-systems-upgrade', 'ontap', 'asa-r2', 'e-series-santricity', 'storagegrid', 'storagegrid-appliances',
         'ontap-sanhost', 'ontap-apps-dbs', 'ontap-mediator', 'ontap-select', 'ontap-afx']   # the sections the findings and procedures draw on come first


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def connect(base_dir):
    con = sqlite3.connect(os.path.join(base_dir, 'data', DB_NAME))
    con.execute('create table if not exists pages (url text primary key, section text, page text, lastmod text, fetched_at text, title text, bytes integer, '
                'status text, fails integer default 0, body blob)')
    con.execute('create index if not exists pages_section on pages(section)')
    return con


def sections_in_scope(base_dir, only=None):
    """{section: {page: lastmod}} for the current-release sections (or the named ones)."""
    try:
        with open(os.path.join(base_dir, 'data', 'library_sitemap_state.json'), encoding='utf-8') as fh:
            secs = json.load(fh).get('sections') or {}
    except (OSError, ValueError):
        return {}
    keep = {k: v for k, v in secs.items() if (k in only if only else not VERSIONED.search(k))}
    return dict(sorted(keep.items(), key=lambda kv: (FIRST.index(kv[0]) if kv[0] in FIRST else len(FIRST), kv[0])))


def due(con, secs):
    """Pages to read, in order: never read first, then those whose sitemap date is newer than the stored one."""
    have = {u: (lm, st) for u, lm, st in con.execute('select url, lastmod, status from pages')}
    new, stale = [], []
    for sec, pages in secs.items():
        for page, lm in pages.items():
            if not page.endswith('.html') or SKIP_PAGE.search(page):
                continue
            url = f'https://docs.netapp.com/us-en/{sec}/{page}'
            h = have.get(url)
            if h is None:
                new.append((sec, page, url, lm))
            elif str(lm or '') > str(h[0] or '') and h[1] != 'gated':
                stale.append((sec, page, url, lm))
    return new + stale


def crawl(base_dir, fetch=None, max_pages=200, minutes=None, only=None, sleep=time.sleep, log=print):
    """Read due pages until the page budget or the time budget is used. Safe to stop at any time: every page is committed as it is read."""
    fetch = fetch or lu.http_get
    con = connect(base_dir)
    work = due(con, sections_in_scope(base_dir, set(only) if only else None))
    t0, done, failed_row, errors = time.time(), 0, 0, 0
    for sec, page, url, lm in work:
        if done >= max_pages or (minutes and time.time() - t0 > minutes * 60) or failed_row >= MAX_FAILS_IN_A_ROW:
            break
        if done or failed_row:
            sleep(RATE_SECONDS)
        html, err = fetch(url)
        if err or not html:
            failed_row += 1
            errors += 1
            con.execute('insert into pages(url, section, page, lastmod, fetched_at, status, fails) values (?,?,?,?,?,?,1) on conflict(url) do update set fails = fails + 1, fetched_at = excluded.fetched_at, status = ?',
                        (url, sec, page, '', _now(), 'error: ' + str(err)[:60], 'error: ' + str(err)[:60]))
            con.commit()
            done += 1
            continue
        failed_row = 0
        title, text = lu.html_to_text(html)
        status = 'ok' if len(text) >= 200 else 'gated'
        con.execute('insert or replace into pages(url, section, page, lastmod, fetched_at, title, bytes, status, fails, body) values (?,?,?,?,?,?,?,?,0,?)',
                    (url, sec, page, lm, _now(), (title or '')[:200], len(text), status, zlib.compress(text.encode('utf-8'), 6) if status == 'ok' else None))
        done += 1
        if done % 25 == 0:
            con.commit()
            log(f'  [MIRROR] {done} page(s) read, {len(work) - done} left')
    con.commit()
    rep = {'at': _now(), 'read': done, 'errors': errors, 'left': max(0, len(work) - done), 'stoppedEarly': failed_row >= MAX_FAILS_IN_A_ROW}
    con.close()
    _write_status(base_dir, rep)
    return rep


def text_of(base_dir, url):
    con = connect(base_dir)
    try:
        r = con.execute('select body from pages where url = ? and status = ?', (url, 'ok')).fetchone()
    finally:
        con.close()
    return zlib.decompress(r[0]).decode('utf-8') if r and r[0] else ''


def status(base_dir):
    con = connect(base_dir)
    secs = sections_in_scope(base_dir)
    total = sum(1 for s, p in ((s, p) for s, ps in secs.items() for p in ps) if p.endswith('.html') and not SKIP_PAGE.search(p))
    row = con.execute("select count(*), sum(case when status='ok' then 1 else 0 end), sum(case when status='gated' then 1 else 0 end), sum(case when status like 'error%' then 1 else 0 end), "
                      "coalesce(sum(bytes),0), coalesce(sum(length(body)),0) from pages").fetchone()
    left = len(due(con, secs))
    con.close()
    last = {}
    try:
        with open(os.path.join(base_dir, 'data', STATUS_NAME), encoding='utf-8') as fh:
            last = json.load(fh)
    except (OSError, ValueError):
        pass
    return {'inScope': total, 'mirrored': row[1] or 0, 'gated': row[2] or 0, 'errors': row[3] or 0, 'due': left, 'textMB': round(row[4] / 1e6, 1), 'storedMB': round(row[5] / 1e6, 1), 'lastRun': last}


def _write_status(base_dir, rep):
    tmp = os.path.join(base_dir, 'data', STATUS_NAME + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(rep, fh, indent=1)
    os.replace(tmp, os.path.join(base_dir, 'data', STATUS_NAME))


def summary(st):
    return (f"Documentation mirror: {st['mirrored']} of {st['inScope']} current pages read ({st['storedMB']} MB stored), {st['due']} due"
            + (f", {st['gated']} not public" if st['gated'] else '') + (f", {st['errors']} unreadable" if st['errors'] else '') + '.')


def main(argv=None):
    a = list(argv if argv is not None else sys.argv[1:])
    cmd = a[0] if a else 'status'

    def opt(name, default=None):
        return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else default
    if cmd == 'status':
        print(summary(status(ROOT)))
        return 0
    if cmd == 'list-sections':
        for s, p in sections_in_scope(ROOT).items():
            print(f'{s}: {len(p)} pages')
        return 0
    if cmd == 'crawl':
        only = opt('--sections')
        r = crawl(ROOT, max_pages=int(opt('--max', 200)), minutes=float(opt('--minutes')) if opt('--minutes') else None, only=only.split(',') if only else None)
        print(r)
        print(summary(status(ROOT)))
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
