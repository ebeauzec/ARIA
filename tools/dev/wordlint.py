"""Layout lint for the Word documents AutoTAM generates: headings, numbering, tables, leaked markup, plain text that should have been formatted.

    python tools/dev/wordlint.py <folder or .docx files>      (needs python-docx)

Every finding is (document, rule, detail). The rules are the defects found in reviews of the documents: a title left as plain capitals, "Label: value"
lines that are not a table, a numbered chapter missing from the sequence, a section with nothing in it, markup that leaked (**, ##, |---, ${ ...),
a heading level skipped, a table with an empty header. tests/test_word_layout.py runs the same rules over freshly generated documents.
"""
import io
import os
import re
import sys
import zipfile

LEAK = [
    (r'\*\*', 'bold markers'), (r'(?m)^#{1,6}\s', 'markdown heading marker'), (r'`', 'backtick'), (r'\|---', 'markdown table rule'), (r'\$\{', 'template text'),
    (r'\bundefined\b', 'undefined'), (r'\bNaN\b', 'NaN'), (r'\[object', 'object text'), (r'&amp;|&lt;|&gt;|&quot;', 'HTML entity'), (r'(?<=\w) -- (?=\w)', 'double hyphen'),
    (r'->', 'arrow written as ->'), (r'\\n', 'literal \\n'), (r'\{\{|\}\}', 'braces'), (r'</?(?:b|i|u|br|div|span|p|a|td|th|tr|table|ul|ol|li|strong|em|code|pre|h[1-6])\b[^>]*>', 'HTML tag'), (r'@@\w+@@', 'placeholder'),
]
LABEL = re.compile(r"^[A-Za-z<][A-Za-z0-9 /&()<>%≤.\-']{1,45}:\s+\S")


def _heading_level(style):
    m = re.match(r'Heading (\d)$', style or '')
    return int(m.group(1)) if m else 0


def _is_caps(t):
    letters = [c for c in t if c.isalpha()]
    return len(letters) >= 5 and all(c.isupper() for c in letters)


def z_xml(data, path):
    z = zipfile.ZipFile(io.BytesIO(data) if data is not None else path)
    return z.read('word/document.xml').decode('utf-8', 'ignore')


