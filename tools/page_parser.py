"""Typed reader for a docs.netapp.com task page (Asciidoctor HTML): the procedure it holds as data, not as text.

    parse(html) -> {'title', 'intro', 'sections': [{'heading', 'about': [...], 'before': [...], 'steps': [{'text', 'commands', 'listings', 'notes', 'links'}], 'notes': [...]}],
                    'commands': [...], 'stepCount': n}

Why: the plain text of a page loses what makes it a procedure (which lines are steps, which are commands, which are cautions). Here an ordered list under a "Steps"
label is a list of steps, a <code> or <pre> that begins with a CLI root word is a command, an admonition block is a note of its kind (note, caution, warning, important,
tip), and "Before you begin" / "About this task" are kept apart from the steps. The text is NetApp's, kept as written (the drafter quotes it, never rewrites it); a page
with no ordered Steps list gives stepCount 0 and is not a procedure.

No network, no AI. Tested against saved pages in tests/test_page_parser.py.
"""
import html as _html
import re
from html.parser import HTMLParser

_VOID = {'br', 'hr', 'img', 'input', 'meta', 'link', 'col', 'wbr', 'source'}
CLI_ROOTS = ('storage', 'volume', 'network', 'cluster', 'vserver', 'system', 'security', 'snapmirror', 'metrocluster', 'lun', 'event', 'job', 'dashboard', 'dedupe',
             'disk', 'aggregate', 'node', 'qos', 'statistics', 'snapshot', 'export-policy', 'vserver', 'nvme', 'fcp', 'iscsi', 'cifs', 'nfs', 'ems', 'autosupport', 'set',
             'run', 'debug', 'license', 'version', 'date', 'ntp', 'dns', 'ldap', 'kerberos', 'ucadmin', 'unified-connect', 'sp', 'bmc', 'rdb', 'snaplock', 'flexcache',
             'volume-efficiency', 'lifs', 'ipspace', 'broadcast-domain', 'ping', 'traceroute')
_PROMPT = re.compile(r'^[\w.-]+(?:\([\w -]+\))?::[\w *>]*>\s*')


class _Node:
    __slots__ = ('tag', 'cls', 'attrs', 'kids', 'parent')

    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.kids = tag, dict(attrs), parent, []
        self.cls = set((self.attrs.get('class') or '').split())

    def text(self):
        return _html.unescape(''.join(k if isinstance(k, str) else k.text() for k in self.kids))

    def find_all(self, pred, stop=None):
        for k in self.kids:
            if isinstance(k, str):
                continue
            if pred(k):
                yield k
            if not (stop and stop(k)):
                yield from k.find_all(pred, stop)


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.root = _Node('root', {}, None)
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = _Node(tag, attrs, self.cur)
        self.cur.kids.append(n)
        if tag not in _VOID:
            self.cur = n

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.kids.append(data)

    def handle_entityref(self, name):
        self.cur.kids.append(f'&{name};')

    def handle_charref(self, name):
        self.cur.kids.append(f'&#{name};')


def _clean(s):
    return re.sub(r'\s+', ' ', s.replace('​', '').replace('\xa0', ' ')).strip()


def _is_command(s):
    s = _PROMPT.sub('', s.strip())
    w = re.split(r'\s+', s, 1)[0] if s else ''   # a CLI root word is lower case: a table header or row ('Node Port ...') is not a command
    return bool(s) and len(s) < 400 and w in CLI_ROOTS and not s.endswith(('.', ':')) and not re.search(r'[.!?]\s+[A-Z]', s)


def _commands_in(node):
    """Commands under a node: <code> elements and the lines of <pre> blocks that begin with a CLI root word (a prompt such as cluster1::> is removed)."""
    out = []
    for c in node.find_all(lambda n: n.tag in ('code', 'pre')):
        raw = c.text()
        lines = [l for l in raw.split('\n') if l.strip()] if c.tag == 'pre' else [raw]
        for line in lines:
            if c.tag == 'pre' and len(lines) > 1 and not _PROMPT.match(_clean(line)):
                continue   # a listing of several lines: only the lines typed at a prompt are commands, the rest is sample output
            line = _PROMPT.sub('', _clean(line))
            if _is_command(line) and line not in out:
                out.append(line)
    return out


