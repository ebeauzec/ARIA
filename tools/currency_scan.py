"""Currency scan of AutoTAM's reference data: are the software versions, release lines and platforms it holds current, and do the files agree with each other?

    python tools/currency_scan.py            report only (exit 1 when something is out of date)
    python tools/currency_scan.py --fix      also correct what can be corrected from the evidence

The sweep (tools/dev/maintenance.py) runs it with --fix after the reference updater, so it happens on every session start. Nothing here needs an AI or a login:
it compares files already on the machine (data/*.json, data/reference_library.js, app.js) and, when reachable, endoflife.date for the release-line support dates.

What it checks (and fixes with --fix):
  1. ONTAP latest GA in firmware_baselines.json against the version catalog the docs scraper wrote (version_catalog.json), the release notes and endoflife.date.
     A value no source corroborates (a hand-typed 9.20.1 that never shipped) is replaced: the harvester only ever raised the number, so it stayed.
  2. latestByBranch: never behind a release that is installed in the fleet (fleet_evidence.json) or named as a fix in the advisories.
  3. StorageGRID, SnapCenter, Trident, SANtricity latest GA against the reference library lists and the catalog.
  4. The ONTAP list in reference_library.js (read as "the latest ONTAP release") against the catalog.
  5. Supported and end-of-support release lines (baselines supportedBranches / eolBranches) against endoflife.date, and the ONTAP_OOS_MAX_MINOR constant in app.js
     (the newest out-of-support line the planning code uses) against those dates.
  6. Age of each reference file (a file not refreshed for 30 days is reported).
  7. Platforms: every model in the harvested fleet is named by the platform reference (reported; the platform pages come from the reference updater).
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
DATA = os.path.join(ROOT, 'data')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def jload(name):
    try:
        with open(os.path.join(DATA, name), encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def vparse(t):
    m = re.match(r'^v?(\d+(?:\.\d+){1,3})(?:P(\d+))?(?:HF(\d+))?$', str(t or '').strip(), re.I)
    if not m:
        return None
    n = [int(x) for x in m.group(1).split('.')]
    while len(n) < 4:
        n.append(0)
    return (tuple(n), int(m.group(2) or 0), int(m.group(3) or 0))


def vgt(a, b):
    x, y = vparse(a), vparse(b)
    return bool(x and y and x > y)


def vmax(items):
    best = None
    for t in items:
        if vparse(t) and (best is None or vgt(t, best)):
            best = t
    return best


def branch_of(t):
    v = vparse(t)
    return '.'.join(str(x) for x in v[0][:3]) if v else None


def upgrade_limit_models(app_text):
    """Controller models named by app.js's _UPG_LIMIT_PLATFORM (NetApp's "ONTAP hardware systems no longer supported" page): the reference knows them,
    although the end-of-availability page no longer lists them (for example AFF A200 and FAS2650)."""
    m = re.search(r'const _UPG_LIMIT_PLATFORM = (\[.*?\]\]\]);', app_text, re.S)
    return re.findall(r"'((?:AFF|FAS|ASA)[A-Z0-9]*)'", m.group(1)) if m else []


def lib_lists():
    """The version lists of reference_library.js (SOFTWARE_VERSION_DATABASES)."""
    p = os.path.join(DATA, 'reference_library.js')
    try:
        txt = open(p, encoding='utf-8').read()
    except OSError:
        return {}, p, ''
    out = {}
    for prod in ('ontap', 'santricity', 'storagegrid', 'snapcenter', 'trident'):
        m = re.search(r'\n\s*' + prod + r':\s*\[(.*?)\n\s*\]', txt, re.S)
        if m:
            body = re.sub(r'//[^\n]*', '', m.group(1))
            out[prod] = re.findall(r'"([^"]+)"', body)
    return out, p, txt


def scan(fix=False, today=None, offline=False):
    today = today or datetime.now(timezone.utc).date()
    issues, fixed = [], []

    def issue(code, text):
        issues.append({'code': code, 'text': text})

    base = jload('firmware_baselines.json') or {}
    cat = jload('version_catalog.json') or {}
    notes = jload('ontap_release_notes.json') or {}
    fleet = jload('fleet_evidence.json') or {}
    adv = jload('advisory_resolutions.json') or {}
    derived = jload('derived_reference.json') or {}
    lib, lib_path, lib_txt = lib_lists()
    changed_base = False

    # 1. ONTAP latest GA
    ont = base.setdefault('ontap', {})
    docs_ontap = [v for v in (cat.get('ontap') or []) if vparse(v)] + [v for v in (notes.get('releases') or {}) if vparse(v)]
    eol = None
    if not offline:
        try:
            import firmware_harvester as fh
            eol = fh.fetch_json('https://endoflife.date/api/netapp-ontap.json')
        except Exception:
            eol = None
    eol_released = [e['cycle'] for e in (eol or []) if isinstance(e, dict) and e.get('cycle') and str(e.get('releaseDate') or '9999') <= str(today)]
    evidence = docs_ontap + eol_released
    cur = ont.get('latestGA')
    # NetApp publishes a "What's new in ONTAP <release>" page when a release ships, before the catalog scraper or endoflife.date list it: a release counts when that page opens
    released = set()
    if not offline:
        top_known = vmax(evidence + ([cur] if cur else []))
        cand = set([cur] if cur else [])
        if top_known and vparse(top_known):
            mj, mn = vparse(top_known)[0][0], vparse(top_known)[0][1]
            cand |= {f'{mj}.{mn + k}.1' for k in (1, 2)}
        for v in sorted(c for c in cand if c and vparse(c) and vgt(c, vmax(evidence) or '0.0')):
            for url in ('https://docs.netapp.com/us-en/ontap-whatsnew/whats-new-' + v.replace('.', '') + '.html', 'https://docs.netapp.com/us-en/ontap/release-notes/whats-new-' + v.replace('.', '') + '.html'):
                try:
                    import library_updater as _lu
                    r = _lu.http_get(url)
                    if r and r[0]:
                        t = _lu.html_to_text(r[0])
                        t = (t[1] if isinstance(t, tuple) else t) or ''
                        # the docs site answers an unknown release with the page of the newest one (HTTP 200): the heading has to name this release
                        if re.search(r"What.s new in ONTAP " + re.escape(v) + r"", t[:2500]):
                            released.add(v)
                            break
                except Exception:
                    pass
    truth = vmax(evidence + sorted(released))
    if truth:
        if cur and vgt(cur, truth) and not offline:
            issue('ontap-latest-ahead', f"ONTAP latest GA is {cur} in firmware_baselines.json, but neither the docs catalog, endoflife.date nor a published What's new page lists a release above {truth}")
            if fix:
                ont['previousGA'] = next((v for v in sorted(set(evidence), key=lambda x: vparse(x), reverse=True) if vgt(truth, v)), ont.get('previousGA'))
                ont['latestGA'] = truth
                ont['releaseNotesUrl'] = 'https://docs.netapp.com/us-en/ontap/release-notes/whats-new-' + truth.replace('.', '') + '.html'
                rd = next((e.get('releaseDate') for e in (eol or []) if isinstance(e, dict) and e.get('cycle') == truth), None)
                if rd:
                    ont['gaDate'] = rd
                else:
                    ont.pop('gaDate', None)
                changed_base = True
                fixed.append(f'ONTAP latest GA {cur} -> {truth}')
        elif cur and vgt(truth, cur):
            issue('ontap-latest-behind', f"ONTAP latest GA is {cur} in firmware_baselines.json, NetApp's published release is {truth}")
            if fix:
                ont['previousGA'] = cur
                ont['latestGA'] = truth
                url_new = 'https://docs.netapp.com/us-en/ontap-whatsnew/' if truth in released else 'https://docs.netapp.com/us-en/ontap/release-notes/whats-new-' + truth.replace('.', '') + '.html'
                ont['releaseNotesUrl'] = url_new
                ont.pop('gaDate', None)
                changed_base = True
                fixed.append(f'ONTAP latest GA {cur} -> {truth}')
        elif not cur:
            issue('ontap-latest-missing', 'ONTAP latest GA is not set')
    if truth and fix:
        vc = jload('version_catalog.json')
        if isinstance(vc, dict) and isinstance(vc.get('ontap'), list) and truth not in vc['ontap'] and re.match(r'^9\.\d+\.\d+$', truth):
            vc['ontap'] = sorted(set(vc['ontap'] + [truth]), key=lambda x: vparse(x), reverse=True)
            with open(os.path.join(DATA, 'version_catalog.json'), 'w', encoding='utf-8') as fh:
                json.dump(vc, fh, indent=2)
            cat = vc
            fixed.append(f'version catalog + {truth}')
            try:   # a release that is new to the catalog gets its release notes and the tables derived from them straight away
                import library_updater as _lu2, ontap_release_notes as _orn, derived_reference as _dr
                def _fetch(u):
                    r = _lu2.http_get(u)
                    return (r[0], None) if r and r[0] else (None, (r[1] if r else 'error'))
                res = _orn.harvest(DATA, vc['ontap'], _fetch, force=True)
                _dr.build(DATA)
                fixed.append(f"release notes read for {', '.join(res.get('added') or []) or 'no new release'}; derived tables rebuilt")
            except Exception as e:
                issue('release-notes', f'release notes for {truth} could not be read: {type(e).__name__}')

    # 2. latest P-release per line: never behind what is installed or named as a fix
    seen = list(fleet.get('installed') or [])
    for rec in adv.values() if isinstance(adv, dict) else []:
        for f in (rec.get('fixes') or []) if isinstance(rec, dict) else []:
            if re.match(r'^ONTAP 9$', str(f.get('product') or '').strip(), re.I) and not f.get('wontfix'):
                seen += [v for v in (f.get('versions') or []) if re.match(r'^9\.\d+\.\d+P\d+', str(v))]
    top = {}
    for v in seen:
        b = branch_of(v)
        if b and (b not in top or vgt(v, top[b])):
            top[b] = v
    lbb = ont.setdefault('latestByBranch', {})
    for b, v in sorted(top.items()):
        have = lbb.get(b)
        if have is None or vgt(v, have):
            if re.match(r'^9\.\d+\.\d+$', b) and vparse(b) and vparse(b)[0][1] >= 9:
                issue('branch-behind', f'latest release of {b} is {have or "missing"} in firmware_baselines.json, the fleet or the advisories name {v}')
                if fix:
                    lbb[b] = v
                    changed_base = True
                    fixed.append(f'{b}: {have} -> {v}')

    # 3. other products
    def prod(name_in_base, lib_key, cat_key=None, strip=False):
        b = base.setdefault(name_in_base, {})
        cands = list(lib.get(lib_key) or []) + list((cat.get(cat_key) or []) if cat_key else [])
        if lib_key == 'storagegrid':
            cands = [re.sub(r'\.0$', '', c) for c in cands if vparse(c)]
        top_v = vmax([c for c in cands if vparse(c)])
        have = b.get('latestGA')
        if top_v and have and vgt(top_v, have):
            issue('product-behind', f'{name_in_base} latest GA is {have} in firmware_baselines.json, the reference library lists {top_v}')
            if fix:
                b['latestGA'] = top_v
                changed_base = True
                fixed.append(f'{name_in_base} latest GA {have} -> {top_v}')
    prod('snapCenter', 'snapcenter')
    prod('storageGrid', 'storagegrid', 'storagegrid')
    tr = base.setdefault('trident', {})
    t_top = vmax([derived.get('tridentGA')] + list(lib.get('trident') or []))
    if t_top and tr.get('latestGA') and vgt(t_top, tr['latestGA']):
        issue('product-behind', f"trident latest GA is {tr['latestGA']} in firmware_baselines.json, the reference library lists {t_top}")
        if fix:
            tr['latestGA'] = t_top
            changed_base = True
            fixed.append(f"trident latest GA -> {t_top}")
    san_cat = [c for c in (cat.get('santricity') or []) if re.match(r'^\d+\.\d\d$', c)]
    sg = base.get('santricity') or {}
    if san_cat and sg.get('latestGA') and vgt(max(san_cat, key=lambda c: vparse(c)), sg['latestGA']):
        issue('product-behind', f"SANtricity latest GA is {sg['latestGA']} in firmware_baselines.json, the version catalog lists {max(san_cat, key=lambda c: vparse(c))}")

    # 4. the ONTAP list in the reference library
    lo = lib.get('ontap') or []
    miss = [v for v in sorted(set((cat.get('ontap') or []) + ([truth] if truth else [])), key=lambda x: vparse(x)) if re.match(r'^9\.\d+\.\d+$', v) and vparse(v) and vparse(v)[0][1] >= 9 and v not in lo and lo and vgt(v, lo[-1])]
    if miss:
        issue('library-list-behind', f'the ONTAP list in reference_library.js ends at {lo[-1]}, the docs list {", ".join(miss)}')
        if fix and lib_txt:
            m = re.search(r'(\n\s*ontap:\s*\[\s*\n\s*)((?:"[^"]+",\s*)*"' + re.escape(lo[-1]) + r'")', lib_txt)
            if m:
                new = lib_txt[:m.end()] + ''.join(', "' + v + '"' for v in miss) + lib_txt[m.end():]
                open(lib_path, 'w', encoding='utf-8', newline='').write(new)
                fixed.append('reference_library.js ONTAP list + ' + ', '.join(miss))

    # 5. supported lines and the planning constant
    if eol:
        sup = [e['cycle'] for e in eol if isinstance(e, dict) and re.match(r'^9\.\d+\.\d$', str(e.get('cycle') or '')) and str(e.get('eol') or '0') > str(today)]
        gone = [e['cycle'] for e in eol if isinstance(e, dict) and re.match(r'^9\.\d+\.\d$', str(e.get('cycle') or '')) and str(e.get('eol') or '9999') <= str(today)]
        if sup and gone and (set(sup) != set(ont.get('supportedBranches') or []) or set(gone) != set(ont.get('eolBranches') or [])):
            issue('support-lines', f"supported lines in firmware_baselines.json {ont.get('supportedBranches')} differ from the published dates {sorted(sup)}")
            if fix:
                ont['supportedBranches'], ont['eolBranches'] = sorted(sup, key=lambda x: vparse(x), reverse=True), sorted(gone, key=lambda x: vparse(x), reverse=True)
                changed_base = True
                fixed.append('supported release lines refreshed')
        top_gone = max([vparse(g)[0][1] for g in gone if vparse(g) and vparse(g)[0][1] >= 9], default=None)
        ap = os.path.join(ROOT, 'app.js')
        try:
            atxt = open(ap, encoding='utf-8', newline='').read()
        except OSError:
            atxt = ''
        m = re.search(r'const ONTAP_OOS_MAX_MINOR = (\d+);', atxt)
        if top_gone and m and int(m.group(1)) != top_gone:
            issue('oos-constant', f'app.js treats ONTAP 9.{m.group(1)}.1 and older as out of support, the published dates make it 9.{top_gone}.1 (changes the planning: needs a release)')
            if fix:
                open(ap, 'w', encoding='utf-8', newline='').write(atxt.replace(m.group(0), f'const ONTAP_OOS_MAX_MINOR = {top_gone};', 1))
                fixed.append(f'ONTAP_OOS_MAX_MINOR {m.group(1)} -> {top_gone}: release needed (version bump), run the tests')

    # 7. platforms: every model the fleet runs is known to the reference data (platform pages, end-of-availability list, current platform lists)
    try:
        import sqlite3
        known = set()
        def toks(name):
            return [t for t in re.split(r'[^a-z0-9]+', str(name).lower()) if t]
        ph = jload('platform_hardware.json') or {}
        eoa = jload('eoa_database.json') or {}
        slugs = [set(toks(k)) for k in (ph.get('platforms') or {})]
        names = [str(x) for x in (eoa.get('platforms') or [])]
        names += [str(x) for x in (eoa.get('knownPlatforms') or [])]   # platforms the reference knows from public pages but states no lifecycle date for (for example the H610S storage node)
        for grp in (derived.get('currentPlatforms') or {}).values():
            names += [str(x) for x in grp]
        with open(os.path.join(ROOT, 'app.js'), encoding='utf-8') as fh:
            names += upgrade_limit_models(fh.read())
        nameset = {''.join(toks(n)) for n in names}
        for k in ((eoa.get('dates') or {}) if isinstance(eoa.get('dates'), dict) else {}):   # end-of-availability entries are by family (FAS2600 covers FAS2620 and FAS2650)
            nameset.add(''.join(toks(k)))
        db = os.path.join(ROOT, 'aiq_cache.db')
        if os.path.exists(db):
            con = sqlite3.connect(db)
            unknown = {}
            for plat, model, n in con.execute("select coalesce(platform,''), coalesce(model,''), count(*) from reporting_systems group by 1,2"):
                raw = (model or plat or '').strip()
                if not raw or re.search(r'cloud|cvo|cdvm|cdvs|select|fdvm|storagegrid|^sgf?\d|^e\d|^ef\d|^\d{3,4}[a-z]?$|^unknown$|^byol$|^m\d{3}$|astra|virtual|^vsim|element|solidfire|pure', raw, re.I):
                    continue
                key = ''.join(toks(raw))
                tk = set(toks(raw)) - {'aff', 'asa', 'fas', 'netapp'}
                fam = key[:-2] + '00' if re.fullmatch(r'[a-z]+\d{4}', key) else key
                ok = key in nameset or fam in nameset or any(key == nm or key.endswith(nm) or nm.endswith(key) for nm in nameset if nm) or any(tk and tk <= sl for sl in slugs)                     or any(key in ''.join(sorted(sl)) for sl in slugs if False)
                if not ok:
                    unknown[raw] = unknown.get(raw, 0) + n
            for raw, n in sorted(unknown.items(), key=lambda x: -x[1])[:12]:
                issue('platform-unknown', f'{n} fleet system(s) run {raw}, which the platform reference (platform_hardware, end-of-availability list, current platforms) does not name')
    except Exception as e:
        issue('platform-scan', f'platform check could not run: {type(e).__name__}')

    # 6. age
    for name, key in (('version_catalog.json', 'fetchedAt'), ('ontap_release_notes.json', 'fetchedAt'), ('platform_hardware.json', 'fetchedAt'), ('derived_reference.json', 'generatedAt'),
                      ('firmware_baselines.json', '_lastUpdated'), ('eoa_database.json', '_lastUpdated')):
        d = jload(name) or {}
        t = str(d.get('_lastUpdated') if key == '_lastUpdated' else d.get(key) or '')[:10]
        _chk = str(d.get('_lastChecked') or '')[:10]   # a scanner that read the source and found nothing new has confirmed the file is current
        if _chk > t:
            t = _chk
        try:
            age = (today - datetime.strptime(t, '%Y-%m-%d').date()).days
        except ValueError:
            issue('age', f'{name} has no date')
            continue
        if age > 30:
            issue('age', f'{name} was last refreshed {age} days ago')

    if fix and changed_base:
        base['_lastUpdated'] = str(today)
        with open(os.path.join(DATA, 'firmware_baselines.json'), 'w', encoding='utf-8') as fh:
            json.dump(base, fh, indent=2, ensure_ascii=False)
    return {'at': datetime.now(timezone.utc).isoformat(), 'issues': issues, 'fixed': fixed, 'open': [] if fix and not [i for i in issues if i['code'] in ('age', 'product-behind') and not fixed] else None}


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    fix = '--fix' in argv
    rep = scan(fix=fix, offline='--offline' in argv)
    # after a fix pass, what is still wrong is what the fixes could not correct
    left = scan(fix=False, offline='--offline' in argv)['issues'] if fix else rep['issues']
    out = {'at': rep['at'], 'fixed': rep['fixed'], 'found': [i['text'] for i in rep['issues']], 'remaining': [i['text'] for i in left]}
    try:
        with open(os.path.join(DATA, 'currency_scan.json'), 'w', encoding='utf-8') as fh:
            json.dump(out, fh, indent=1)
    except OSError:
        pass
    print(f"found {len(out['found'])}, fixed {len(out['fixed'])}, remaining {len(out['remaining'])}")
    for t in out['fixed']:
        print('  fixed:', t)
    for t in out['remaining']:
        print('  remaining:', t)
    return 1 if out['remaining'] else 0


if __name__ == '__main__':
    sys.exit(main())
