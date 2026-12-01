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
VERSIONED = re.compile(r'^(?:ontap-cli|ontap-ems)-\d+$|-(?:\d{3,4})$|-\d{2,4}-relnotes$|^hci\d+$|^snapcenter-60$|^active-iq-unified-manager-\d+$|^astra-.*-\d{4}$')
FIRST = ['ontap-metrocluster', 'ontap-systems', 'ontap-systems-switches', 'ontap-systems-upgrade', 'ontap', 'asa-r2', 'e-series-santricity', 'storagegrid', 'storagegrid-appliances',
         'ontap-restapi', 'ontap-automation', 'digital-advisor-automation', 'active-iq', 'e-series', 'e-series-cli', 'element-software', 'storagegrid-enable', 'snapcenter-cmdlets',
         'workflow-automation', 'trident',   # the API and automation references
         'ontap-sanhost', 'ontap-apps-dbs', 'ontap-mediator', 'ontap-select', 'ontap-afx']   # the sections the findings and procedures draw on come first


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


_RID_CHECKED = set()

def connect(base_dir):
    con = sqlite3.connect(os.path.join(base_dir, 'data', DB_NAME), timeout=120)   # a status check or a test reading the file must not stop a running crawl
    con.execute('pragma journal_mode=wal')
    con.execute('create table if not exists pages (url text primary key, section text, page text, lastmod text, fetched_at text, title text, bytes integer, '
                'status text, fails integer default 0, body blob)')
    con.execute('create index if not exists pages_section on pages(section)')
    if 'struct' not in [r[1] for r in con.execute('pragma table_info(pages)')]:
        con.execute('alter table pages add column struct blob')   # the parsed procedure (tools/page_parser.py), zlib JSON
    con.execute('create virtual table if not exists pages_fts using fts5(title, text, url unindexed, section unindexed, tokenize="porter unicode61")')
    # the address column of the search index is not indexed: a delete by address read the whole index (47 s on 130,000 pages). This table gives the row number of a page's search row.
    con.execute('create table if not exists fts_rowid(url text primary key, rid integer)')
    # fill the row map once per process, and only when it is short of the search rows themselves (a page the search does not hold, such as a summary, must not make every connect read the whole index again)
    if base_dir not in _RID_CHECKED:
        _RID_CHECKED.add(base_dir)
        if (con.execute('select count(*) from fts_rowid').fetchone()[0] or 0) < (con.execute('select count(*) from pages_fts_docsize').fetchone()[0] or 0) * 0.9:
            con.execute('insert or replace into fts_rowid(url, rid) select url, rowid from pages_fts')
            con.commit()
    return con


def fts_delete(con, url):
    row = con.execute('select rid from fts_rowid where url = ?', (url,)).fetchone()
    if row:
        con.execute('delete from pages_fts where rowid = ?', (row[0],))
        con.execute('delete from fts_rowid where url = ?', (url,))


def fts_insert(con, title, text, url, section):
    cur = con.execute('insert into pages_fts(title, text, url, section) values (?,?,?,?)', (title, text, url, section))
    con.execute('insert or replace into fts_rowid(url, rid) values (?,?)', (url, cur.lastrowid))


def reindex(con, url=None):
    """(Re)build the full-text rows from the stored pages: one page, or every page that has none."""
    if url:
        fts_delete(con, url)
        rows = con.execute("select url, title, section, body from pages where url = ? and status = 'ok'", (url,)).fetchall()
    else:
        rows = con.execute("select url, title, section, body from pages where status = 'ok' and url not in (select url from pages_fts)").fetchall()
    for u, ti, sec, body in rows:
        fts_insert(con, ti or '', zlib.decompress(body).decode('utf-8'), u, sec)
    con.commit()
    return len(rows)


MIRROR_SECTIONS = 'docs_mirror_sections.json'


