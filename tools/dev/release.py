"""Bump the version everywhere for a release (the first half of the release routine in the handoff notes).

    python tools/dev/release.py --title "Short title" --notes "One line for version.json" --kind Added --items items.json [--version 5.6.360] [--date 2026-10-17]

items.json is a list of strings: the entries of the in-app changelog and of CHANGELOG.md. The old version is read from version.json; the new one
defaults to the next patch number. It edits, keeping each file's line endings:
  version.json (version, patch, notes), app.js (APP_VERSION and a new APP_CHANGELOG entry), CHANGELOG.md, index_src.html (the ?v= stamps), README.md (badge).

First it runs tools/dev/consistency_check.py on the live cache of this machine (skipped with --root, --dry-run or --skip-consistency); any contradiction
blocks the release before a file is touched. A machine with no live cache has nothing to check: use --skip-consistency there. It then runs
tools/dev/xproduct_check.py (the text of the documents for a sample of customers: a product described in another product's terms, counts in the wrong
unit, language slips; skipped with --skip-xproduct, and with the consistency check's own skips).

It does NOT run the tests, the guard, commit or push. The rest of the routine, in order:
  node --check app.js ; python tests/run_tests.py ; python tools/guard_sensitive.py --tree HEAD   (the commit and push hooks run the guard again)
  (the seed pack reference/seed/seed_pack.zip is rebuilt by this script when procedures, rules, reference data or the library copy changed; tests/test_seed_pack_current.py checks it)
  git add -A ; git commit -m "AutoTAM <version>: <summary>"       (no assistant credit trailer, ever; never --no-verify)
  git push origin main   (about 15 minutes with the pre-push guard: run it in the background with stdin from /dev/null, then check git status -sb)
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from patchlib import edit, set_root, _path  # noqa: E402


def next_patch(version):
    m = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)', version)
    if not m:
        raise SystemExit(f'cannot read the version {version!r} from version.json')
    return f'{m.group(1)}.{m.group(2)}.{int(m.group(3)) + 1}'


# The three release-gate checks (consistency_check.py, xproduct_check.py, architecture_check.py) each read the live cache read-only through
# their own throwaway dev-server (devlib.start_server, auth off, no auto-harvest) and do not depend on one another, so they run concurrently
# instead of one after another -- each on its own ARIA_DEV_PORT, exactly the pattern data/dev/launch_fa.ps1 already uses for parallel audit
# workers, so a second server never collides with the first one's pidfile or port.
_GATE_PORTS = {'consistency_check.py': 8091, 'xproduct_check.py': 8092, 'architecture_check.py': 8093}
_GATE_LABELS = {
    'consistency_check.py': ('consistency check on the live cache', 'RELEASE BLOCKED: the consistency check found contradictions (listed above). Fix them, or add a rule if the check is wrong.'),
    'xproduct_check.py': ('cross-product text check on a sample of customers', 'RELEASE BLOCKED: the cross-product text check found lines that name the wrong product, count in the wrong unit or read badly (listed above). Fix the text; a line that is correct goes in xproduct_lib.BENIGN.'),
    'architecture_check.py': ('architecture document cross-check on every customer', 'RELEASE BLOCKED: the architecture document disagrees with the app (listed above). Fix the model in tools/architecture_model.py.'),
}


def run_gate_checks(here, skip_xproduct=False, skip_architecture=False, runner=None):
    """Run whichever of the three gate scripts apply, in parallel. Returns a list of block messages (empty when every
    check that ran passed). `runner` is a seam for tests: a callable(script, env) -> (returncode, output); defaults to
    actually launching the script as a subprocess."""
    scripts = ['consistency_check.py']
    if not skip_xproduct:
        scripts.append('xproduct_check.py')
    if not skip_architecture:
        scripts.append('architecture_check.py')
    if runner is None:
        def runner(script, env):
            p = subprocess.run([sys.executable, os.path.join(here, script)], cwd=os.path.dirname(os.path.dirname(here)), env=env, capture_output=True, text=True)
            return p.returncode, (p.stdout or '') + (p.stderr or '')
    print('gate: ' + ', '.join(_GATE_LABELS[s][0] for s in scripts) + ' (running together) ...')
    import concurrent.futures as _cf
    with _cf.ThreadPoolExecutor(max_workers=len(scripts)) as ex:
        futs = {ex.submit(runner, s, dict(os.environ, ARIA_DEV_PORT=str(_GATE_PORTS[s]))): s for s in scripts}
        results = {futs[f]: f.result() for f in _cf.as_completed(futs)}
    failures = []
    for s in scripts:   # printed in a fixed order, not completion order, so the output reads the same every time
        rc, out = results[s]
        print(f'--- {s} ---')
        if out:
            print(out)
        if rc:
            failures.append(_GATE_LABELS[s][1])
    return failures


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--title', required=True)
    ap.add_argument('--notes', required=True, help='the one line stored in version.json')
    ap.add_argument('--kind', choices=('Added', 'Fixed'), default='Added')
    ap.add_argument('--items', required=True, help='JSON file: a list of strings')
    ap.add_argument('--version', help='default: the next patch')
    ap.add_argument('--date', default=datetime.date.today().isoformat())
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--root', help='another tree (for the tests)')
    ap.add_argument('--skip-consistency', action='store_true', help='do not run the consistency check on the live cache first (a release that cannot touch decisions, plans, capacity or procedures)')
    ap.add_argument('--skip-architecture', action='store_true', help='do not run the architecture document cross-check (tools/dev/architecture_check.py) first (only for a change that touches neither the model nor the data it reads)')
    ap.add_argument('--skip-xproduct', action='store_true', help='do not run the cross-product text check (tools/dev/xproduct_check.py) first (a release that cannot touch the text of a document)')
    a = ap.parse_args(argv)
    if a.root:
        set_root(a.root)
    elif not a.dry_run and not a.skip_consistency:
        here = os.path.dirname(os.path.abspath(__file__))
        failures = run_gate_checks(here, skip_xproduct=a.skip_xproduct, skip_architecture=a.skip_architecture)
        if failures:
            raise SystemExit('RELEASE BLOCKED: ' + ' | '.join(failures) + ' Nothing was changed.')

    with open(_path('version.json'), encoding='utf-8') as fh:
        vj = json.load(fh)
    old = vj['version']
    new = a.version or next_patch(old)
    with open(a.items, encoding='utf-8') as fh:
        items = json.load(fh)
    if not isinstance(items, list) or not items or not all(isinstance(i, str) and i.strip() for i in items):
        raise SystemExit('items must be a non-empty JSON list of strings')
    if new == old:
        raise SystemExit(f'the new version equals the current one ({old})')
    print(f'{old} -> {new}: {a.title}')
    if a.dry_run:
        return 0

    icon, color = ('✨', '#3b82f6') if a.kind == 'Added' else ('\U0001F527', '#22c55e')

    def app(t):
        if t.count(f'const APP_VERSION = "{old}"') != 1:
            raise AssertionError(f'app.js: APP_VERSION "{old}" not found exactly once')
        t = t.replace(f'const APP_VERSION = "{old}"', f'const APP_VERSION = "{new}"', 1)
        body = '\n'.join('          %s,' % json.dumps(i, ensure_ascii=False) for i in items)
        entry = ('const APP_CHANGELOG = [\n  {\n    version: "%s",\n    date: "%s",\n    title: %s,\n    sections: [\n      {\n        icon: "%s",\n        label: "%s",\n        color: "%s",\n        items: [\n%s\n        ],\n      },\n    ],\n  },\n'
                 % (new, a.date, json.dumps(a.title, ensure_ascii=False), icon, a.kind, color, body))
        if 'const APP_CHANGELOG = [\n' not in t:
            raise AssertionError('app.js: APP_CHANGELOG not found')
        return t.replace('const APP_CHANGELOG = [\n', entry, 1)

    edit('app.js', app)
    patch = vj.get('patch', 0)

    def ver(t):
        t = re.sub(r'"patch": \d+', '"patch": %d' % (int(patch) + 1), t, count=1)
        t = t.replace(old, new)
        t = re.sub(r'"date": "[^"]*"', '"date": "%s"' % a.date, t, count=1)
        return re.sub(r'"notes": ".*"', lambda m: '"notes": %s' % json.dumps(a.notes, ensure_ascii=False), t, count=1)
    edit('version.json', ver)
    edit('CHANGELOG.md', lambda t: t.replace('# Changelog\n', '# Changelog\n\n## %s (%s)\n\n### %s\n%s\n' % (new, a.date, a.kind, '\n'.join('- ' + i for i in items)), 1))
    edit('index_src.html', lambda t: t.replace('?v=' + old, '?v=' + new))
    edit('README.md', lambda t: t.replace(f'badge/version-{old}-', f'badge/version-{new}-'))
    print('updated: version.json, app.js, CHANGELOG.md, index_src.html, README.md')
    if not a.root:   # the reference data ships with every version: the pack is rebuilt here (only written when its contents changed)
        if refresh_seed_pack(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))):
            return 1
    print('next: node --check app.js ; python tests/run_tests.py ; guard ; commit "AutoTAM %s: ..." (no assistant trailer) ; push in the background' % new)
    return 0


def refresh_seed_pack(base_dir):
    """Rebuild reference/seed/seed_pack.zip. Returns the failure message on a guard block, None on success.
    A swallowed failure here used to report success with the version already bumped, so the next step (tests) failed
    later for what looked like an unrelated reason -- the seed pack staleness test, with no clue the real cause was
    a guard block. The caller must fail loudly on a non-None return, not swallow it."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
    import reference_pack
    try:
        print('seed pack: ' + ('rewritten (commit reference/seed/seed_pack.zip)' if reference_pack.refresh_seed(base_dir) else 'already current'))
        return None
    except reference_pack.PackError as e:
        print('SEED PACK NOT REFRESHED: %s' % e)
        return str(e)


if __name__ == '__main__':
    sys.exit(main())
