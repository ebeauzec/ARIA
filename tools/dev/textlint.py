"""Wording and punctuation scan of generated .docx deliverables (the text, not the layout: wordlint.py does the layout).
    python tools/dev/textlint.py <dir or file.docx> [...] [--samples N]
Prints each kind of defect once with its count and a few examples, so a pattern is fixed at its source in app.js and not per document.
Needs python-docx. Checks: space before punctuation, missing space after a full stop or comma, doubled punctuation or words, unbalanced brackets or quotes,
sentences that start in lower case, body paragraphs without closing punctuation, names written in more than one way (NetApp, Active IQ, ONTAP ...),
mixed British and American spelling, placeholders that leaked (undefined, NaN, null), and text repeated inside one document."""
import collections, os, re, sys
from docx import Document

SAMPLES = 4
if '--samples' in sys.argv:
    i = sys.argv.index('--samples'); SAMPLES = int(sys.argv[i + 1]); del sys.argv[i:i + 2]

NAMES = [  # (correct form, regex matching wrong forms)
    ('NetApp', r'\b(?:Netapp|NETAPP|Net App|netapp)\b(?![./_-])'),
    ('Active IQ', r'\b(?:active iq|Active Iq|ActiveIQ|Active-IQ)\b'),
    ('ONTAP', r'\b(?:Ontap|OnTap|OnTAP|ontap)\b(?![./_-])'),
    ('StorageGRID', r'\b(?:StorageGrid|Storagegrid|storagegrid)\b(?![./_-])'),
    ('SnapMirror', r'\b(?:Snapmirror|snapmirror)\b(?![./_-])'),
    ('SnapLock', r'\b(?:Snaplock)\b'),
    ('FlexVol', r'\b(?:Flexvol|FlexVOL)\b'),
    ('FlexGroup', r'\b(?:Flexgroup)\b'),
    ('MetroCluster', r'\b(?:Metrocluster|Metro Cluster)\b'),
    ('SANtricity', r'\b(?:Santricity|SANTRICITY)\b'),
    ('FlashArray', r'\b(?:Flasharray)\b'),
    ('FlashBlade', r'\b(?:Flashblade)\b'),
    ('Digital Advisor', r'\b(?:digital advisor)\b'),
    ('AutoSupport', r'\b(?:Autosupport|Auto Support|autosupport)\b(?![./_-])'),
    ('System Manager', r'\b(?:system manager)\b'),
    ('Pure Storage', r'\b(?:pure storage|Pure storage)\b'),
]
UK_US = [('optimise', 'optimize'), ('optimisation', 'optimization'), ('organisation', 'organization'), ('prioritise', 'prioritize'), ('prioritisation', 'prioritization'),
         ('summarise', 'summarize'), ('standardise', 'standardize'), ('utilisation', 'utilization'), ('minimise', 'minimize'), ('centre', 'center'), ('colour', 'color'),
         ('behaviour', 'behavior'), ('licence', 'license'), ('analyse', 'analyze'), ('catalogue', 'catalog'), ('recognise', 'recognize'), ('authorise', 'authorize')]
LEAK = re.compile(r'\b(undefined|NaN|null|\[object Object\]|TODO|TBD|FIXME|lorem ipsum)\b|\$\{|%s\b|\{\{|\}\}', re.I)


def paragraphs(doc):
    """(kind, text) for body paragraphs and every table cell, in document order."""
    out = []
    body = doc.element.body
    from docx.text.paragraph import Paragraph
    from docx.table import Table
    for ch in body.iterchildren():
        tag = ch.tag.rsplit('}', 1)[-1]
        if tag == 'p':
            p = Paragraph(ch, doc)
            if p.text.strip():
                out.append(('h' if (p.style.name or '').startswith('Heading') or (p.style.name or '') == 'Title' else 'p', p.text.strip(), p.style.name or ''))
        elif tag == 'tbl':
            t = Table(ch, doc)
            seen = set()
            for row in t.rows:
                for c in row.cells:
                    if c._tc in seen:
                        continue
                    seen.add(c._tc)
                    for p in c.paragraphs:
                        if p.text.strip():
                            out.append(('c', p.text.strip(), p.style.name or ''))
    return out


