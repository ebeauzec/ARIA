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
import urllib.parse
import zlib
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import library_updater as lu  # noqa: E402
import page_parser as pp  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
DB_NAME = 'docs_mirror.db'
STATUS_NAME = 'docs_mirror_status.json'
REQUEST_GAP = 0.5                  # seconds between two request starts, over all workers (about 2.5 pages a second)
COOLDOWN_MINUTES = 90               # after the site answers 403 or 429 the crawl does not start again for this long
MAX_FAILS_IN_A_ROW = 6             # stop the run: the site or the network is not answering
SKIP_PAGE = re.compile(r'^(?:index|sidebar|lang-dropdown|pdf-entries|legal-notices)\b|(?:^|/)(?:test|demo)/', re.I)
VERSIONED = re.compile(r'^(?:ontap-cli|ontap-ems)-\d+$|-(?:\d{3,4})$|^snapcenter-60$|^active-iq-unified-manager-\d+$|^astra-.*-\d{4}$')
FIRST = ['ontap-metrocluster', 'ontap-systems', 'ontap-systems-switches', 'ontap-systems-upgrade', 'ontap', 'asa-r2', 'e-series-santricity', 'storagegrid', 'storagegrid-appliances',
         'ontap-restapi', 'ontap-automation', 'digital-advisor-automation', 'active-iq', 'e-series', 'e-series-cli', 'element-software', 'storagegrid-enable', 'snapcenter-cmdlets',
         'workflow-automation', 'trident',   # the API and automation references
         'ontap-sanhost', 'ontap-apps-dbs', 'ontap-mediator', 'ontap-select', 'ontap-afx']   # the sections the findings and procedures draw on come first


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def connect(base_dir):
    con = sqlite3.connect(os.path.join(base_dir, 'data', DB_NAME), timeout=120)   # a status check or a test reading the file must not stop a running crawl
    con.execute('pragma journal_mode=wal')
    con.execute('create table if not exists pages (url text primary key, section text, page text, lastmod text, fetched_at text, title text, bytes integer, '
                'status text, fails integer default 0, body blob)')
    con.execute('create index if not exists pages_section on pages(section)')
    if 'struct' not in [r[1] for r in con.execute('pragma table_info(pages)')]:
        con.execute('alter table pages add column struct blob')   # the parsed procedure (tools/page_parser.py), zlib JSON
    con.execute('create virtual table if not exists pages_fts using fts5(title, text, url unindexed, section unindexed, tokenize="porter unicode61")')
    return con


def reindex(con, url=None):
    """(Re)build the full-text rows from the stored pages: one page, or every page that has none."""
    if url:
        con.execute('delete from pages_fts where url = ?', (url,))
        rows = con.execute("select url, title, section, body from pages where url = ? and status = 'ok'", (url,)).fetchall()
    else:
        rows = con.execute("select url, title, section, body from pages where status = 'ok' and url not in (select url from pages_fts)").fetchall()
    for u, ti, sec, body in rows:
        con.execute('insert into pages_fts(title, text, url, section) values (?,?,?,?)', (ti or '', zlib.decompress(body).decode('utf-8'), u, sec))
    con.commit()
    return len(rows)


def sections_in_scope(base_dir, only=None, versions=True):
    """{section: {page: lastmod}} for the current-release sections and, after them, the archived versions of a section (or the named ones)."""
    try:
        with open(os.path.join(base_dir, 'data', 'library_sitemap_state.json'), encoding='utf-8') as fh:
            secs = json.load(fh).get('sections') or {}
    except (OSError, ValueError):
        return {}
    keep = {k: v for k, v in secs.items() if (k in only if only else (versions or not VERSIONED.search(k)))}
    # the current release of every section first (the sections findings and procedures draw on at the very front), the archived versions of a section after all of them
    return dict(sorted(keep.items(), key=lambda kv: (bool(VERSIONED.search(kv[0])), FIRST.index(kv[0]) if kv[0] in FIRST else len(FIRST), kv[0])))


