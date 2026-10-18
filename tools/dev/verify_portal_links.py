"""Re-check the NetApp addresses ARIA may carry (tools/public_portal_links.json).

Rule: a link to a NetApp site other than docs, kb and security is allowed only if NetApp's own public documentation (docs.netapp.com or kb.netapp.com)
publishes that exact address. This tool

    python tools/dev/verify_portal_links.py              fetch the public page(s) named for each address and confirm the address is still there;
                                                         an address that no public page carries any more is removed from the list (and then the
                                                         guard stops it wherever it is used)
    python tools/dev/verify_portal_links.py --discover   read every public page ARIA's reference updater watches (tools/library_sources.json and the
                                                         key pages) and add the addresses they publish

Only public pages are read, one request every quarter of a second. An address that carries a bulletin, notice or change id is never added.
"""
import html
import json
import os
import re
import sys
import time
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import guard_compliance as gc  # noqa: E402
import library_updater as lu  # noqa: E402

HREF = re.compile(r'href="(https?://mysupport\.netapp\.com[^"]*)"', re.I)    # compliance-ok: the pattern that finds them
PUBLIC = ('docs.netapp.com', 'kb.netapp.com')


def load():
    with open(gc.PORTAL_FILE, encoding='utf-8') as fh:
        return json.load(fh)


def save(doc):
    with open(gc.PORTAL_FILE, 'w', encoding='utf-8', newline='\n') as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
        fh.write('\n')


def published_on(page_url):
    """Normalised portal addresses a public page carries."""
    text, err = lu.http_get(page_url)
    if not text:
        return None
    return {gc.portal_norm(html.unescape(h)) for h in HREF.findall(text)} | {gc.portal_norm(h) for h in re.findall(r'https?://mysupport\.netapp\.com[^\s"<>)]*', html.unescape(text), re.I)}


def verify(log=print):
    doc = load()
    keep, dropped, cache = [], [], {}
    for entry in doc['links']:
        n = gc.portal_norm(entry['url'])
        pages = [p for p in entry.get('citedBy', []) if p.split('/')[2] in PUBLIC]
        found = []
        unreadable = 0
        for p in pages:
            if p not in cache:
                cache[p] = published_on(p)
                time.sleep(0.25)
            if cache[p] is None:
                unreadable += 1
            elif n in cache[p]:
                found.append(p)
        if found:
            entry['citedBy'] = found
            entry['verified'] = date.today().isoformat()
            keep.append(entry)
        elif unreadable == len(pages) and pages:
            keep.append(entry)                      # the pages could not be read now: keep it, say so
            log('  could not read the public pages for %s: kept, not re-verified' % entry['url'])
        else:
            dropped.append(entry['url'])
    doc['links'] = keep
    save(doc)
    log('%d address(es) still published, %d removed' % (len(keep), len(dropped)))
    for u in dropped:
        log('  removed: ' + u)
    return dropped


def discover(log=print):
    doc = load()
    have = {gc.portal_norm(e['url']): e for e in doc['links']}
    src = json.load(open(os.path.join(TOOLS, 'library_sources.json'), encoding='utf-8'))['sources']
    pages = []
    for u in [s['url'] for s in src] + [k[2] for k in lu.KEY_PAGES]:
        if u not in pages and u.split('/')[2] in PUBLIC:
            pages.append(u)
    added = 0
    for p in pages:
        found = published_on(p)
        time.sleep(0.25)
        for n in found or ():
            if n in have:
                if p not in have[n]['citedBy'] and len(have[n]['citedBy']) < 3:
                    have[n]['citedBy'].append(p)
                continue
            url = 'https://' + n
            if any(k != gc.PORTAL_KIND for k, _ in gc.scan_line(url)):
                continue                                    # carries a bulletin, notice or change id
            have[n] = {'url': url, 'citedBy': [p], 'verified': date.today().isoformat()}
            doc['links'].append(have[n])
            added += 1
    doc['links'].sort(key=lambda e: gc.portal_norm(e['url']))
    save(doc)
    log('%d page(s) read, %d address(es) added, %d in the list' % (len(pages), added, len(doc['links'])))


if __name__ == '__main__':
    if '--discover' in sys.argv:
        discover()
    else:
        verify()