def check_text(kind, t, found, doc):
    def add(msg, sample=None):
        found[msg].append((doc, (sample or t)[:140]))
    s = re.sub(r'https?://\S+|\b[\w.-]+@[\w.-]+\b|\b\w+\.(?:com|net|org|html|json|js|py|docx|pdf)\b', ' ', t)   # addresses and file names are not prose
    s = re.sub(r'`[^`]*`', ' ', s)
    if re.search(r'\s[,;:.!?](?!\d)(?=\s|$)', s) and not re.search(r'\s\.\.\.', s):
        add('space before punctuation', re.search(r'.{0,25}\s[,;:.!?](?=\s|$).{0,10}', s).group(0))
    m = re.search(r'[a-z]{2,}[.,;][A-Za-z]{2,}', s)
    if m and not re.search(r'\b(?:e\.g|i\.e|vs|etc)\b', m.group(0)) and not re.search(r'\d\.\d', m.group(0)) and not re.search(r'[a-z]+\.[a-z]{1,4}\b', m.group(0)):
        add('no space after punctuation', s[max(0, m.start() - 20):m.end() + 15])
    if re.search(r'(?<![.\d])\.\.(?!\.)|,,|;;|::|\?\?|!!|,\.|\.,', s):
        add('doubled punctuation', re.search(r'.{0,20}(?:(?<![.\d])\.\.(?!\.)|,,|;;|::|\?\?|!!|,\.|\.,).{0,15}', s).group(0))
    m = re.search(r'\b(\w{2,})\s+\1\b', s, re.I)
    if m and m.group(1).lower() not in ('that', 'had', 'is', 'very') and not m.group(1).isdigit():
        add('repeated word', s[max(0, m.start() - 15):m.end() + 15])
    if s.count('(') != s.count(')') and kind != 'h':
        add('unbalanced brackets')
    if s.count('"') % 2 and kind != 'h' and "'" not in s:
        add('odd number of quotation marks')
    if kind in ('p',) and len(t) > 70 and not re.search(r'[.!?:)"”’]$', t) and not t.endswith('...') and not re.search(r'https?://\S+$', t):
        add('paragraph without closing punctuation', t[-60:])
    for sent in re.split(r'(?<=[.!?])\s+(?=[a-z])', s)[1:]:
        if re.match(r'[a-z]{3,}\b', sent) and not re.match(r'(?:e\.g|i\.e|vs|etc|v\d|cf|fig|no|approx|min|max|incl)\b', sent):
            prev = s[:s.find(sent)].rstrip()
            if re.search(r'\b(?:[A-Za-z]{3,}|\d)[.!?]$', prev) and not re.search(r'\b(?:e\.g|i\.e|vs|etc|approx|incl|inc|ltd|no)[.]$', prev, re.I):
                add('sentence starts in lower case', sent[:60]); break
    for good, rx in NAMES:
        mm = re.search(rx, s)
        if mm:
            add(f'name written wrongly (should be {good})', s[max(0, mm.start() - 20):mm.end() + 20])
    if LEAK.search(s):
        add('placeholder or code leaked', LEAK.search(s).group(0) + ' in: ' + s[:90])
    if re.search(r'\s{2,}', t) and kind != 'c':
        add('double space')
    if ' -- ' in t:
        add('double hyphen')
    if re.search(r'[‘’“”]', t) and re.search(r"[\"']", t) and kind == 'p':
        add('straight and curly quotes mixed')
    if kind == 'h' and re.search(r'\b(?:and|or|the|of|to|a|in|for|with)\s*$', t, re.I):
        add('heading ends on a small word', t)
    if kind == 'h' and len(t) > 3 and t[0].islower():
        add('heading starts in lower case', t)
    if kind in ('p', 'c') and len(t) > 25 and ' ' in t and re.match(r'[a-z]{3,}\b(?![-_.:/\d])(?! \()', t) and not re.match(r'(?:e\.g|i\.e|vs|etc|v\d|cf|netapp|ontap|esxcli|system|cluster|storage|network|volume|vserver|security|snapmirror|aggr|event|node|run|set|show|lun|igroup|qos|statistics|version|metrocluster|purity|pure[a-z]*)\b', t):
        add('paragraph starts in lower case', t[:70])
    m2 = re.search(r'\b(CVE-\d{4}-\d{4,})\s+[\u2014-]\s+\1\b', t)
    if m2:
        add('identifier repeated next to its own title', t[:90])


def scan(path, found, repeats):
    doc = Document(path)
    name = os.path.basename(path)[:48]
    items = paragraphs(doc)
    cnt = collections.Counter()
    for kind, t, style in items:
        check_text(kind, t, found, name)
        for gb, us in UK_US:
            if re.search(r'\b' + gb, t, re.I):
                found['spelling: British "%s" used (also %s elsewhere?)' % (gb, us)].append((name, t[:100]))
            if re.search(r'\b' + us, t, re.I):
                found['spelling: American "%s" used' % us].append((name, t[:100]))
        if kind in ('p', 'c') and len(t) > 60:
            cnt[re.sub(r'\s+', ' ', t.lower())] += 1
    for t, n in cnt.items():
        if n > 1:
            repeats.append((name, n, t[:110]))
    return len(items)


def main():
    paths = []
    for a in sys.argv[1:]:
        if os.path.isdir(a):
            paths += [os.path.join(a, f) for f in sorted(os.listdir(a)) if f.lower().endswith('.docx') and not f.startswith('~')]
        else:
            paths.append(a)
    found = collections.defaultdict(list)
    repeats = []
    total = 0
    for p in paths:
        total += scan(p, found, repeats)
    print(f'{len(paths)} documents, {total} paragraphs and cells')
    # British/American mixing is only a defect when both are used across the set
    for gb, us in UK_US:
        a = [k for k in found if k.startswith('spelling: British "%s"' % gb)]
        b = [k for k in found if k == 'spelling: American "%s" used' % us]
        if a and not b:
            for k in a: del found[k]
        if b and not a:
            for k in b: del found[k]
    for msg, rows in sorted(found.items(), key=lambda kv: -len(kv[1])):
        docs = collections.Counter(d for d, _ in rows)
        print(f'\n[{len(rows):4d}] {msg}   ({len(docs)} document(s))')
        shown = set()
        for d, s in rows:
            if s in shown:
                continue
            shown.add(s)
            print(f'        {d[:30]:30} | {s}')
            if len(shown) >= SAMPLES:
                break
    rep = collections.Counter()
    for d, n, t in repeats:
        rep[t] += n
    print(f'\n[{len(repeats):4d}] text repeated inside one document (same paragraph or cell, 60+ characters)')
    for d, n, t in sorted(repeats, key=lambda x: -x[1])[:SAMPLES * 4]:
        print(f'        {d[:30]:30} | x{n} {t}')


if __name__ == '__main__':
    main()
