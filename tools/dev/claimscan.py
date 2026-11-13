"""Assumption and hedge-language scan of generated Word deliverables: python tools/dev/claimscan.py <dir with .docx> [show]
Rule (owner, 2026-11-13): everything in a deliverable is validated, with no assumptions. A sentence that hedges (typically, likely, approximately, assumed, expected to, may, could ...)
states something the tool does not know. Counts per word and per document; with "show" the distinct sentences (customer name replaced) are printed. Exit 1 if any remain."""
import os, re, sys, collections
import docx
HEDGE = re.compile(r"\b(typically|usually|likely|unlikely|probably|presumably|perhaps|approximately|roughly|estimated|estimate[sd]?|assum\w+|expected to|generally|might|could|appears? to|seems?|normally|often|sometimes|in most cases|around \d|about \d|up to \d+%|best guess|projected|forecast\w*)\b", re.I)
# words that are legitimate in an instruction or in a NetApp quotation are not exempt automatically: each hit is listed and reviewed; these phrases are known-sourced and skipped
SKIP = re.compile(r"(Active IQ (?:projects|forecast)|forecast (?:power|carbon)|runway|days to 90|forecastDate|Days to 90%)", re.I)
d = sys.argv[1]; show = len(sys.argv) > 2
cust = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dev', '_cust.txt'), encoding='utf-8').read().strip() if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dev', '_cust.txt')) else ''
words = collections.Counter(); per = collections.Counter(); seen = {}
for f in sorted(os.listdir(d)):
    if not f.endswith('.docx'): continue
    doc = docx.Document(os.path.join(d, f)); texts = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        for r in t.rows:
            for c in r.cells: texts.append(c.text)
    for t in texts:
        for s in re.split(r'(?<=[.!?])\s+|\n', t):
            m = HEDGE.search(s)
            if m and not SKIP.search(s):
                w = m.group(1).lower(); words[w] += 1; per[f[:40]] += 1
                k = re.sub(r'\d+', 'N', s)[:200]
                if cust: k = k.replace(cust, '<customer>')
                seen.setdefault(k, (w, f[:30]))
print('hedged sentences:', sum(words.values()), '| distinct:', len(seen))
print(dict(words.most_common(20)))
if show:
    for k, (w, f) in sorted(seen.items(), key=lambda kv: kv[1][0]): print('[%s] %s | %s' % (w, f, k))
sys.exit(1 if seen else 0)
