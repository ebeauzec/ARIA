"""Correct text in one procedure, in every file that holds it (tools/playbooks.json and data/playbooks_local.json):
    python tools/dev/pbfix.py <id> <old> <new>     (old must occur exactly once in the entry's JSON text; use ''' ''' via a patch script for long edits)
A procedure is edited only after its sentence was read against the cited page (tools/dev/pbread.py)."""
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FILES = ('tools/playbooks.json', 'data/playbooks_local.json')


def fix(pid, old, new):
    done = []
    for f in FILES:
        p = os.path.join(ROOT, f)
        if not os.path.exists(p):
            continue
        raw = open(p, encoding='utf-8', newline='').read()
        d = json.loads(raw)
        lst = d.get('playbooks') if isinstance(d, dict) else d
        hit = False
        for e in lst or []:
            if e.get('id') != pid:
                continue
            s = json.dumps(e, ensure_ascii=False)
            o = json.dumps(old, ensure_ascii=False)[1:-1]
            n = json.dumps(new, ensure_ascii=False)[1:-1]
            assert s.count(o) == 1, f'{pid} in {f}: "{old[:50]}" occurs {s.count(o)} times'
            e.clear()
            e.update(json.loads(s.replace(o, n)))
            hit = True
        if hit:
            indent = 1 if raw.lstrip().startswith('{\n "') else 2
            out = json.dumps(d, ensure_ascii=False, indent=indent) + ('\n' if raw.endswith('\n') else '')
            open(p, 'w', encoding='utf-8', newline='').write(out)
            done.append(f)
    assert done, f'{pid} not found'
    return done


if __name__ == '__main__':
    print(fix(*sys.argv[1:4]))
