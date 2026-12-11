"""
reference_pack.py - export AutoTAM's reference and enrichment data as one file, and import such a file on another AutoTAM.

A pack is a zip with a manifest.json (format, date, AutoTAM version, and the path, size and SHA-256 of every file) and the files themselves under their own
relative paths. It holds everything this installation knows that does not come from Active IQ: the results of the enrichment sources (security advisories and their
resolutions, CISA known exploited vulnerabilities, the knowledge base, version catalogue, end-of-availability and platform hardware data, release notes), the
curated reference tables (firmware baselines, interoperability, derived reference), the matching rules, the remediation procedures with their verification
record, and the NetApp reference library copy. Nothing pulled from Active IQ goes in (systems, risks, cases, contracts, the OS version data Active IQ
returns), and nothing about a customer, no token, cache, setting or record kept by this installation.

Export refuses to run unless the sensitive-data guard is available and finds nothing (so it is a development-machine action). Import needs nothing but this
module: it accepts only the listed paths, checks every file against the manifest, keeps a copy of what it replaces and records the import.

    python tools/reference_pack.py export [out.zip]      python tools/reference_pack.py inspect pack.zip      python tools/reference_pack.py import pack.zip
"""
import hashlib
import io
import json
import os
import shutil
import sys
import time
import zipfile
from datetime import datetime, timezone

FORMAT = 1
KIND = 'aria-reference-pack'
ENRICH_SEED = 'enrich_cache_seed.json'   # the version and CVE enrichment from public sources (the enrich_cache table), written from the database when a pack is built
DATA_FILES = [
    'security_bulletins.json', 'advisory_index.json', 'advisory_resolutions.json', 'cisa_kev.json', 'knowledge_base.json', 'version_catalog.json',
    'discovered_products.json', 'eoa_database.json', 'platform_hardware.json', 'ontap_release_notes.json', 'derived_reference.json',
    'firmware_baselines.json', 'imt_interop.json', 'ems_events.json', 'page_links.json', 'command_matrix.json', 'upgrade_checks.json', 'advisory_seed.json', 'kb_reviewed.json', 'playbook_verification.json',
    'reference_library.js', 'library_update_state.json', 'library_resolved.json', ENRICH_SEED,
]
ROOT_FILES = ['resolution_rules.json', 'tools/playbooks.json']
TREES = ['reference/netapp-library']
TEXT_EXT = ('.json', '.md', '.txt', '.csv', '.html', '.js')
MAX_FILE = 80 * 1024 * 1024
MAX_TOTAL = 250 * 1024 * 1024
RECORD = 'reference_imports.json'
BACKUPS = 'reference_backup'


class PackError(Exception):
    pass


def allowed_paths():
    return ['data/' + f for f in DATA_FILES] + ROOT_FILES


def _is_allowed(rel):
    if not rel or rel.startswith('/') or '\\' in rel or ':' in rel or '..' in rel.split('/') or rel.endswith('/'):
        return False
    return rel in allowed_paths() or any(rel.startswith(t + '/') and rel.lower().endswith(TEXT_EXT) for t in TREES)


def _dest(base_dir, rel):
    """Where a file lives on this installation. A copy of the rules in data/ overrides the one next to the program, so it is the one to replace when it exists."""
    if rel == 'resolution_rules.json' and os.path.exists(os.path.join(base_dir, 'data', 'resolution_rules.json')):
        return os.path.join(base_dir, 'data', 'resolution_rules.json')
    return os.path.join(base_dir, *rel.split('/'))


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _version(base_dir):
    try:
        with open(os.path.join(base_dir, 'version.json'), 'r', encoding='utf-8') as fh:
            return str(json.load(fh).get('version') or '')
    except Exception:
        return ''


def _collect(base_dir):
    out = []
    for rel in allowed_paths():
        p = os.path.join(base_dir, *rel.split('/'))
        if os.path.isfile(p):
            out.append((rel, p))
    for t in TREES:
        root = os.path.join(base_dir, *t.split('/'))
        for d, _, names in os.walk(root):
            for n in sorted(names):
                rel = os.path.relpath(os.path.join(d, n), base_dir).replace('\\', '/')
                if _is_allowed(rel):
                    out.append((rel, os.path.join(d, n)))
    return out