KB_HOST = 'kb.netapp.com'
KB_SITEMAPS = ('https://kb.netapp.com/sitemap_0.xml', 'https://kb.netapp.com/sitemap_1.xml')
KB_STATE = 'kb_sitemap.json'
KB_MAX_AGE_H = 20
KB_SIGN_IN = 'Sign in to view the entire content'


def _big_get(url, timeout=120):
    """A large public file (a knowledge base sitemap is 10 MB): (text, error)."""
    import gzip
    import urllib.request
    try:
        rq = urllib.request.Request(url, headers={'User-Agent': lu.UA, 'Accept-Encoding': 'gzip'})
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            raw = r.read()
            if r.headers.get('Content-Encoding') == 'gzip':
                raw = gzip.decompress(raw)
        return raw.decode('utf-8', errors='replace'), None
    except Exception as e:
        return None, f'{type(e).__name__}: {str(e)[:80]}'


def kb_pages(base_dir, fetch=None, now=None):
    """{url: lastmod} of the public knowledge base articles, from kb.netapp.com's own sitemaps (kept a day in data/kb_sitemap.json). The site lists them for search engines
    and its robots.txt has no rule. Only the address list is read here; each article is read by the crawl, one request at a time, at the same slow pace as the documentation."""
    fetch = fetch or _big_get
    path = os.path.join(base_dir, 'data', KB_STATE)
    cur = {}
    try:
        with open(path, encoding='utf-8') as fh:
            cur = json.load(fh)
    except (OSError, ValueError):
        pass
    now = now or datetime.now(timezone.utc)
    try:
        age = (now - datetime.fromisoformat(cur.get('fetchedAt', '2000-01-01T00:00:00+00:00'))).total_seconds() / 3600
    except ValueError:
        age = 10 ** 6
    if cur.get('urls') and age < KB_MAX_AGE_H:
        return cur['urls']
    urls = {}
    for sm in KB_SITEMAPS:
        text, err = fetch(sm)
        if not text:
            return cur.get('urls') or {}      # keep the last list when the sitemap cannot be read
        for m in re.finditer(r'<loc>([^<]+)</loc>(?:\s*<lastmod>([^<]*)</lastmod>)?', text):
            u = m.group(1).strip()
            if urllib.parse.urlsplit(u).netloc.lower() == KB_HOST and u.count('/') >= 4:   # article pages, not the area hubs
                urls[u] = m.group(2) or ''
    if urls:
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'fetchedAt': now.isoformat(timespec='seconds'), 'urls': urls}, fh)
    return urls or cur.get('urls') or {}


def kb_cached(base_dir):
    """The kept knowledge base address list, with no request (a status check never reads the site)."""
    try:
        with open(os.path.join(base_dir, 'data', KB_STATE), encoding='utf-8') as fh:
            return json.load(fh).get('urls') or {}
    except (OSError, ValueError):
        return {}