def discover_sections(base_dir, fetch=None, sleep=time.sleep, log=print, max_age_h=20, now=None):
    """Every section of docs.netapp.com/us-en, not only the ones the reference updater watches. The updater tracks about 80 of the 270 sections (ONTAP, StorageGRID, E-Series
    and the cloud services); the rest (Astra, the NetApp Solutions guides for AI, databases, SAP and containers, FlexPod, BeeGFS, the console services, the release notes of each
    Cloud Volumes ONTAP version, the older versions of a product) is listed here from the site's own sitemaps, one section a second, and kept a day in
    data/docs_mirror_sections.json. A section the updater already keeps is not read twice."""
    fetch = fetch or (lambda u: lu.http_get(u, max_bytes=lu.SITEMAP_MAX_BYTES))
    path = os.path.join(base_dir, 'data', MIRROR_SECTIONS)
    cur = {}
    try:
        with open(path, encoding='utf-8') as fh:
            cur = json.load(fh)
    except (OSError, ValueError):
        pass
    now = now or datetime.now(timezone.utc)
    try:
        age = (now - datetime.fromisoformat(cur.get('checkedAt', '2000-01-01T00:00:00+00:00'))).total_seconds() / 3600
    except ValueError:
        age = 10 ** 6
    if cur.get('sections') and age < max_age_h:
        return cur['sections']
    idx, err = fetch('https://docs.netapp.com/sitemap.xml')
    if not idx:
        return cur.get('sections') or {}
    slugs = sorted(set(re.findall(r'https://docs\.netapp\.com/us-en/([a-z0-9][a-z0-9_-]*)/sitemap\.xml', idx)))
    try:
        with open(os.path.join(base_dir, 'data', 'library_sitemap_state.json'), encoding='utf-8') as fh:
            kept = set((json.load(fh).get('sections') or {}))
    except (OSError, ValueError):
        kept = set()
    secs = dict(cur.get('sections') or {})
    for slug in [s for s in slugs if s not in kept]:
        sleep(1.0)
        text, e = fetch(f'https://docs.netapp.com/us-en/{slug}/sitemap.xml')
        if e or not text:
            continue           # the old list of this section stays
        secs[slug] = {k.split('/us-en/' + slug + '/', 1)[-1]: v for k, v in lu._sitemap_urls(text).items()}
    secs = {k: v for k, v in secs.items() if k in slugs and k not in kept}
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump({'checkedAt': now.isoformat(timespec='seconds'), 'slugs': slugs, 'sections': secs}, fh)
    log(f'  [MIRROR] {len(secs)} further documentation section(s) listed ({sum(len(v) for v in secs.values())} pages)')
    return secs


PRIORITY_VERSIONED = re.compile(r'^(?:ontap-cli|ontap-ems|ontap-restapi)-(9\d{2,3})$')


def fleet_release_lines(base_dir):
    """{'9.16.1', ...}: the ONTAP release lines the customer fleet runs, from the installed releases the harvest recorded (data/fleet_evidence.json)."""
    try:
        with open(os.path.join(base_dir, 'data', 'fleet_evidence.json'), encoding='utf-8') as fh:
            inst = json.load(fh).get('installed') or []
    except (OSError, ValueError):
        return set()
    return {m.group(1) for m in (re.match(r'(9\.\d+\.\d+)', str(v)) for v in inst) if m}


def _section_line(digits):
    return '9.%s.%s' % (digits[1:-1], digits[-1])        # 9181 -> 9.18.1, 991 -> 9.9.1


def _version_rank(name, lines=None):
    """Among the archived versions, the command, event and REST references of the ONTAP release lines the fleet runs come first, newest line first: the checks that a step is
    correct for a release need them most. `lines` is the fleet's set of lines (fleet_release_lines); without it the releases 9.10 to 9.18 count."""
    m = PRIORITY_VERSIONED.match(name)
    if not m:
        return (1, 0)
    line = _section_line(m.group(1))
    minor = int(line.split('.')[1])
    ok = (line in lines) if lines else (10 <= minor <= 18)
    return (0, -minor) if ok else (1, 0)