def _scrub_json(data):
    """The same file with every text that the compliance rules stop (links into NetApp's sign-in area, support-bulletin ids) cleaned the way the shipped files
    are; a link that is only that link is dropped from its list. The file is left byte for byte as it was when nothing needed cleaning."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import guard_compliance as gc
    n = [0]

    def walk(o):
        if isinstance(o, dict):
            return {k: walk(v) for k, v in o.items()}
        if isinstance(o, list):
            out = [walk(v) for v in o]
            return [v for v, w in zip(out, o) if not (v == '' and w != '')]
        if isinstance(o, str) and gc.scan_line(o):
            t = gc.strip_gated_links(gc.scrub_text(o)).strip()
            if t != o:
                n[0] += 1
            return t
        return o
    obj = walk(json.loads(data.decode('utf-8')))
    return json.dumps(obj, indent=2, ensure_ascii=False).encode('utf-8') if n[0] else data


def _guard(files):
    """The sensitive-data and compliance guards over every text file: nothing leaves this machine in a pack that they would stop in a commit."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import guard_sensitive as g
        matcher = g._Matcher()
    except Exception as e:
        raise PackError('A pack can only be made where the sensitive-data guard is available (the development machine): ' + str(e)[:120])
    found = []
    for rel, data in files:
        if rel.lower().endswith(TEXT_EXT):
            found.extend(g.scan_text(rel, data.decode('utf-8', errors='replace'), matcher))
    if found:
        lines = ['%s line %s: %s (%s)' % (f[0], f[1], f[2], f[3]) for f in found[:12]]
        raise PackError('The guard found %d item(s) that must not leave this machine; nothing was written:\n' % len(found) + '\n'.join(lines))


def _write_enrich_seed(base_dir):
    """Write data/enrich_cache_seed.json from the enrich_cache table of this machine (public sources only: docs.netapp.com version pages, NVD), so a new installation, or a
    site with no internet, starts with the enrichment already done. Nothing is written when there is no database or no rows."""
    import sqlite3
    for dbp in (os.path.join(base_dir, 'aiq_cache.db'), os.path.join(base_dir, 'data', 'aiq_cache.db')):
        if not os.path.isfile(dbp):
            continue
        try:
            db = sqlite3.connect('file:%s?mode=ro' % dbp.replace('\\', '/'), uri=True, timeout=30)
            try:
                rows = db.execute('SELECT cache_key, result_json, fetched_at, source FROM enrich_cache ORDER BY cache_key').fetchall()
            finally:
                db.close()
        except sqlite3.Error:
            continue
        if rows:
            out = os.path.join(base_dir, 'data', ENRICH_SEED)
            # the database drops old rows; a seed already written keeps its rows that the database no longer has (a pack never ships less enrichment than the one before)
            keep = {}
            try:
                with open(out, 'r', encoding='utf-8') as fh:
                    for x in (json.load(fh).get('rows') or []):
                        if isinstance(x, dict) and x.get('key'):
                            keep[x['key']] = x
            except (OSError, ValueError, AttributeError):
                keep = {}
            for r in rows:
                keep[r[0]] = {'key': r[0], 'json': r[1], 'fetchedAt': r[2], 'source': r[3]}
            with open(out, 'w', encoding='utf-8') as fh:
                json.dump({'_comment': 'Enrichment from public sources (docs.netapp.com, NVD): loaded into the enrich_cache table on start; a row that exists is kept.',
                           'rows': [keep[k] for k in sorted(keep)]}, fh, indent=1, ensure_ascii=False)
        return