def kb_extract(html):
    """(title, text, status, record) of a knowledge base article page. The article is shown in full, or only its public part (applies to, description, tags) with a
    'Sign in to view the entire content' notice: that part is kept as a summary, never anything behind the sign-in."""
    title = ''
    m = re.search(r'<title>(.*?)</title>', html, re.S)
    if m:
        title = re.sub(r'\s*-\s*NetApp Knowledge Base\s*$', '', __import__('html').unescape(m.group(1)).strip())
    meta = {}
    m = re.search(r'application/ld\+json[^>]*>(\{.*?\})</script>', html, re.S)
    if m:
        try:
            d = json.loads(m.group(1))
            meta = {'published': str(d.get('datePublished', ''))[:10], 'modified': str(d.get('dateModified', ''))[:10], 'description': d.get('description', '')}
        except ValueError:
            pass
    i = html.find('mt-content-container')
    seg = html[i:] if i >= 0 else ''
    j = seg.find('Back to top')
    seg = seg[:j] if j > 0 else seg[:60000]
    seg = re.sub(r'<script.*?</script>|<style.*?</style>', '', seg, flags=re.S)
    seg = re.sub(r'</(?:p|div|li|tr|h\d|br)>|<br\s*/?>', '\n', seg)
    text = __import__('html').unescape(re.sub(r'<[^>]+>', ' ', seg)).replace('\xa0', ' ')
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\s*\n\s*', '\n', text).strip()
    text = re.sub(r'^mt-content-container"?>?\s*', '', text)
    gated = KB_SIGN_IN in text
    if gated:
        text = text.split(KB_SIGN_IN)[0].strip()
        text = re.sub(r'\s*SIGN IN\s*$', '', text).strip()
    tags = re.findall(r'^\s*(\d{5,8}|[A-Z][A-Za-z0-9 .&/-]{2,40})\s*$', html[html.find('Tags'):html.find('Tags') + 600] if 'Tags' in html else '', re.M)
    rec = {'kind': 'kb', 'title': title, 'gated': gated, 'stepCount': 0, 'sections': [], 'commands': [], **meta}
    if len(text) < 40 and not meta.get('description'):
        return title, '', 'gated', rec
    if meta.get('description') and meta['description'] not in text:
        text = (text + '\n' + meta['description']).strip()
    return title, text, ('summary' if gated else 'ok'), rec


def due(con, secs, kb=None):
    """Pages to read, in order: never read first, then those whose sitemap date is newer than the stored one."""
    have = {u: (lm, st, sc) for u, lm, st, sc in con.execute('select url, lastmod, status, struct is not null from pages')}
    new, stale = [], []
    for url, lm in sorted((kb or {}).items(), key=lambda kv: kv[0]):
        h = have.get(url)
        if h is None:
            new.append(('kb', url.split('/', 3)[3], url, lm))
        elif str(lm or '') > str(h[0] or '') and h[1] not in ('gated',):
            stale.append(('kb', url.split('/', 3)[3], url, lm))
    kb_new, kb_stale = new, stale
    new, stale = [], []
    for sec, pages in secs.items():
        for page, lm in pages.items():
            if not page.endswith('.html') or SKIP_PAGE.search(page):
                continue
            url = f'https://docs.netapp.com/us-en/{sec}/{page}'
            h = have.get(url)
            if h is None:
                new.append((sec, page, url, lm))
            elif (str(lm or '') > str(h[0] or '') or (h[1] == 'ok' and not h[2])) and h[1] != 'gated':
                stale.append((sec, page, url, lm))
    return new + stale + kb_new + kb_stale      # the documentation first, then the knowledge base


_conn = __import__('threading').local()


def keepalive_get(url, timeout=25, max_bytes=lu.MAX_BYTES):
    """(text, error) like library_updater.http_get, but each worker keeps one connection to docs.netapp.com open and sends its requests down it. A new connection
    costs a TLS handshake (most of the 0.7 s a page took), and the site slows or refuses many new connections at once; one connection per worker avoids both."""
    import gzip
    import http.client
    import io
    import ssl
    p = urllib.parse.urlsplit(url)
    if p.scheme != 'https' or p.netloc.lower() not in ('docs.netapp.com', KB_HOST):
        return lu.http_get(url)
    host = p.netloc.lower()
    pool = getattr(_conn, 'pool', None)
    if pool is None:
        pool = _conn.pool = {}
    for attempt in (0, 1):
        c = pool.get(host)
        try:
            if c is None:
                c = pool[host] = http.client.HTTPSConnection(p.netloc, timeout=timeout, context=ssl.create_default_context())
            c.request('GET', p.path + ('?' + p.query if p.query else ''), headers={'User-Agent': lu.UA, 'Accept': 'text/html,application/xhtml+xml', 'Accept-Encoding': 'gzip', 'Connection': 'keep-alive'})
            r = c.getresponse()
            raw = r.read(max_bytes + 1)
            if r.status != 200:
                if r.getheader('Connection', '').lower() == 'close':
                    c.close()
                    pool.pop(host, None)
                return None, f'HTTP {r.status}'
            if r.getheader('Content-Encoding') == 'gzip':
                raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read(max_bytes + 1)
            if len(raw) > max_bytes:
                return None, 'page larger than %.1f MB' % (max_bytes / 1e6)
            return raw.decode(r.headers.get_content_charset() or 'utf-8', errors='replace'), None
        except Exception as e:   # the server closed an idle connection, or a network error: reconnect once, then report
            try:
                if c is not None:
                    c.close()
            except Exception:
                pass
            pool.pop(host, None)
            if attempt:
                return None, f'{type(e).__name__}: {str(e)[:80]}'
    return None, 'no answer'