def sections_in_scope(base_dir, only=None, versions=True):
    """{section: {page: lastmod}} for the current-release sections and, after them, the archived versions of a section (or the named ones)."""
    try:
        with open(os.path.join(base_dir, 'data', 'library_sitemap_state.json'), encoding='utf-8') as fh:
            secs = json.load(fh).get('sections') or {}
    except (OSError, ValueError):
        return {}
    try:
        with open(os.path.join(base_dir, 'data', MIRROR_SECTIONS), encoding='utf-8') as fh:
            extra = json.load(fh).get('sections') or {}
    except (OSError, ValueError):
        extra = {}
    secs = {**extra, **secs}                         # the updater's own list wins for a section both have
    keep = {k: v for k, v in secs.items() if (k in only if only else (versions or not VERSIONED.search(k)))}
    lines = fleet_release_lines(base_dir)
    # the current release of every section first (the sections findings and procedures draw on at the very front), the archived versions of a section after all of them
    return dict(sorted(keep.items(), key=lambda kv: (bool(VERSIONED.search(kv[0])), _version_rank(kv[0], lines) if VERSIONED.search(kv[0]) else (0, 0), FIRST.index(kv[0]) if kv[0] in FIRST else len(FIRST), kv[0])))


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


ADV_HOST = 'security.netapp.com'
ADV_LIST = 'https://security.netapp.com/adv_api/advisory/?limit=10000'
ADV_ONE = 'https://security.netapp.com/adv_api/advisory/%s/'
ADV_STATE = 'advisory_mirror.json'


def advisory_pages(base_dir, fetch=None, now=None):
    """{advisory id: modified date} of NetApp's published security advisories. security.netapp.com is a script-driven page with no text in its HTML; the site shows an
    advisory by calling its own public JSON feed (the list and one advisory), and that feed is what is read here. The list is kept a day in data/advisory_mirror.json."""
    fetch = fetch or _big_get
    path = os.path.join(base_dir, 'data', ADV_STATE)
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
    if cur.get('ids') and age < KB_MAX_AGE_H:
        return cur['ids']
    text, err = fetch(ADV_LIST)
    ids = {}
    try:
        for a in (json.loads(text).get('advisories') if text else None) or []:
            aid = str(a.get('adv_id') or a.get('ntap_advisory_id') or '').lower()
            if aid:
                ids[aid] = str(a.get('modified_date') or a.get('updated_date') or a.get('published_date') or '')[:10]
    except ValueError:
        ids = {}
    if ids:
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'fetchedAt': now.isoformat(timespec='seconds'), 'ids': ids}, fh)
        return ids
    return cur.get('ids') or {}