def lint(path, data=None):
    import docx
    d = docx.Document(io.BytesIO(data) if data is not None else path)
    name = os.path.basename(path)
    out = []
    if re.search(r'Customer[ _]Advisory[ _]Email', name):
        return out   # the advisory email is a bare file to paste into a mail client, not a report: it has no title block, headings, contents, header or footer by design (tests/test_customer_email.py checks it)
    paras = d.paragraphs
    body = [(p.style.name or '', p.text.strip()) for p in paras]
    bold = [bool(p.runs and p.runs[0].bold) for p in paras]
    prev_level = 0
    h1 = []
    for i, (st, t) in enumerate(body):
        lvl = _heading_level(st)
        low = st.lower()
        if low.startswith('toc') or st in ('Title', 'Subtitle', 'Meta', 'Back Link', 'TOC Heading', 'Header', 'Footer'):
            continue
        # a run-on body paragraph: one block that is too long to read, or the same clause repeated for many systems (it belongs in a table)
        if t and not lvl and st not in ('Quote',) and not t.startswith(('http', '$ ', 'netapp')):
            _rep = re.findall(r'([A-Z][A-Za-z0-9 %/-]{14,60}?) \(', t)
            _worst = max((_rep.count(x) for x in set(_rep)), default=0)
            if len(t) > (1500 if re.match(r'^\d+\.	', t) else 900) or _worst >= 4:   # a numbered procedure step may carry its command and its caveat
                out.append((name, 'run-on paragraph', f'{len(t)} characters, a clause repeated {_worst} times: {t[:90]}'))
        for rx, what in LEAK:
            if t and re.search(rx, t):
                out.append((name, 'leaked markup: ' + what, t[:90]))
                break
        if lvl:
            if lvl > prev_level + 1 and prev_level:
                out.append((name, 'heading level skipped', f'H{prev_level} -> H{lvl}: {t[:70]}'))
            prev_level = lvl
            if lvl == 1:
                h1.append(t)
            if t.endswith(':'):
                out.append((name, 'heading ends with a colon', t[:80]))
            if t[:1].islower() and re.match(r'^[a-z]+(\s|$)', t):
                out.append((name, 'heading starts in lower case', t[:80]))
            if _is_caps(re.sub(r'^\d+[a-z]?\.\s+', '', t)) and len(t) > 8 and not re.search(r'\d', t):
                out.append((name, 'heading in capitals', t[:80]))
            if not t:
                out.append((name, 'empty heading', ''))
            # a section with nothing under it
            j = i + 1
            while j < len(body) and body[j][0] in ('Back Link',):
                j += 1
            if j < len(body) and _heading_level(body[j][0]) and _heading_level(body[j][0]) <= lvl and lvl == 1:
                out.append((name, 'chapter with nothing in it', t[:80]))
            continue
        if st in ('Normal', 'Body Text') and t:
            if 6 <= len(t) <= 90 and _is_caps(t) and not re.search(r'[.!?]$', t) and ' ' in t and ':' not in t and '→' not in t and not re.search(r'\d{4,}', t):
                out.append((name, 'title left as plain capitals', t[:80]))
            if len(re.findall(r' \| ', t)) >= 3 and not t.startswith('References:'):
                out.append((name, 'pipe table left as text', t[:80]))
            if re.fullmatch(r'[-=_─═ ]{8,}', t):
                out.append((name, 'stray rule line', t[:40]))
            if re.match(r'^[•*-]\s+\S', t):
                out.append((name, 'bullet left as text', t[:80]))
    # text hygiene, paragraph shape and page-flow rules
    run_e = 0
    for el in d.element.body.iterchildren():
        tag = el.tag.split('}')[-1]
        if tag == 'p':
            txt = ''.join(x.text or '' for x in el.iter() if x.tag.endswith('}t')).strip()
            run_e = run_e + 1 if not txt else 0
            if run_e == 4:
                out.append((name, 'four empty paragraphs in a row', ''))
        else:
            run_e = 0
    keep = {'Heading 1', 'Heading 2', 'Heading 3', 'Sub Label'}
    for k, (st, t) in enumerate(body):
        low = st.lower()
        if low.startswith('toc') or st in ('Title', 'Subtitle', 'Meta', 'Header', 'Footer'):
            continue
        if t:
            if re.search(r'\b1 (systems|clusters|nodes|findings|risks|grids|arrays|contracts|cases|volumes|aggregates)\b', t):
                out.append((name, 'plural after 1', re.search(r'\b1 \w+', t).group(0)))
            if re.search(r'\b(Infinity|NaN%|undefinedx)\b', t) or (re.search(r'\s,|(?<!\.)\.\.(?!\.)|\(\s|\s\)', t) and '·' not in t):
                out.append((name, 'spacing or number glitch', t[:80]))
            if re.search(r'\S {2,}\S', t) and not st.startswith('Code') and 'Mono' not in st and not re.search(r'[a-z]+ [-<]', t) and '·' not in t:
                out.append((name, 'double space inside text', t[:70]))
            if len(t) > 1400 and st in ('Normal', 'Body Text'):
                out.append((name, 'paragraph longer than 1400 characters', t[:60]))
            if _heading_level(st) and len(t) > 120:
                out.append((name, 'heading longer than 120 characters', t[:80]))
    # a long run of keep-with-next paragraphs moves as one block and leaves a gap at the foot of the page
    import docx.oxml.ns as ns
    run_len = 0
    for p in paras:
        ppr = p._p.pPr
        kn = ppr is not None and ppr.find(ns.qn('w:keepNext')) is not None
        if kn or p.style.name in keep:
            run_len += 1
            if run_len == 12:
                out.append((name, 'twelve keep-with-next paragraphs in a row', p.text[:50]))
        else:
            run_len = 0
    # runs of "Label: value" lines that are not a table
    run = []
    for k, (st, t) in enumerate(body + [('', '')]):
        if st == 'Normal' and LABEL.match(t) and len(t) < 160 and not t.endswith('.') and not (k < len(bold) and bold[k]):
            run.append(t)
            continue
        if len(run) >= 4:
            out.append((name, 'label: value lines not in a table', ' / '.join(x[:30] for x in run[:3])))
        run = []
    # numbering of the chapters
    nums = []
    for t in h1:
        m = re.match(r'^(\d+)([a-z]?)\.\s', t)
        nums.append(int(m.group(1)) if m and not m.group(2) else (-1 if m else None))
    numbered = [n for n in nums if n is not None]
    if len(numbered) >= 3:
        seq = [n for n in numbered if n >= 0]
        for a, b in zip(seq, seq[1:]):
            if b != a + 1:
                out.append((name, 'chapter numbers not in sequence', f'{a} then {b}'))
                break
        if -1 in numbered:
            out.append((name, 'lettered chapter number (3a, 7b)', ''))
        loose = [t for t, n in zip(h1, nums) if n is None and t.lower() not in ('document control', 'decisions needed') and not t.lower().startswith(('decisions needed', 'part '))]
        for t in loose[:3]:
            out.append((name, 'unnumbered chapter among numbered ones', t[:80]))
        if len(set(h1)) != len(h1):
            dup = [t for t in set(h1) if h1.count(t) > 1]
            out.append((name, 'chapter title repeated', dup[0][:80]))
    # tables
    for ti, tb in enumerate(d.tables):
        rows = tb.rows
        if not rows:
            out.append((name, 'empty table', str(ti)))
            continue
        ncol = len(rows[0].cells)
        cells = [c.text.strip() for r in rows for c in r.cells]
        if ncol == 1 and len(rows) > 1:
            out.append((name, 'one-column table', cells[0][:60]))
        if cells and sum(1 for c in cells if not c) / len(cells) > 0.5 and len(cells) > 6 and len(rows) < 60:
            out.append((name, 'table mostly empty', f'{ncol} columns, {len(rows)} rows'))
        if ncol > 11:
            out.append((name, 'table too wide', f'{ncol} columns'))
        for c in cells:
            for rx, what in LEAK[:6]:
                if c and re.search(rx, c):
                    out.append((name, 'leaked markup in a table: ' + what, c[:70]))
                    break
    # the contents list follows the document: flat and in the order of the headings, or grouped by topic only where the chapters are not numbered in order
    toc = [(st, tx) for st, tx in body if st.lower().startswith('toc') and st != 'TOC Heading']
    if toc:
        grouped = any(st == 'toc 1' for st, _ in toc)
        nums_h1 = [int(m.group(1)) for tx in h1 for m in [re.match(r'^(\d+)\.\s', tx)] if m]
        if grouped and len(nums_h1) >= 3 and nums_h1 == sorted(nums_h1):
            out.append((name, 'contents grouped by topic although the chapters are numbered in order', ''))
        if any('…' in tx for _, tx in toc):
            out.append((name, 'contents entry cut with an ellipsis', next(tx for _, tx in toc if '…' in tx)[:60]))
        if not grouped and len(toc) > 60 and not re.search(r'(?i)runbook|ticket', name):
            out.append((name, 'contents longer than 60 entries', str(len(toc))))
        if not grouped:
            heads = [re.sub(r'^\s*[A-Z]?\d+[a-z]?\.\s+', '', tx).strip().lower() for st, tx in body if st in ('Heading 1', 'Heading 2')]
            entries = [re.sub(r'^\s*[A-Z]?\d+[a-z]?\.\s+', '', tx).strip().lower() for _, tx in toc]
            pos, last = [], -1   # a heading text that occurs twice (a chapter and a sub-heading of the same name) is matched to the next occurrence, not the first
            for e in entries:
                nxt = [i for i, h in enumerate(heads) if h == e and i > last]
                if nxt: last = nxt[0]; pos.append(last)
                elif e in heads: pos.append(heads.index(e))
            if pos != sorted(pos):
                out.append((name, 'contents not in document order', entries[0][:40]))
    # page furniture
    z = zipfile.ZipFile(io.BytesIO(data) if data is not None else path)
    wide = 0
    for m in re.finditer(r'<w:tblGrid>(.*?)</w:tblGrid>', z_xml(data, path), re.S):
        w = sum(int(x) for x in re.findall(r'w:w="(\d+)"', m.group(1)))
        if w > 9800:
            wide += 1
    if wide:
        out.append((name, 'table wider than the page', f'{wide} table(s)'))
    # the contents links and bookmarks, the page number field, the title in the header
    xml = z.read('word/document.xml').decode('utf-8', 'ignore')
    anchors = set(re.findall(r'w:anchor="([^"]+)"', xml))
    marks = set(re.findall(r'<w:bookmarkStart[^>]*w:name="([^"]+)"', xml))
    missing = sorted(anchors - marks)
    if missing:
        out.append((name, 'link to a bookmark that does not exist', missing[0] + (f' (+{len(missing) - 1} more)' if len(missing) > 1 else '')))
    if 'word/footer1.xml' in z.namelist() and 'PAGE' not in z.read('word/footer1.xml').decode('utf-8', 'ignore'):
        out.append((name, 'footer has no page number field', ''))
    if 'word/header1.xml' in z.namelist() and not re.sub(r'<[^>]+>', '', z.read('word/header1.xml').decode('utf-8', 'ignore')).strip():
        out.append((name, 'header is empty', ''))
    for part, what in (('word/header1.xml', 'header'), ('word/footer1.xml', 'footer')):
        if part not in z.namelist():
            out.append((name, 'no ' + what, ''))
    return out


def main(argv):
    files = []
    for a in argv or ['.']:
        if os.path.isdir(a):
            files += [os.path.join(a, f) for f in sorted(os.listdir(a)) if f.lower().endswith('.docx')]
        else:
            files.append(a)
    total = 0
    by = {}
    for f in files:
        for n, rule, detail in lint(f):
            by.setdefault(rule, []).append((n, detail))
            total += 1
    for rule, items in sorted(by.items(), key=lambda x: -len(x[1])):
        print(f'{len(items):4d}  {rule}')
        for n, d in items[:3]:
            print(f'        {n[:40]}: {d}')
    print(f'{total} finding(s) in {len(files)} document(s)')
    return 1 if total else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