def _para_text(node):
    """The sentences of a step: its own paragraphs, not the nested listings or admonitions (those are kept apart)."""
    parts = []
    for k in node.kids:
        if isinstance(k, str):
            continue
        if k.tag == 'p':
            parts.append(_clean(k.text()))
        elif k.tag == 'div' and 'paragraph' in k.cls:
            parts.append(_clean(' '.join(_clean(p.text()) for p in k.find_all(lambda n: n.tag == 'p'))))
    return ' '.join(p for p in parts if p)


def _notes(node):
    out = []
    for a in node.find_all(lambda n: n.tag == 'div' and 'admonitionblock' in n.cls):
        kind = next((c for c in a.cls if c in ('note', 'caution', 'warning', 'important', 'tip', 'attention')), 'note')
        body = next(iter(a.find_all(lambda n: n.tag == 'td' and 'content' in n.cls)), a)
        t = _clean(body.text())
        if t:
            out.append({'kind': 'warning' if kind in ('caution', 'warning', 'important', 'attention') else kind, 'text': t})
    return out


def _steps(ol):
    steps = []
    for li in [k for k in ol.kids if not isinstance(k, str) and k.tag == 'li']:
        listings = []
        for pre in li.find_all(lambda n: n.tag == 'pre', stop=lambda n: n.tag == 'ol'):
            listings.append(pre.text().strip('\n')[:1200])
        steps.append({'text': _para_text(li), 'commands': _commands_in(li), 'listings': listings[:3], 'notes': _notes(li),
                      'links': [{'text': _clean(a.text()), 'href': a.attrs.get('href', '')} for a in li.find_all(lambda n: n.tag == 'a' and n.attrs.get('href'))][:6]})
    return steps


def parse(html):
    b = _Builder()
    b.feed(html or '')
    root = b.root
    art = next(iter(root.find_all(lambda n: n.tag == 'article')), root)
    h1 = next(iter(art.find_all(lambda n: n.tag == 'h1')), None)
    title = _clean(h1.text()) if h1 else ''
    sects = list(art.find_all(lambda n: n.tag == 'div' and bool(n.cls & {'sect1', 'sect2'})))
    containers = sects or [art]
    out = {'title': title, 'intro': '', 'sections': [], 'commands': [], 'stepCount': 0}
    lead = next(iter(art.find_all(lambda n: n.tag == 'div' and 'paragraph' in n.cls)), None)
    out['intro'] = _clean(lead.text()) if lead else ''
    seen = set()
    for sec in containers:
        h = next(iter(sec.find_all(lambda n: n.tag in ('h2', 'h3'), stop=lambda n: False)), None)
        rec = {'heading': _clean(h.text()) if h else title, 'about': [], 'before': [], 'steps': [], 'notes': []}
        for blk in sec.find_all(lambda n: n.tag == 'div' and bool(n.cls & {'paragraph', 'olist', 'ulist'}), stop=lambda n: n.tag == 'ol'):
            label = next(iter(blk.find_all(lambda n: n.tag == 'div' and 'title' in n.cls, stop=lambda n: True)), None)
            lab = _clean(label.text()).lower() if label else ''
            if 'olist' in blk.cls and (lab.startswith('step') or lab == 'procedure' or not lab):
                ol = next(iter(blk.find_all(lambda n: n.tag == 'ol')), None)
                if ol is not None and id(ol) not in seen:
                    seen.add(id(ol))
                    rec['steps'] += _steps(ol)
            elif 'paragraph' in blk.cls and lab in ('about this task', 'before you begin', 'what you need', 'prerequisites'):
                t = _clean(' '.join(_clean(p.text()) for p in blk.find_all(lambda n: n.tag == 'p')))
                if t:
                    rec['before' if lab != 'about this task' else 'about'].append(t)
            elif 'ulist' in blk.cls and lab in ('before you begin', 'prerequisites', 'what you need'):
                rec['before'] += [_clean(li.text()) for li in blk.find_all(lambda n: n.tag == 'li')]
        rec['notes'] = _notes(sec)[:6]
        if rec['steps'] or rec['about'] or rec['before']:
            out['sections'].append(rec)
    out['commands'] = list(dict.fromkeys(c for s in out['sections'] for st in s['steps'] for c in st['commands']))
    out['stepCount'] = sum(len(s['steps']) for s in out['sections'])
    return out