def advisory_extract(raw):
    """(title, text, status, record) of one advisory from the feed. The internal notes, acknowledgements and the support-portal links of the feed are left out."""
    a = (json.loads(raw).get('advisory') or {}) if raw else {}
    aid = str(a.get('adv_id') or a.get('ntap_advisory_id') or '').lower()
    title = str(a.get('kb_title') or aid)
    calc = a.get('kb_scoring_calc') or []
    cves = [str(c) for c in a.get('kb_cve') or []]
    lines = [f'{title}', f"Advisory {a.get('ntap_advisory_id') or aid}", f"Status: {a.get('kb_status') or ''}".strip(),
             'Published: ' + str(a.get('published_date') or '')[:10] + ('; updated ' + str(a.get('updated_date') or '')[:10] if a.get('updated_date') else ''),
             'CVE: ' + ', '.join(cves) if cves else '', 'Exploitation: ' + str(a.get('kb_exploitation') or '') if a.get('kb_exploitation') else '',
             'Severity: ' + ', '.join(f"{c.get('cve_id')} {str(c.get('range') or '').title()} {c.get('score')}" for c in calc) if calc else '',
             '', 'Summary', str(a.get('kb_summary') or ''), '', 'Impact', str(a.get('kb_impact') or '')]
    if a.get('kb_affected_list'):
        lines += ['', 'Affected products'] + [str(x) for x in a['kb_affected_list']]
    if a.get('kb_fixes'):
        lines += ['', 'Fixes']
        for f in a['kb_fixes']:
            # the feed gives each fixed release as a download link; the release is the last part of the link, and the link itself (a support-portal address) is not kept
            rel = []
            for v in (f.get('fixes') or []):
                tail = str((v or {}).get('link') or '').rstrip('/').rsplit('/', 1)[-1] if isinstance(v, dict) else str(v)
                if re.match(r'^\d', tail) and tail not in rel:
                    rel.append(tail)
            fx = ', '.join(rel)
            lines.append(f"{f.get('product')}: " + ('no fix planned' if f.get('wontfix') else (fx or 'see the advisory')) + (f". {f['instructions']}" if f.get('instructions') else ''))
    if a.get('kb_workarounds'):
        lines += ['', 'Workarounds', str(a['kb_workarounds'])]
    if a.get('kb_investigating_list'):
        lines += ['', 'Under investigation'] + [str(x) for x in a['kb_investigating_list']]
    if a.get('kb_unaffected_list'):
        lines += ['', 'Products not affected'] + [str(x) for x in a['kb_unaffected_list']]
    if a.get('kb_rev_history'):
        lines += ['', 'Revision history'] + [f"{r.get('date')} v{r.get('version')}: {r.get('comment')}" for r in a['kb_rev_history']]
    text = '\n'.join(x for x in lines if x is not None)
    text = re.sub(r'\n{3,}', '\n\n', text).strip()
    rec = {'kind': 'advisory', 'id': aid, 'cve': cves, 'severity': [str(c.get('range') or '').lower() for c in calc], 'modified': str(a.get('updated_date') or '')[:10],
           'published': str(a.get('published_date') or '')[:10], 'stepCount': 0, 'sections': [], 'commands': []}
    return title, text, ('ok' if len(text) > 80 else 'gated'), rec


def kb_cached(base_dir):
    """The kept knowledge base address list, with no request (a status check never reads the site)."""
    try:
        with open(os.path.join(base_dir, 'data', KB_STATE), encoding='utf-8') as fh:
            return json.load(fh).get('urls') or {}
    except (OSError, ValueError):
        return {}


PDF_HOST = 'www.netapp.com'
PDF_SITEMAP = 'https://www.netapp.com/pdfsitemap.xml'
PDF_STATE = 'pdf_sitemap.json'
PDF_MAX_BYTES = 60_000_000
PDF_MAX_CHARS = 1_500_000
HOST_GAP = {'www.netapp.com': 2.0, 'kb.netapp.com': 0.7, 'security.netapp.com': 1.5}      # seconds between requests to a host: the PDF site's robots.txt asks for 2; the documentation host keeps the crawl's own gap (it blocked faster reading)


def pdf_pages(base_dir, fetch=None, now=None):
    """{page address: lastmod} of the PDF documents NetApp lists in its own PDF sitemap (technical reports, white papers, data sheets, guides). The site's robots.txt
    names that sitemap and allows general crawlers; the two-second crawl delay it asks for is kept. Technical reports are read first. The list is kept a day."""
    fetch = fetch or (lambda u: lu.http_get(u, max_bytes=lu.SITEMAP_MAX_BYTES))
    path = os.path.join(base_dir, 'data', PDF_STATE)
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
    text, err = fetch(PDF_SITEMAP)
    urls = {}
    for m in re.finditer(r'<loc>([^<]+)</loc>(?:\s*<lastmod>([^<]*)</lastmod>)?', text or ''):
        u = m.group(1).strip().replace('&amp;', '&')
        if urllib.parse.urlsplit(u).netloc.lower() == PDF_HOST and 'item=' in u and u.lower().endswith('.pdf'):
            urls[u] = m.group(2) or ''
    if urls:
        # technical reports and guides before marketing material
        tr = {u: v for u, v in urls.items() if re.search(r'(?:^|[/-])tr-?\d{3,4}|technical|best-practice|guide|deployment|implementation|configuration|install', u, re.I)}
        urls = {**tr, **{u: v for u, v in urls.items() if u not in tr}}
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'fetchedAt': now.isoformat(timespec='seconds'), 'urls': urls}, fh)
        return urls
    return cur.get('urls') or {}