def _stay_awake(on):
    """While a crawl runs, ask Windows not to idle-sleep (ES_CONTINUOUS | ES_SYSTEM_REQUIRED); released when the run ends. Other systems: nothing to do here."""
    if sys.platform != 'win32':
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 if on else 0))
    except Exception:
        pass


def _pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return True            # an older status record has no process number: judge by its age alone
    if sys.platform == 'win32':
        try:
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)     # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            code = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            return code.value == 259     # STILL_ACTIVE
        except Exception:
            return True
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _another_crawl_running(base_dir, max_age_s=180):
    """True when a crawl wrote its status within the last few minutes with running set: two crawls at once would double the request rate the site accepts."""
    try:
        with open(os.path.join(base_dir, 'data', 'docs_mirror_status.json'), encoding='utf-8') as fh:
            st = json.load(fh)
        at = datetime.fromisoformat(str(st.get('at')).replace('Z', '+00:00'))
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        return bool(st.get('running')) and (datetime.now(timezone.utc) - at).total_seconds() < max_age_s and _pid_alive(st.get('pid')) and st.get('pid') != os.getpid()
    except Exception:
        return False


def crawl(base_dir, fetch=None, max_pages=200, minutes=None, only=None, sleep=time.sleep, log=print, workers=2, gap=None, ramp=False, ramp_every=100, kb=None):
    """Read due pages until the page budget or the time budget is used. Safe to stop at any time: every page is committed as it is read.
    A few workers read at once but a new request starts at most every REQUEST_GAP seconds in all, so the site sees a slow steady trickle."""
    import threading
    from concurrent.futures import ThreadPoolExecutor
    kb = (fetch is None) if kb is None else kb      # a test double for `fetch` reads no knowledge base unless asked
    fetch = fetch or keepalive_get
    wait_min = cooldown_left(base_dir)
    if wait_min > 0:
        return {'at': _now(), 'read': 0, 'errors': 0, 'left': None, 'blocked': True, 'cooldownMinutes': wait_min}
    if _another_crawl_running(base_dir):
        return {'at': _now(), 'read': 0, 'errors': 0, 'left': None, 'skipped': 'another crawl is running'}
    con = connect(base_dir)
    kb_urls = kb_pages(base_dir) if kb and (not only or 'kb' in only) else {}
    everything = due(con, sections_in_scope(base_dir, set(only) if only else None) if not only or only - {'kb'} else {}, kb_urls)
    work = everything[:max_pages]
    t0, done, errors, bad_row, blocked = time.time(), 0, 0, [0], []
    gate, last = threading.Lock(), [0.0]

    limit = [min(workers, 2) if ramp else workers]     # readers allowed at once: starts at 2 and rises one at a time while the site answers cleanly
    active, cv = [0], threading.Condition()

    def get(item):
        with cv:
            while active[0] >= limit[0]:
                cv.wait(1.0)
            active[0] += 1
        try:
            return _get(item)
        finally:
            with cv:
                active[0] -= 1
                cv.notify_all()

    def _get(item):
        with gate:                                   # pace the starts of requests
            wait = last[0] + (REQUEST_GAP if gap is None else gap) - time.time()
            if wait > 0:
                sleep(wait)
            last[0] = time.time()
        if bad_row[0] >= MAX_FAILS_IN_A_ROW or (minutes and time.time() - t0 > minutes * 60):
            return item, None, 'skipped'
        html, err = fetch(urllib.parse.quote(item[2], safe=':/?&=%#'))
        if err and (str(err).startswith('HTTP 403') or str(err).startswith('HTTP 429')):
            bad_row[0] = 10 ** 6      # the site is refusing us: stop at once, do not try other ways
            blocked.append(str(err))
        else:
            bad_row[0] = bad_row[0] + 1 if (err or not html) else 0
            if err and limit[0] > 1:
                limit[0] -= 1          # a slow or failing answer: one reader fewer
        return item, html, err

    _stay_awake(True)
    ex = ThreadPoolExecutor(max_workers=workers)
    try:
        for (sec, page, url, lm), html, err in ex.map(get, work):
                if err == 'skipped':
                    continue
                if err or not html:
                    errors += 1
                    con.execute('insert into pages(url, section, page, lastmod, fetched_at, status, fails) values (?,?,?,?,?,?,1) on conflict(url) do update set fails = fails + 1, fetched_at = excluded.fetched_at, status = ?',
                                (url, sec, page, '', _now(), 'error: ' + str(err)[:60], 'error: ' + str(err)[:60]))
                else:
                    if sec == 'kb':
                        title, text, status, rec = kb_extract(html)
                        struct = zlib.compress(json.dumps(rec, ensure_ascii=False).encode('utf-8'), 6)
                    else:
                        title, text = lu.html_to_text(html)
                        status = 'ok' if len(text) >= 200 else 'gated'
                        try:
                            struct = zlib.compress(json.dumps(pp.parse(html), ensure_ascii=False).encode('utf-8'), 6) if status == 'ok' else None
                        except Exception:   # a page the parser cannot read keeps its text; it is not a procedure
                            struct = zlib.compress(b'{"stepCount": 0, "sections": [], "commands": [], "error": true}')
                    keep = status in ('ok', 'summary')
                    con.execute('insert or replace into pages(url, section, page, lastmod, fetched_at, title, bytes, status, fails, body, struct) values (?,?,?,?,?,?,?,?,0,?,?)',
                                (url, sec, page, lm, _now(), (title or '')[:200], len(text), status, zlib.compress(text.encode('utf-8'), 6) if keep else None, struct))
                    if keep:
                        con.execute('delete from pages_fts where url = ?', (url,))
                        con.execute('insert into pages_fts(title, text, url, section) values (?,?,?,?)', ((title or '')[:200], text, url, sec))
                done += 1
                if ramp and done % ramp_every == 0 and limit[0] < workers and not blocked and bad_row[0] == 0:
                    limit[0] += 1
                    log(f'  [MIRROR] {limit[0]} reader(s)')
                if done % 25 == 0:
                    con.commit()
                    _write_status(base_dir, {'at': _now(), 'read': done, 'errors': errors, 'left': len(everything) - done, 'running': True, 'readers': limit[0], 'pid': os.getpid()})
                    if done % 250 == 0:
                        log(f'  [MIRROR] {done} page(s) read, {len(work) - done} left')
    finally:
        ex.shutdown(wait=False, cancel_futures=True)   # an error while storing must not leave the pool reading the whole site for nothing
    _stay_awake(False)
    con.commit()
    rep = {'at': _now(), 'read': done, 'errors': errors, 'left': max(0, len(everything) - done), 'stoppedEarly': bad_row[0] >= MAX_FAILS_IN_A_ROW}
    if blocked:
        rep.update({'blocked': True, 'blockedAt': _now(), 'why': blocked[0]})
    con.close()
    _write_status(base_dir, rep)
    return rep