def sync_local_procedures(base_dir):
    """A procedure the nightly upkeep or a session approved into data/playbooks_local.json must also be in the shipped tools/playbooks.json, or a new installation never gets it.
    Copies every approved local-only procedure across; returns their ids."""
    loc, shp = os.path.join(base_dir, 'data', 'playbooks_local.json'), os.path.join(base_dir, 'tools', 'playbooks.json')
    try:
        with open(loc, 'r', encoding='utf-8') as fh:
            ld = json.load(fh)
        with open(shp, 'r', encoding='utf-8', newline='') as fh:
            raw = fh.read()
        sd = json.loads(raw)
    except (OSError, ValueError):
        return []
    def lst(d):
        v = d.get('playbooks')
        return v if isinstance(v, list) else list((v or {}).values())
    have = {x.get('id') for x in lst(sd)}
    add = [x for x in lst(ld) if x.get('status') == 'approved' and x.get('id') and x['id'] not in have]
    if add:
        nl = '\r\n' if '\r\n' in raw else '\n'
        if isinstance(sd.get('playbooks'), list):
            sd['playbooks'].extend(add)
        else:
            for x in add:
                sd['playbooks'][x['id']] = x
        with open(shp, 'w', encoding='utf-8', newline='') as fh:
            ind = len(raw.split('\n', 2)[1]) - len(raw.split('\n', 2)[1].lstrip(' '))   # keep the file's own indent and ending so the git diff is only the added procedures
            fh.write(json.dumps(sd, indent=ind or 1, ensure_ascii=False).replace('\n', nl) + (nl if raw.endswith('\n') else ''))
    return [x['id'] for x in add]


