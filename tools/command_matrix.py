"""Build data/command_matrix.json: which ONTAP commands and parameters exist on which release, from NetApp's public command reference as kept in the documentation mirror.

    python tools/command_matrix.py            build from the mirror (no network)
    python tools/command_matrix.py --check    build and print a summary only
    python tools/command_matrix.py --audit    also list the procedure steps whose commands do not exist on a release the fleet runs

The command reference is written per ONTAP release. A command exists on a release when that release's reference has a page for it, and a parameter exists when the page lists it.
Only a release whose reference is fully mirrored is used: a command missing from a half-read reference would look unavailable. The matrix holds facts (names and a bit
per release), not NetApp's wording. A step is judged only against the releases in the matrix; for any other release nothing is claimed.
"""
import json
import os
import re
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import docs_mirror as dm  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..'))
OUT = 'command_matrix.json'
_TITLE = re.compile(r'^[a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*)*$')
_PARAM = re.compile(r'^[\s{|]*\[?\s*-([a-z][a-z0-9.-]*[a-z0-9])\b')


def parse_page(text):
    """(command, {parameters}) of one command page, or None when the page is not a command page."""
    t = (text or '').replace('\r', '')
    m = re.search(r'\n# ([a-z][a-z0-9 -]*)\n', t)
    if not m or not _TITLE.match(m.group(1).strip()):
        return None
    cmd = m.group(1).strip()
    i = t.find('\n## Parameters')
    params = set()
    if i >= 0:
        j = t.find('\n## ', i + 5)
        for line in t[i:j if j > 0 else len(t)].split('\n'):
            pm = _PARAM.match(line)
            if pm:
                params.add(pm.group(1))
    return cmd, params


def _release_of(rows):
    for url, body in rows[:60]:
        m = re.search(r'\nVersion\s*\n+(\d+\.\d+(?:\.\d+)?)', zlib.decompress(body).decode('utf-8'))
        if m:
            return m.group(1)
    return ''


def build(base_dir=ROOT):
    con = dm.connect(base_dir)
    try:
        secs = {r[0] for r in con.execute("select distinct section from pages where section = 'ontap-cli' or section glob 'ontap-cli-[0-9]*'")}
        rows, have = {}, {}
        for s in secs:
            rows[s] = con.execute("select url, body from pages where section = ? and status = 'ok' and body is not null", (s,)).fetchall()
            have[s] = {r[0] for r in con.execute('select url from pages where section = ?', (s,))}
    finally:
        con.close()
    listed = dm.sections_in_scope(base_dir, only=set(secs))
    ready = {}
    skipped = []
    for s in secs:
        want = {f'https://docs.netapp.com/us-en/{s}/{p}' for p in (listed.get(s) or {}) if p.endswith('.html') and not dm.SKIP_PAGE.search(p)}
        ver = _release_of(rows[s]) if s == 'ontap-cli' else dm._section_line(s.rsplit('-', 1)[-1])
        if not ver or not want or want - have[s] or (s != 'ontap-cli' and _release_of(rows[s]) != ver):
            skipped.append(ver or s)
            continue
        ready[ver] = s
    vers = sorted(ready, key=lambda v: tuple(int(x) for x in v.split('.')))
    bit = {v: 1 << i for i, v in enumerate(vers)}
    cmds = {}
    for ver in vers:
        for url, body in rows[ready[ver]]:
            pg = parse_page(zlib.decompress(body).decode('utf-8'))
            if not pg:
                continue
            name, params = pg
            c = cmds.setdefault(name, {'r': 0, 'p': {}})
            c['r'] |= bit[ver]
            for p in params:
                c['p'][p] = c['p'].get(p, 0) | bit[ver]
    out = {'_comment': 'ONTAP commands and parameters per release, from the public command reference (docs.netapp.com/us-en/ontap-cli). r = bit mask over releases (bit 0 = the first release listed); p = the same per parameter. Names only, no NetApp wording. Built by tools/command_matrix.py.',
           '_lastUpdated': dm._now()[:10], 'releases': vers, 'commands': {k: {'r': v['r'], 'p': dict(sorted(v['p'].items()))} for k, v in sorted(cmds.items())}}
    if skipped:
        out['_notYetComplete'] = sorted(skipped)
    return out