def struct_of(base_dir, url):
    """The parsed procedure of a mirrored page, or None."""
    con = connect(base_dir)
    try:
        r = con.execute('select struct from pages where url = ?', (url,)).fetchone()
    finally:
        con.close()
    return json.loads(zlib.decompress(r[0]).decode('utf-8')) if r and r[0] else None


def text_of(base_dir, url):
    con = connect(base_dir)
    try:
        r = con.execute('select body from pages where url = ? and status in (?, ?)', (url, 'ok', 'summary')).fetchone()
    finally:
        con.close()
    return zlib.decompress(r[0]).decode('utf-8') if r and r[0] else ''


def status(base_dir):
    con = connect(base_dir)
    secs = sections_in_scope(base_dir)
    kb = kb_cached(base_dir)
    total = sum(1 for s, p in ((s, p) for s, ps in secs.items() for p in ps) if p.endswith('.html') and not SKIP_PAGE.search(p)) + len(kb)
    row = con.execute("select count(*), sum(case when status='ok' then 1 else 0 end), sum(case when status='gated' then 1 else 0 end), sum(case when status like 'error%' then 1 else 0 end), "
                      "coalesce(sum(bytes),0), coalesce(sum(length(body)),0) from pages where section != 'aiq-graphql'").fetchone()
    left = len(due(con, secs, kb))
    kbn = con.execute("select count(*), sum(case when status = 'ok' then 1 else 0 end) from pages where section = 'kb'").fetchone()
    api = con.execute("select count(*) from pages where section = 'aiq-graphql'").fetchone()[0]
    con.close()
    last = {}
    try:
        with open(os.path.join(base_dir, 'data', STATUS_NAME), encoding='utf-8') as fh:
            last = json.load(fh)
    except (OSError, ValueError):
        pass
    return {'inScope': total, 'mirrored': row[1] or 0, 'gated': row[2] or 0, 'errors': row[3] or 0, 'due': left, 'textMB': round(row[4] / 1e6, 1), 'storedMB': round(row[5] / 1e6, 1), 'lastRun': last, 'activeIqApiPages': api, 'kbArticles': kbn[0] or 0, 'kbInFull': kbn[1] or 0, 'kbListed': len(kb)}


