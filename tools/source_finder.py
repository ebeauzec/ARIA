"""Source finder: from a finding's title, the public NetApp documentation pages most likely to hold its fix.

The reference updater already keeps the section sitemaps of docs.netapp.com (data/library_sitemap_state.json: about 66,000 page addresses). The page file names are
descriptive ("task_recover_from_a_non_controller_failure_mcc_dr", "cable-mcc-ip-switches"), so a finding's words can be matched against them offline, with no search
engine, no AI and no sign-in. Most findings link a support-bulletin, bug or knowledge-base page that cannot be read without a login; this finder gives the drafter a
public page to read instead. It only ranks addresses: whether a page really has the steps is decided by reading it (playbook_drafter), and an unreadable or
step-less page is simply not used.

    python tools/source_finder.py "MetroCluster switchover or takeover mode" ontap
"""
import json
import math
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

# which documentation sections may hold the fix, by product family (current-release sections only: the versioned archives repeat the same pages)
SECTIONS = {
    'ontap': ['ontap', 'ontap-metrocluster', 'ontap-systems', 'ontap-systems-switches', 'ontap-systems-upgrade', 'ontap-sanhost', 'ontap-apps-dbs', 'ontap-mediator', 'ontap-fli', 'asa-r2', 'ontap-select', 'ontap-tools-vmware-vsphere-10', 'snapcenter', 'trident'],
    'eseries': ['e-series', 'e-series-santricity', 'e-series-cli'],
    'storagegrid': ['storagegrid', 'storagegrid-appliances'],
    'aiqapi': ['aiq-graphql'],   # the Active IQ API reference from Apollo GraphOS Studio (tools/schema_docs.py)
}
STOP = set('a an and or the of for to in on at is are was be by with from this that these those it its not no may can has have had been being when while if then than as into out up down off over under '
           'node nodes system systems cluster clusters detected alert alerts warning warnings error errors issue issues problem problems failed failure unavailable offline online one more all '
           'ontap netapp storage state status currently found there their which should could would must need needs using use used'.split())
PAGE_BONUS = re.compile(r'^(?:task|troubleshoot|configure|enable|disable|recover|replace|resolve|manage|check|verify|upgrade|update|install|cable)', re.I)
PAGE_CONCEPT = re.compile(r'^(?:concept|reference|whats?-new|release-notes?)', re.I)


def _stem(w):
    for s in ('ing', 'ed', 'es', 's'):
        if len(w) > len(s) + 3 and w.endswith(s):
            return w[:-len(s)]
    return w


def tokens(text):
    out = []
    for w in re.split(r'[^a-z0-9]+', re.sub(r'([a-z])([A-Z])', r'\1 \2', str(text or '')).lower()):
        if w and w not in STOP and not w.isdigit() and len(w) > 1:
            out.append(_stem(w))
    return out


class Index:
    def __init__(self, base_dir=ROOT):
        try:
            with open(os.path.join(base_dir, 'data', 'library_sitemap_state.json'), encoding='utf-8') as fh:
                secs = json.load(fh).get('sections') or {}
        except (OSError, ValueError):
            secs = {}
        self.pages = []   # (section, page path, url, lastmod, token set)
        df = {}
        for sec, pages in secs.items():
            for page, lm in pages.items():
                if not page.endswith('.html') or page.startswith(('index', 'sidebar', 'lang-', 'pdf-', 'legal')):
                    continue
                tk = set(tokens(re.sub(r'\.html$', '', page)))
                if not tk:
                    continue
                self.pages.append((sec, page, f'https://docs.netapp.com/us-en/{sec}/{page}', lm, tk))
                for t in tk:
                    df[t] = df.get(t, 0) + 1
        n = max(1, len(self.pages))
        self.idf = {t: math.log(1 + n / c) for t, c in df.items()}

    def find(self, title, family='ontap', k=3):
        """The k best pages for a finding title: [{'url', 'section', 'score', 'matched'}]; none when nothing matches well."""
        q = set(tokens(title))
        sections = set(SECTIONS.get(family, SECTIONS['ontap']))
        if not q:
            return []
        need = sum(self.idf.get(t, 0) for t in q) or 1
        best = []
        for sec, page, url, lm, tk in self.pages:
            if sec not in sections:
                continue
            hit = q & tk
            if not hit:
                continue
            s = sum(self.idf.get(t, 0) for t in hit) / need
            s *= 1 + 0.15 * (1 if PAGE_BONUS.match(page.split('/')[-1]) else 0) - 0.2 * (1 if PAGE_CONCEPT.match(page.split('/')[-1]) else 0)
            s -= 0.01 * max(0, len(tk) - len(hit))   # a long unrelated name that merely contains the words ranks lower than a short one that is about them
            best.append((s, url, sec, sorted(hit), lm))
        best.sort(key=lambda x: (-x[0], x[4] and 0, x[1]))
        return [{'url': u, 'section': sec, 'score': round(s, 3), 'matched': h} for s, u, sec, h, _ in best[:k] if s >= 0.35]