def pdf_cached(base_dir):
    try:
        with open(os.path.join(base_dir, 'data', PDF_STATE), encoding='utf-8') as fh:
            return json.load(fh).get('urls') or {}
    except (OSError, ValueError):
        return {}


def pdf_fetch(page_url, timeout=60):
    """(bytes, error): the viewer page lists the address of the document on NetApp's asset host; the document is read from there. Both are public files."""
    import urllib.request
    html, err = lu.http_get(page_url, max_bytes=3_000_000)
    if not html:
        return None, err or 'no answer'
    m = re.search(r'pdf-proxy\?url=([^"\'&\s]+)', html)
    if not m:
        return None, 'no document address on the viewer page'
    asset = urllib.parse.unquote(m.group(1))
    if urllib.parse.urlsplit(asset).netloc.lower() != 'assets.netapp.com':
        return None, 'document is not on the NetApp asset host'
    try:
        rq = urllib.request.Request(asset, headers={'User-Agent': lu.UA, 'Accept': 'application/pdf,*/*;q=0.5'})
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            chunks, got, t_end = [], 0, time.time() + 180      # a total time limit: a slow trickle must not hold a reader for ever
            while True:
                b = r.read(262144)
                if not b:
                    break
                chunks.append(b)
                got += len(b)
                if got > PDF_MAX_BYTES or time.time() > t_end:
                    break
            raw = b''.join(chunks)
            if time.time() > t_end:
                return None, 'download took longer than 3 minutes'
        if len(raw) > PDF_MAX_BYTES:
            return None, 'document larger than %d MB' % (PDF_MAX_BYTES // 1_000_000)
        return raw, None
    except Exception as e:
        return None, f'{type(e).__name__}: {str(e)[:80]}'


def pdf_extract(raw, page_url=''):
    """(title, text, status, record) of a PDF: its text, page count and title. A scanned document with no text layer is kept as 'gated' (nothing to search)."""
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError:
            return '', '', 'gated', {'kind': 'pdf', 'stepCount': 0, 'error': 'no PDF reader installed'}
    doc = fitz.open(stream=raw, filetype='pdf')
    parts, n = [], 0
    for pg in doc:
        s = pg.get_text()
        parts.append(s)
        n += len(s)
        if n > PDF_MAX_CHARS:
            break
    text = re.sub(r'\n{3,}', '\n\n', '\n'.join(parts)).strip()
    meta = doc.metadata or {}
    first = next((l.strip() for l in text.splitlines() if len(l.strip()) > 8), '')
    title = (meta.get('title') or first or urllib.parse.unquote(page_url.rsplit('/', 1)[-1]))[:200]
    rec = {'kind': 'pdf', 'pages': doc.page_count, 'stepCount': 0, 'sections': [], 'commands': [], 'truncated': n > PDF_MAX_CHARS}
    return title, text, ('ok' if len(text) >= 200 else 'gated'), rec


def advisory_cached(base_dir):
    try:
        with open(os.path.join(base_dir, 'data', ADV_STATE), encoding='utf-8') as fh:
            return json.load(fh).get('ids') or {}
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


def cited_kb_pages(base_dir, known=None):
    """{url: ''} of the knowledge base articles the approved procedures cite. They are read whether or not the sitemap lists them (44 of 95 cited ones it did not) and before the
    documentation, because a procedure can only be checked against an article that is in the mirror. `known` (the sitemap list) gives the address form to use when it has the article."""
    out = {}
    for f in (os.path.join(base_dir, 'tools', 'playbooks.json'), os.path.join(base_dir, 'data', 'playbooks_local.json')):
        try:
            with open(f, encoding='utf-8') as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        items = d.get('playbooks', d) if isinstance(d, dict) else d
        for e in (items.values() if isinstance(items, dict) else items):
            if not isinstance(e, dict) or e.get('status') != 'approved':
                continue
            for u in e.get('sources') or []:
                if isinstance(u, str) and u.startswith('https://kb.netapp.com/'):
                    u = u.split('#')[0].rstrip('/')
                    out[u + '/' if known and (u + '/') in known and u not in known else u] = ''
    return out


def due(con, secs, kb=None, adv=None, pdf=None, cited=None):
    """Pages to read, in order: never read first, then those whose sitemap date is newer than the stored one."""
    have = {u: (lm, st, sc) for u, lm, st, sc in con.execute('select url, lastmod, status, struct is not null from pages')}
    kb_tails = {u.rstrip('/').rsplit('/', 1)[-1] for u in have if u.startswith('https://kb.netapp.com/')} if kb else set()
    new, stale = [], []
    for url, lm in sorted((kb or {}).items(), key=lambda kv: kv[0]):
        h = have.get(url)
        if h is None and not lm and url.rstrip('/').rsplit('/', 1)[-1] in kb_tails:      # a cited article held under another address form
            continue
        if h is None or (not lm and str(h[1]).startswith('error')):      # a cited article that failed is tried again on the next start
            new.append(('kb', url.split('/', 3)[3], url, lm))
        elif str(lm or '') > str(h[0] or '') and h[1] not in ('gated',):
            stale.append(('kb', url.split('/', 3)[3], url, lm))
    cited = cited or set()
    new.sort(key=lambda it: it[2] not in cited)       # cited articles first within the knowledge base
    kb_new, kb_stale = new, stale
    cited_new = [it for it in kb_new if it[2] in cited]
    kb_new = [it for it in kb_new if it[2] not in cited]
    new, stale = [], []
    for aid, lm in sorted((adv or {}).items()):
        url = f'https://security.netapp.com/advisory/{aid}/'
        h = have.get(url)
        if h is None:
            new.append(('advisory', aid, url, lm))
        elif str(lm or '') > str(h[0] or '') and h[1] != 'gated':
            stale.append(('advisory', aid, url, lm))
    adv_new, adv_stale = new, stale
    new, stale = [], []
    for url, lm in (pdf or {}).items():
        h = have.get(url)
        if h is None:
            new.append(('pdf', url.rsplit('/', 1)[-1], url, lm))
        elif str(lm or '') > str(h[0] or '') and h[1] != 'gated':
            stale.append(('pdf', url.rsplit('/', 1)[-1], url, lm))
    pdf_new, pdf_stale = new, stale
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
    return adv_new + adv_stale + cited_new + pdf_new + pdf_stale + new + stale + kb_new + kb_stale      # the security advisories (a small, high-value set) first, then the documentation, then the knowledge base


_conn = __import__('threading').local()


def keepalive_get(url, timeout=25, max_bytes=lu.MAX_BYTES):
    """(text, error) like library_updater.http_get, but each worker keeps one connection to docs.netapp.com open and sends its requests down it. A new connection
    costs a TLS handshake (most of the 0.7 s a page took), and the site slows or refuses many new connections at once; one connection per worker avoids both."""
    import gzip
    import http.client
    import io
    import ssl
    p = urllib.parse.urlsplit(url)
    if p.scheme != 'https' or p.netloc.lower() not in ('docs.netapp.com', KB_HOST, ADV_HOST):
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


def _interleave(items):
    """The work list with the hosts taken in turn (advisory feed, documentation, knowledge base), each host keeping its own order: readers then work on different hosts at once."""
    streams = {}
    for it in items:
        streams.setdefault(it[0] if it[0] in ('advisory', 'kb', 'pdf') else 'docs', []).append(it)
    order = [streams[k] for k in ('advisory', 'pdf', 'docs', 'kb') if k in streams]
    out, i = [], 0
    while any(order):
        for s in order:
            if i < len(s):
                out.append(s[i])
        i += 1
        order = [s for s in order if i < len(s)]
    return out


def _window(ex, fn, items, n):
    """Results as they finish, with at most n requests in flight: one slow page at the head of the list must not hold back the storing of the others (ex.map does)."""
    from concurrent.futures import wait, FIRST_COMPLETED
    it, pending = iter(items), set()
    while True:
        while len(pending) < n:
            try:
                pending.add(ex.submit(fn, next(it)))
            except StopIteration:
                break
        if not pending:
            return
        done, pending = wait(pending, return_when=FIRST_COMPLETED)
        for f in done:
            yield f.result()


def crawl(base_dir, fetch=None, max_pages=200, minutes=None, only=None, sleep=time.sleep, log=print, workers=2, gap=None, ramp=False, ramp_every=100, kb=None, skip_kb=False):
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
    if kb and not only:
        try:
            discover_sections(base_dir, log=log)
        except Exception as e:      # the listing is optional: the crawl goes on with the sections it knows
            log(f'  [MIRROR] further sections not listed ({type(e).__name__})')
    kb_urls = kb_pages(base_dir) if kb and not skip_kb and (not only or 'kb' in only) else {}
    cited = cited_kb_pages(base_dir, kb_urls) if kb and (not only or 'kb' in only) else {}   # read even with --no-kb: a procedure is checked against them
    for u in cited:
        kb_urls.setdefault(u, '')
    adv_ids = advisory_pages(base_dir) if kb and (not only or 'advisory' in only) else {}
    pdf_urls = pdf_pages(base_dir) if kb and (not only or 'pdf' in only) else {}
    everything = due(con, sections_in_scope(base_dir, set(only) if only else None) if not only or only - {'kb', 'advisory', 'pdf'} else {}, kb_urls, adv_ids, pdf_urls, set(cited))
    work = _interleave(everything)[:max_pages]
    t0, done, errors, bad_row, blocked = time.time(), 0, 0, [0], []
    gates, lasts = {}, {}
    gates_lock = threading.Lock()
    # the hosts are paced one by one: two readers on two hosts send twice the requests, and each host still sees one every `gap` seconds
    def _host_of(item):
        return {'advisory': 'security.netapp.com', 'kb': 'kb.netapp.com', 'pdf': 'www.netapp.com'}.get(item[0], 'docs.netapp.com')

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
        h = _host_of(item)
        with gates_lock:
            gate = gates.setdefault(h, threading.Lock())
        with gate:                                   # pace the starts of requests to this host
            wait = lasts.get(h, 0.0) + HOST_GAP.get(h, REQUEST_GAP if gap is None else gap) - time.time()
            if wait > 0:
                sleep(wait)
            lasts[h] = time.time()
        if bad_row[0] >= MAX_FAILS_IN_A_ROW or (minutes and time.time() - t0 > minutes * 60):
            return item, None, 'skipped'
        furl = ADV_ONE % item[1] if item[0] == 'advisory' else item[2]
        html, err = pdf_fetch(item[2]) if (item[0] == 'pdf' and fetch is keepalive_get) else fetch(urllib.parse.quote(furl, safe=':/?&=%#'))
        if err and item[0] == 'kb' and str(err).startswith('HTTP 30') and fetch is keepalive_get:      # an old-style article address redirects to the current one: follow it
            html, err = lu.http_get(urllib.parse.quote(furl, safe=':/?&=%#'))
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
        for (sec, page, url, lm), html, err in _window(ex, get, work, workers * 2):
                if err == 'skipped':
                    continue
                if err or not html:
                    errors += 1
                    con.execute('insert into pages(url, section, page, lastmod, fetched_at, status, fails) values (?,?,?,?,?,?,1) on conflict(url) do update set fails = fails + 1, fetched_at = excluded.fetched_at, status = ?',
                                (url, sec, page, '', _now(), 'error: ' + str(err)[:60], 'error: ' + str(err)[:60]))
                else:
                    if sec == 'pdf':
                        try:
                            title, text, status, rec = pdf_extract(html, url)
                        except Exception as e:      # a damaged document: nothing to keep
                            title, text, status, rec = '', '', 'gated', {'kind': 'pdf', 'stepCount': 0, 'error': type(e).__name__}
                        struct = zlib.compress(json.dumps(rec, ensure_ascii=False).encode('utf-8'), 6)
                    elif sec == 'advisory':
                        try:
                            title, text, status, rec = advisory_extract(html)
                        except ValueError:
                            title, text, status, rec = '', '', 'gated', {'kind': 'advisory', 'stepCount': 0}
                        struct = zlib.compress(json.dumps(rec, ensure_ascii=False).encode('utf-8'), 6)
                    elif sec == 'kb':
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
                    had_text = con.execute('select 1 from pages where url = ? and body is not null', (url,)).fetchone() is not None   # the search index is scanned to delete a row: only when there is one
                    con.execute('insert or replace into pages(url, section, page, lastmod, fetched_at, title, bytes, status, fails, body, struct) values (?,?,?,?,?,?,?,?,0,?,?)',
                                (url, sec, page, lm, _now(), (title or '')[:200], len(text), status, zlib.compress(text.encode('utf-8'), 6) if keep else None, struct))
                    if keep:
                        if had_text:
                            fts_delete(con, url)
                        fts_insert(con, (title or '')[:200], text, url, sec)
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
    total = len(advisory_cached(base_dir)) + len(pdf_cached(base_dir)) + sum(1 for s, p in ((s, p) for s, ps in secs.items() for p in ps) if p.endswith('.html') and not SKIP_PAGE.search(p)) + len(kb)
    row = con.execute("select count(*), sum(case when status='ok' then 1 else 0 end), sum(case when status='gated' then 1 else 0 end), sum(case when status like 'error%' then 1 else 0 end), "
                      "coalesce(sum(bytes),0), coalesce(sum(length(body)),0) from pages where section != 'aiq-graphql'").fetchone()
    adv = advisory_cached(base_dir)
    pdfs = pdf_cached(base_dir)
    left = len(due(con, secs, kb, adv, pdfs))
    pdfn = con.execute("select count(*) from pages where section = 'pdf' and status = 'ok'").fetchone()[0]
    advn = con.execute("select count(*) from pages where section = 'advisory' and status = 'ok'").fetchone()[0]
    kbn = con.execute("select count(*), sum(case when status = 'ok' then 1 else 0 end) from pages where section = 'kb'").fetchone()
    api = con.execute("select count(*) from pages where section = 'aiq-graphql'").fetchone()[0]
    con.close()
    last = {}
    try:
        with open(os.path.join(base_dir, 'data', STATUS_NAME), encoding='utf-8') as fh:
            last = json.load(fh)
    except (OSError, ValueError):
        pass
    return {'inScope': total, 'mirrored': row[1] or 0, 'gated': row[2] or 0, 'errors': row[3] or 0, 'due': left, 'textMB': round(row[4] / 1e6, 1), 'storedMB': round(row[5] / 1e6, 1), 'lastRun': last, 'activeIqApiPages': api, 'kbArticles': kbn[0] or 0, 'kbInFull': kbn[1] or 0, 'kbListed': len(kb), 'advisories': advn, 'advisoriesListed': len(adv), 'pdfs': pdfn, 'pdfsListed': len(pdfs)}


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
            + (f", {st['gated']} not public" if st['gated'] else '') + (f", {st['errors']} unreadable" if st['errors'] else '') + (f"; {st['activeIqApiPages']} Active IQ API pages from the Apollo schema" if st.get('activeIqApiPages') else '') + (f"; {st['advisories']} of {st['advisoriesListed']} security advisories (from the advisory feed)" if st.get('advisoriesListed') else '') + (f"; {st['pdfs']} of {st['pdfsListed']} PDF documents (technical reports, guides, white papers)" if st.get('pdfsListed') else '') + (f"; {st['kbArticles']} knowledge base articles read ({st['kbInFull']} in full, the rest public summary only) of {st['kbListed']} listed" if st.get('kbListed') else '') + '.')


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
        r = crawl(ROOT, max_pages=int(opt('--max', 200)), workers=int(opt('--workers', 2)), ramp='--ramp' in a, ramp_every=int(opt('--ramp-every', 100)), gap=float(opt('--gap')) if opt('--gap') else None, minutes=float(opt('--minutes')) if opt('--minutes') else None, only=only.split(',') if only else None, skip_kb='--no-kb' in a)
        print(r)
        print(summary(status(ROOT)))
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