def cooldown_left(base_dir):
    """Minutes still to wait after the site refused us (403 or 429); 0 when the crawl may run."""
    try:
        with open(os.path.join(base_dir, 'data', STATUS_NAME), encoding='utf-8') as fh:
            st = json.load(fh)
        at = datetime.fromisoformat(st.get('blockedAt') or '')
    except (OSError, ValueError, TypeError):
        return 0
    left = COOLDOWN_MINUTES - (datetime.now(timezone.utc) - at).total_seconds() / 60
    return max(0, int(left) + 1) if left > 0 else 0


def _write_status(base_dir, rep):
    tmp = os.path.join(base_dir, 'data', STATUS_NAME + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(rep, fh, indent=1)
    os.replace(tmp, os.path.join(base_dir, 'data', STATUS_NAME))


def summary(st):
    return (f"Documentation mirror: {st['mirrored']} of {st['inScope']} pages read, documentation, archived versions and knowledge base ({st['storedMB']} MB stored), {st['due']} due"
            + (f", {st['gated']} not public" if st['gated'] else '') + (f", {st['errors']} unreadable" if st['errors'] else '') + (f"; {st['activeIqApiPages']} Active IQ API pages from the Apollo schema" if st.get('activeIqApiPages') else '') + (f"; {st['kbArticles']} knowledge base articles read ({st['kbInFull']} in full, the rest public summary only) of {st['kbListed']} listed" if st.get('kbListed') else '') + '.')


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
        r = crawl(ROOT, max_pages=int(opt('--max', 200)), workers=int(opt('--workers', 2)), ramp='--ramp' in a, ramp_every=int(opt('--ramp-every', 100)), gap=float(opt('--gap')) if opt('--gap') else None, minutes=float(opt('--minutes')) if opt('--minutes') else None, only=only.split(',') if only else None)
        print(r)
        print(summary(status(ROOT)))
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
