"""Checks on the TEXT of generated deliverables that the layout lint cannot make: does a document describe each product only in its own terms, do counts fit the scope,
and is the language clean. Used by tools/dev/xproduct_check.py (the release gate) and by the full audit.

The page-side scripts (XPROD, COUNTS) run in the AutoTAM page against state.systems; the language rules run here on the text.

  XPROD   a line that names a StorageGRID or E-Series system next to ONTAP wording (or the reverse), and, in a scope that has no ONTAP system (no E-Series or StorageGRID
          system), any line with ONTAP (SANtricity) wording: the document is talking about a product the customer does not have.
  COUNTS  "N clusters / N nodes / N grids / N arrays" where N is more than the scope can hold (a count in the wrong unit).
  LANG    articles (a ONTAP), plural agreement (1 systems, 2 system), doubled words, template leaks, empty brackets, the old product name.
"""
import re

XPROD = r"""([text, name]) => {
  const S = state.systems.filter(s => s.customerName === name), fam = new Map();
  const put = (n, f) => { n = String(n || '').trim(); if (n.length < 5) return; const k = n.toLowerCase(); if (fam.has(k) && fam.get(k) !== f) fam.set(k, 'mixed'); else fam.set(k, f); };
  S.forEach(s => { const f = _platformFamily(s); put(s.systemName, f); try { put(_unitOf(s).name, f); } catch (e) {} });
  const names = [...fam.entries()].filter(([k, f]) => f !== 'mixed').sort((a, b) => b[0].length - a[0].length);
  const ONT = /\bONTAP\b|cluster image (?:validate|update)|(?<![\d.])9\.\d{1,2}\.\d{1,2}(?:P\d+)?(?![\d.])|vserver/;
  const NON = /StorageGRID|SANtricity|Grid Manager|NVSRAM|E-Series|(?<![\d.])1[12]\.\d{1,2}\.\d{1,2}\.\d{1,2}(?![\d.])/;
  const noOnt = !S.some(s => _platformFamily(s) === 'ontap'), noSan = !S.some(s => ['eseries', 'storagegrid'].includes(_platformFamily(s)));
  const out = [], seen = new Set();
  String(text).split('\n').forEach(line => {
    if (line.length < 8) return; const low = line.toLowerCase(); const F = new Set();
    for (const [k, f] of names) if (low.indexOf(k) >= 0) F.add(f);
    let why = '';
    if (!F.size) {
      if (noOnt && ONT.test(line)) why = 'scope has no ONTAP system but the line has ONTAP wording';
      else if (noSan && /SANtricity|NVSRAM/.test(line)) why = 'scope has no E-Series or StorageGRID system but the line has SANtricity wording';
    } else {
      const hasOnt = F.has('ontap'), hasNon = F.has('storagegrid') || F.has('eseries');
      if (hasNon && !hasOnt && ONT.test(line)) why = 'non-ONTAP system with ONTAP wording';
      else if (hasOnt && !hasNon && F.size === 1 && NON.test(line)) why = 'ONTAP system with StorageGRID/E-Series wording';
    }
    if (why) { const k = why + line.slice(0, 120); if (!seen.has(k)) { seen.add(k); out.push(why + ' :: ' + line.trim().slice(0, 260)); } }
  });
  return out.slice(0, 16); }"""

COUNTS = r"""([text, name]) => {
  const S = state.systems.filter(s => s.customerName === name), U = getClusters(S);
  let extra = 0; try { const v = _dfStorageGridView(S), listed = S.filter(s => _platformFamily(s) === 'storagegrid' || _gridManagedSan(s)).length; extra = Math.max(0, v.grids.reduce((a, g) => a + (g.nodeTotal || 0), 0) - listed); } catch (e) {}   // grid nodes that Active IQ does not list as systems
  const cnt = { cluster: U.length, system: S.length, node: S.length + extra, grid: U.filter(u => u.kind === 'grid').length || 0, array: U.filter(u => u.kind === 'array').length };
  const out = [], seen = new Set(); const rx = /(?<![\w.,-])(\d{1,3}(?:,\d{3})*|\d+) (?:ONTAP |E-Series |StorageGRID )?(clusters?|grids?|arrays?|nodes?)\b(?! (?:HA|pair|hardware|upgrade|switch))/g;
  String(text).split('\n').forEach(line => { let m; rx.lastIndex = 0; while ((m = rx.exec(line))) { const n = Number(m[1].replace(/,/g, '')), k = m[2].replace(/s$/, ''); const max = k === 'cluster' ? Math.max(cnt.cluster, cnt.system) : k === 'node' ? cnt.node : cnt[k];
    if (max != null && n > max && n > 1) { const key = k + n; if (!seen.has(key)) { seen.add(key); out.push(n + ' ' + k + 's is more than the scope holds (' + max + ') :: ' + line.trim().slice(0, 200)); } } } });
  return out.slice(0, 6); }"""