def build(base_dir, check=True):
    """The pack as bytes. Raises PackError if the guard objects, or if there is nothing to pack."""
    try:
        sync_local_procedures(base_dir)
    except Exception:
        pass
    try:
        if os.path.join(base_dir, 'tools') not in sys.path:
            sys.path.insert(0, os.path.join(base_dir, 'tools'))
        import library_updater as _lu   # the ledger of queue items resolved on this machine ships with the pack
        _lu.export_resolved(os.path.join(base_dir, 'data'))
    except Exception:
        pass
    try:
        _write_enrich_seed(base_dir)
    except OSError:
        pass
    files = []
    for rel, p in _collect(base_dir):
        with open(p, 'rb') as fh:
            data = fh.read()
        if check and rel.lower().endswith('.json'):
            try:
                data = _scrub_json(data)
            except ImportError as e:
                raise PackError('A pack can only be made where the guards are available (the development machine): ' + str(e)[:120])
        if len(data) > MAX_FILE:
            raise PackError('%s is larger than %d MB' % (rel, MAX_FILE // 1048576))
        files.append((rel, data))
    if not files:
        raise PackError('No reference files were found to pack')
    if sum(len(d) for _, d in files) > MAX_TOTAL:
        raise PackError('The pack would be larger than %d MB' % (MAX_TOTAL // 1048576))
    if check:
        _guard(files)
    manifest = {'format': FORMAT, 'kind': KIND, 'created': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'ariaVersion': _version(base_dir),
                'files': [{'path': r, 'size': len(d), 'sha256': _sha(d)} for r, d in files]}
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr('manifest.json', json.dumps(manifest, indent=1))
        for rel, data in files:
            z.writestr(rel, data)
    return bio.getvalue()


def _read(zip_bytes):
    """The manifest and the verified contents of a pack, or PackError."""
    try:
        z = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except Exception:
        raise PackError('This is not a zip file')
    try:
        man = json.loads(z.read('manifest.json').decode('utf-8'))
    except Exception:
        raise PackError('This is not an AutoTAM reference pack (no manifest)')
    if man.get('kind') != KIND or man.get('format') != FORMAT:
        raise PackError('This is not an AutoTAM reference pack of a format this AutoTAM understands')
    entries = man.get('files')
    if not isinstance(entries, list) or not entries:
        raise PackError('The pack lists no files')
    names = set(z.namelist())
    total, out = 0, {}
    for e in entries:
        rel = str((e or {}).get('path') or '')
        if not _is_allowed(rel):
            raise PackError('The pack contains a path that is not reference data: ' + rel[:80])
        if rel not in names:
            raise PackError('The pack lists %s but does not contain it' % rel)
        info = z.getinfo(rel)
        if info.file_size > MAX_FILE:
            raise PackError('%s is too large' % rel)
        total += info.file_size
        if total > MAX_TOTAL:
            raise PackError('The pack is too large')
        data = z.read(rel)
        if _sha(data) != e.get('sha256') or len(data) != e.get('size'):
            raise PackError('%s does not match the manifest: the file is damaged or was changed' % rel)
        if rel.lower().endswith('.json'):
            try:
                json.loads(data.decode('utf-8'))
            except Exception:
                raise PackError('%s is not valid JSON' % rel)
        out[rel] = data
    return man, out


def _last_import(base_dir):
    try:
        with open(os.path.join(base_dir, 'data', RECORD), 'r', encoding='utf-8') as fh:
            rec = json.load(fh)
        return (rec.get('imports') or [{}])[0]
    except Exception:
        return {}


def inspect(base_dir, zip_bytes):
    """What importing this pack would do: {created, ariaVersion, files: [{path, status}], new, changed, same, older}."""
    man, files = _read(zip_bytes)
    rows = []
    for rel, data in files.items():
        p = _dest(base_dir, rel)
        if not os.path.exists(p):
            st = 'new'
        else:
            with open(p, 'rb') as fh:
                st = 'same' if _sha(fh.read()) == _sha(data) else 'changed'
        rows.append({'path': rel, 'status': st})
    last = _last_import(base_dir)
    return {'created': man.get('created', ''), 'ariaVersion': man.get('ariaVersion', ''), 'files': rows,
            'new': sum(r['status'] == 'new' for r in rows), 'changed': sum(r['status'] == 'changed' for r in rows), 'same': sum(r['status'] == 'same' for r in rows),
            'older': bool(last.get('created') and man.get('created', '') < last['created']), 'lastImported': last.get('created', '')}


def apply(base_dir, zip_bytes, force=False):
    """Import a pack. Files that are the same are left alone; files that are replaced are copied to data/reference_backup/<time>/ first."""
    info = inspect(base_dir, zip_bytes)
    if info['older'] and not force:
        raise PackError('This pack (%s) is older than the one imported last (%s); import it only if you mean to go back' % (info['created'], info['lastImported']))
    man, files = _read(zip_bytes)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    bdir = os.path.join(base_dir, 'data', BACKUPS, stamp)
    done = 0
    for r in info['files']:
        if r['status'] == 'same':
            continue
        rel, data = r['path'], files[r['path']]
        p = _dest(base_dir, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if os.path.exists(p):
            b = os.path.join(bdir, *rel.split('/'))
            os.makedirs(os.path.dirname(b), exist_ok=True)
            shutil.copy2(p, b)
        tmp = p + '.importing'
        with open(tmp, 'wb') as fh:
            fh.write(data)
        os.replace(tmp, p)
        done += 1
    rec_path = os.path.join(base_dir, 'data', RECORD)
    try:
        with open(rec_path, 'r', encoding='utf-8') as fh:
            rec = json.load(fh)
    except Exception:
        rec = {}
    imports = rec.get('imports') or []
    imports.insert(0, {'at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'created': info['created'], 'ariaVersion': info['ariaVersion'],
                       'applied': done, 'unchanged': info['same'], 'backup': stamp if done else ''})
    os.makedirs(os.path.dirname(rec_path), exist_ok=True)
    with open(rec_path, 'w', encoding='utf-8') as fh:
        json.dump({'imports': imports[:20]}, fh, indent=1)
    root = os.path.join(base_dir, 'data', BACKUPS)   # keep the last five backups
    try:
        for old in sorted(os.listdir(root))[:-5]:
            shutil.rmtree(os.path.join(root, old), ignore_errors=True)
    except OSError:
        pass
    return dict(info, applied=done, backup=stamp if done else '')


SEED = os.path.join('reference', 'seed', 'seed_pack.zip')


def refresh_seed(base_dir):
    """Rebuild the pack that ships with the program (reference/seed/seed_pack.zip) from this machine's reference data, only when its contents differ from the shipped one
    (so a release that changed no reference data does not add a new binary to git). Returns True when the file was written. Needs the guards (development machine)."""
    data = build(base_dir)
    dest = os.path.join(base_dir, SEED)
    try:
        with open(dest, 'rb') as fh:
            _, old = _read(fh.read())
        _, new = _read(data)
        if old == new:
            return False
    except (PackError, OSError):
        pass
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest + '.tmp', 'wb') as fh:
        fh.write(data)
    os.replace(dest + '.tmp', dest)
    return True


def seed_status(base_dir):
    """What the program was shipped with: the pack built into this version and when this machine last took it in (data/seed_applied.json)."""
    out = {}
    try:
        with open(os.path.join(base_dir, 'data', 'seed_applied.json'), 'r', encoding='utf-8') as fh:
            out = json.load(fh) or {}
    except (OSError, ValueError):
        pass
    try:
        with open(os.path.join(base_dir, SEED), 'rb') as fh:
            man, _ = _read(fh.read())
        out = dict(out, shippedCreated=man.get('created', ''), shippedVersion=man.get('ariaVersion', ''))
    except (PackError, OSError):
        pass
    return out


def seed_missing(base_dir):
    """First start on a new installation (for example a site with no internet): fill in the reference datasets that are not there yet from the pack shipped with the program.
    Files that already exist are never touched. Returns the number of files written."""
    src = os.path.join(base_dir, SEED)
    if not os.path.exists(src):
        return 0
    try:
        with open(src, 'rb') as fh:
            man, files = _read(fh.read())
    except (PackError, OSError):
        return 0
    n = 0
    for rel, data in files.items():
        if not rel.startswith('data/'):
            continue
        p = _dest(base_dir, rel)
        if os.path.exists(p):
            continue
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + '.importing', 'wb') as fh:
            fh.write(data)
        os.replace(p + '.importing', p)
        n += 1
    return n


def seed_refresh(base_dir):
    """Start of the program after an update from GitHub: the pack that ships with this version is newer than the reference data on this machine.
    A dataset that is missing is written; a dataset that exists is replaced only when the file on disk is OLDER than the moment the pack was built
    (so data this machine harvested after that is never overwritten); each replaced file is copied to data/reference_backup/<time>/ first.
    Runs once per pack (data/seed_applied.json). Returns (written, replaced)."""
    src = os.path.join(base_dir, SEED)
    if not os.path.exists(src):
        return 0, 0
    try:
        with open(src, 'rb') as fh:
            man, files = _read(fh.read())
    except (PackError, OSError):
        return 0, 0
    created = str(man.get('created') or '')
    mark = os.path.join(base_dir, 'data', 'seed_applied.json')
    try:
        with open(mark, 'r', encoding='utf-8') as fh:
            if (json.load(fh) or {}).get('created') == created:
                return seed_missing(base_dir), 0
    except (OSError, ValueError):
        pass
    try:
        built = datetime.fromisoformat(created).timestamp()
    except ValueError:
        return seed_missing(base_dir), 0
    stamp = time.strftime('%Y%m%d-%H%M%S')
    written = replaced = 0
    for rel, data in files.items():
        if not rel.startswith('data/'):
            continue
        p = _dest(base_dir, rel)
        if os.path.exists(p):
            try:
                if os.path.getmtime(p) >= built:
                    continue
                with open(p, 'rb') as fh:
                    if _sha(fh.read()) == _sha(data):
                        continue
                b = os.path.join(base_dir, 'data', BACKUPS, stamp, *rel.split('/'))
                os.makedirs(os.path.dirname(b), exist_ok=True)
                shutil.copy2(p, b)
            except OSError:
                continue
            replaced += 1
        else:
            written += 1
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + '.importing', 'wb') as fh:
            fh.write(data)
        os.replace(p + '.importing', p)
    try:
        with open(mark, 'w', encoding='utf-8') as fh:
            json.dump({'created': created, 'ariaVersion': man.get('ariaVersion', ''), 'at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'written': written, 'replaced': replaced}, fh)
    except OSError:
        pass
    return written, replaced


def main(argv):
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if len(argv) >= 1 and argv[0] == 'export':
        out = argv[1] if len(argv) > 1 else 'AutoTAM-reference-update-%s.zip' % time.strftime('%Y-%m-%d')
        try:
            data = build(base)
        except PackError as e:
            print(e); return 1
        with open(out, 'wb') as fh:
            fh.write(data)
        print('Wrote %s (%.1f MB)' % (out, len(data) / 1048576)); return 0
    if len(argv) >= 1 and argv[0] == 'refresh-seed':
        try:
            print('Seed pack rewritten.' if refresh_seed(base) else 'Seed pack already current.'); return 0
        except PackError as e:
            print(e); return 1
    if len(argv) >= 2 and argv[0] in ('inspect', 'import'):
        with open(argv[1], 'rb') as fh:
            data = fh.read()
        try:
            res = inspect(base, data) if argv[0] == 'inspect' else apply(base, data, force='--force' in argv)
        except PackError as e:
            print(e); return 1
        print(json.dumps({k: v for k, v in res.items() if k != 'files'}, indent=1))
        for r in res['files']:
            if r['status'] != 'same':
                print('  %-8s %s' % (r['status'], r['path']))
        return 0
    print(__doc__); return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