def available(matrix, words, params, release):
    """(True/False/None, why): is the command (and its parameters) on this release? None when the matrix cannot say (release not in it, or the command is unknown to every release)."""
    rels = matrix.get('releases') or []
    if release not in rels:
        return None, 'release not in the matrix'
    bit = 1 << rels.index(release)
    c = (matrix.get('commands') or {}).get(' '.join(words))
    if not c:
        return None, 'command not in the reference'
    if not c['r'] & bit:
        return False, f"the command is not in the {release} reference"
    for p in params or []:
        pb = c['p'].get(p)
        if pb is None:
            continue                       # the page of no release lists it: a name the parser cannot judge
        if not pb & bit:
            return False, f"-{p} is not a parameter of this command on {release}"
    return True, ''


_cache = {}


def load_matrix(data_dir):
    """data/command_matrix.json, read again only when the file changes; None when it has not been built."""
    path = os.path.join(data_dir, OUT)
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return None
    if _cache.get('path') != path or _cache.get('mtime') != mt:
        with open(path, encoding='utf-8') as fh:
            _cache.update(path=path, mtime=mt, data=json.load(fh))
    return _cache['data']


def gates_for(entry, matrix):
    """{'steps': {index: [releases]}, 'belowMin': {index: [releases]}} for the steps of a procedure that name a command or parameter missing on some release in the matrix.
    The page applies it: for a system on one of the listed releases the step is left out (a step that cannot work there is not written, not even as a pointer)."""
    import playbook_verify as pv
    out = {}
    for kind, steps in (('steps', entry.get('steps') or []), ('belowMin', (entry.get('belowMin') or {}).get('steps') or [])):
        for i, s in enumerate(steps):
            bad = set()
            for words, params in pv.commands_in(str(s)):
                for r in matrix.get('releases') or []:
                    ok, _why = available(matrix, words, params, r)
                    if ok is False:
                        bad.add(r)
            if bad:
                out.setdefault(kind, {})[str(i)] = sorted(bad, key=lambda v: tuple(int(x) for x in v.split('.')))
    return out


def reviewed_gates(entry, matrix, reviewed):
    """gates_for restricted to the steps a person has read in full and approved (tools/command_gates_reviewed.json), and to the releases approved for each.
    Nothing else is ever left out of a procedure: a step that names a missing option may still hold the remediation."""
    allowed = {}
    for r in (reviewed or {}).get('reviewed') or []:
        if r.get('id') == entry.get('id'):
            allowed[(r.get('kind'), str(r.get('index')))] = set(r.get('releases') or [])
    out = {}
    for kind, d in gates_for(entry, matrix).items():
        for i, rels in d.items():
            ok = [x for x in rels if x in allowed.get((kind, i), ())]
            if ok:
                out.setdefault(kind, {})[i] = ok
    return out


def load_reviewed(root=ROOT):
    try:
        with open(os.path.join(root, 'tools', 'command_gates_reviewed.json'), encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {'reviewed': []}


def main(argv=None):
    a = list(argv if argv is not None else sys.argv[1:])
    t = build(ROOT)
    n = len(t['commands'])
    print(f"{n} commands over releases {t['releases']}; not complete yet: {t.get('_notYetComplete', [])}")
    for i, v in enumerate(t['releases']):
        print(f"  {v}: {sum(1 for c in t['commands'].values() if c['r'] >> i & 1)} commands")
    if '--audit' in a:
        import playbooks as pbk
        n = 0
        for e in pbk.load(os.path.join(ROOT, 'data'))['playbooks']:
            g = gates_for(e, t)
            for kind, d in g.items():
                for i, rels in d.items():
                    n += 1
                    print(f"  {e['id']} {kind}[{i}]: left out on {', '.join(rels)}")
        print(f'{n} step(s) name a command or parameter missing on a release of the matrix')
    if '--check' not in a:
        p = os.path.join(ROOT, 'data', OUT)
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump(t, fh, ensure_ascii=False, separators=(',', ':'))
        print('written data/' + OUT, os.path.getsize(p) // 1024, 'KB')
    return 0


if __name__ == '__main__':
    sys.exit(main())