class MirrorIndex:
    """The same job over the local documentation mirror (tools/docs_mirror.py): full-text ranking (title weighted over body), no live request, and the page's parsed
    procedure at hand, so a candidate is checked for steps and commands without reading it again."""

    def __init__(self, base_dir=ROOT):
        import docs_mirror as dm
        self.dm, self.base = dm, base_dir
        self.con = dm.connect(base_dir)

    def available(self):
        return self.con.execute("select count(*) from pages where status = 'ok'").fetchone()[0] > 500

    def find(self, title, family='ontap', k=3):
        words = list(dict.fromkeys(tokens(title)))
        if not words:
            return []
        secs = SECTIONS.get(family, SECTIONS['ontap'])
        q = ' OR '.join('"%s"' % w.replace('"', '') for w in words)
        rows = self.con.execute('select url, title, section, bm25(pages_fts, 6.0, 1.0) from pages_fts where pages_fts match ? and section in (%s) order by bm25(pages_fts, 6.0, 1.0) limit 25'
                                % ','.join('?' * len(secs)), [q] + list(secs)).fetchall()
        out = []
        for url, pt, sec, rank in rows:
            head = set(tokens(pt))
            ov = len(set(words) & head) / max(1, len(words))
            out.append({'url': url, 'section': sec, 'pageTitle': pt, 'score': round(ov, 3), 'rank': rank, 'matched': sorted(set(words) & head)})
        out.sort(key=lambda r: (-r['score'], r['rank']))
        return out[:k]

    def verify(self, title, url, min_overlap=0.6, min_steps=3):
        st = self.dm.struct_of(self.base, url)
        pt = (self.con.execute('select title from pages where url = ?', (url,)).fetchone() or [''])[0]
        q = set(tokens(title))
        heads = set(tokens(pt)) | {w for s in (st or {}).get('sections', []) for w in tokens(s.get('heading'))}
        ov = len(q & heads) / max(1, len(q))
        n = (st or {}).get('stepCount', 0)
        why = 'the page is about something else' if ov < min_overlap else 'the page has too few numbered steps' if n < min_steps else 'too few distinctive words in the finding' if len(q) < 3 else ''
        return {'ok': not why, 'overlap': round(ov, 2), 'steps': n >= min_steps, 'stepCount': n, 'pageTitle': pt[:90], 'why': why, 'struct': st}


def verify(title, url, fetch, min_overlap=0.6):
    """Read a candidate and decide whether it is about the finding: the page title and opening text must hold at least `min_overlap` of the finding's distinctive
    words and the page must have numbered steps. Returns {'ok': bool, 'overlap', 'steps', 'pageTitle', 'why'}. Filename matching alone is not enough (a finding
    "ONTAP Version Mismatch" matches tape-backup pages "Mismatch in backup set ID"), so nothing is drafted from a candidate that fails this."""
    import library_updater as lu
    html, err = fetch(url)
    if not html or err:
        return {'ok': False, 'why': 'page not readable', 'overlap': 0, 'steps': False, 'pageTitle': ''}
    pt, txt = lu.html_to_text(html)
    q = set(tokens(title))
    head = set(tokens((pt or '') + ' ' + txt[:400]))
    ov = len(q & head) / max(1, len(q))
    steps = bool(re.search(r'(?mi)^\s*(?:#+\s*)?(?:1[.)]\s|steps?\s*$|procedure\s*$)', txt))   # the text keeps a '## Steps' heading; ordered lists come out as bullets
    why = '' if ov >= min_overlap and steps else ('the page is about something else' if ov < min_overlap else 'the page has no numbered steps')
    return {'ok': ov >= min_overlap and steps and len(q) >= 3, 'overlap': round(ov, 2), 'steps': steps, 'pageTitle': (pt or '')[:90], 'why': why or ('too few distinctive words in the finding' if len(q) < 3 else '')}


def main(argv=None):
    a = list(argv if argv is not None else sys.argv[1:])
    if not a:
        print(__doc__)
        return 2
    for r in Index().find(a[0], a[1] if len(a) > 1 else 'ontap', 5):
        print(f"{r['score']:.2f}  {r['url']}  {r['matched']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