# lines that name a product on purpose and are correct: a workload that Active IQ itself calls StorageGRID on an ONTAP cluster, an advisory's own product list
BENIGN = [re.compile(r'StorageGRID \(SGWS\)'), re.compile(r'^\|?\s*(?:CVE|NTAP)-\d'),
          re.compile(r'Certificate validation is configured to false for StorageGRID')]   # Active IQ's own finding on an ONTAP cluster whose S3 object store is a StorageGRID: the product is named on purpose

LANG = [
    ('article', re.compile(r'\ba (?:ONTAP|E-Series|SVM|NFS|SMB|AutoSupport|ARP)\b|\ban (?:StorageGRID|SANtricity|LUN|Cisco|Brocade)\b')),
    ('1 plural', re.compile(r'\b1 (?:systems|clusters|nodes|findings|grids|arrays|volumes|aggregates|risks|cases|contracts|advisories|customers|sites)\b')),
    # a count above one next to a singular noun that ends the phrase ("4 system", "3 findings" is right): not "34 finding types" or "382 system records", where the singular noun is an adjunct
    ('N singular', re.compile(r'(?<![\w.,-])(?:[2-9]|[1-9]\d{1,2}) (?:system|finding|risk|case|contract|advisory|customer|site|aggregate)(?=\s*(?:[.,;:)\]]|$|\s(?:on|in|of|are|were|have|has|and|or|with|for|from|to|that|which|per)\b))', re.M)),
    ('doubled word', re.compile(r'(?<![\w-])([A-Za-z]{3,}) \1(?![\w-])')),
    ('negative or invalid number', re.compile(r'(?<![\w.])-\d+ (?:days?|months?|years?|systems?|clusters?)\b|\bNaN\b|\bInfinity\b|\bundefined\b|\[object Object\]')),
    ('template leak', re.compile(r'\$\{|\{[a-z][a-z_]*(?:\|[^}]{0,40})?\}')),
    # two dots (a full stop doubled) but not an ellipsis of three, which commands and lists use on purpose
    ('empty brackets or double punctuation', re.compile(r'\(\s*\)|,\s*,|\s,\s|(?<!\.)\.\.(?!\.)|;\s*;|\bof of\b')),
    ('old product name', re.compile(r'\bARIA\b')),
    # a change offered as the help that is said to clear nothing ("addresses 0 findings"): the step is either left out or named as what it is
    ('change that clears nothing', re.compile(r'\b(?:addresses|clears|resolves|fixes|closes)\s+(?:0|no|zero)\s+(?:findings?|risks?|issues?|advisories|vulnerabilit(?:y|ies))\b|\((?:addresses )?0 (?:findings?|risks?)\)', re.I)),
    # the same bracketed note twice in a row, or the same run of four or more words twice in a row ("(flashed with the OS upgrade) (flashed with the OS upgrade)")
    ('doubled note', re.compile(r'(\([^()]{8,}\))\s*\1')),
    ('doubled phrase', re.compile(r'(?<![\w-])((?:[A-Za-z]+ ){3,7}[A-Za-z]+),? \1(?![\w-])', re.I)),
]


def docx_text(data):
    """The text of a .docx (paragraphs and table cells, one line each), read from the zip without any library; '' when the bytes are not a document."""
    import io
    import zipfile
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = z.read('word/document.xml').decode('utf8', 'replace')
    except Exception:
        return ''
    out = []
    for para in re.findall(r'<w:p[ >].*?</w:p>', xml, re.S):
        s = ''.join(re.findall(r'<w:t[^>]*>([^<]*)</w:t>', para))
        s = s.replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"').replace('&apos;', "'").replace('&amp;', '&')
        if s.strip():
            out.append(s)
    return '\n'.join(out)


def as_text(data):
    """A downloaded file as text: a .docx (a zip) through docx_text, anything else decoded as UTF-8."""
    return docx_text(data) if data[:2] == b'PK' else data.decode('utf8', 'replace')


def langlint(text):
    out = []
    for m in re.finditer(r'(?<![\w.,/-])(\d[\d,]*) of (\d[\d,]*)\b(?! ?%)', text):   # "5 of 3 systems": a part larger than its whole
        a, b = int(m.group(1).replace(',', '')), int(m.group(2).replace(',', ''))
        if a > b and b >= 0:
            out.append('part larger than its whole :: ...%s...' % text[max(0, m.start() - 40):m.end() + 40].replace('\n', ' '))
            break
    for rule, rx in LANG:
        n = 0
        for m in rx.finditer(text):
            a = max(0, m.start() - 40)
            out.append('%s :: ...%s...' % (rule, text[a:m.end() + 40].replace('\n', ' ')))
            n += 1
            if n >= 3:
                break
    return out


def keep(hit):
    """False for a cross-product hit that names a product on purpose (see BENIGN)."""
    line = hit.split(' :: ', 1)[-1]
    return not any(b.search(line) for b in BENIGN)
