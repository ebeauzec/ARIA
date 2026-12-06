"""Cross-deck reconciliation: the figures that several decks state about the same customer must agree with each other and with the raw records.
reconcile(lines_by_deck, canon) -> list of problems. lines_by_deck: {deck: [text lines]}; canon: {'critical', 'high', 'ontapClusters', 'eosUnits'} (None = unknown, not checked)."""
import re

# (name, regex with one capture group per number, which canon key each group must equal or None)
PATTERNS = [
    ('critical and high open', re.compile(r'\b(\d[\d,]*) critical findings? and (\d[\d,]*) high findings? (?:are|is) open'), ('critical', 'high')),
    ('ransomware clusters', re.compile(r'\b\d[\d,]* of (\d[\d,]*) ONTAP clusters\b'), ('ontapClusters',)),
    ('ransomware off', re.compile(r'(?:protection is off on|protection on) (\d[\d,]*) ONTAP clusters'), (None,)),
    ('end of support', re.compile(r'\b(\d[\d,]*) (?:systems?|clusters?) reach(?:es)? end of support within (\d+) months'), (None, None)),
]


def _n(x):
    return int(str(x).replace(',', ''))


def reconcile(lines_by_deck, canon):
    out, seen = [], {}
    for deck, lines in (lines_by_deck or {}).items():
        for line in lines:
            for name, rx, keys in PATTERNS:
                for m in rx.finditer(line):
                    vals = [_n(g) for g in m.groups()]
                    seen.setdefault(name, {}).setdefault(tuple(vals), set()).add(deck)
                    for v, k in zip(vals, keys):
                        c = (canon or {}).get(k) if k else None
                        if c is not None and v != c:
                            out.append(f'{deck}: "{m.group(0)}" says {v} for {k}, the records give {c}')
    for name, byv in seen.items():
        if len(byv) > 1:
            out.append(f'{name}: decks disagree: ' + '; '.join(f'{list(v)} in {sorted(d)}' for v, d in byv.items()))
    return out
