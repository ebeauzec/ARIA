"""Full backup and restore of an AutoTAM installation to one compressed file.

A backup is a zip with a manifest. It holds everything that is NOT shipped with the program, so that a new install of the program can be brought back to
exactly where the old one was:

  db/aiq_cache.db      the database (a consistent copy made with SQLite's own backup call): harvested systems and the daily history, direct-read systems and their
                       results, tracked items, Success Plans, enrichment, subgroups and saved filters, the copies of the settings files
  root/<name>          aiq_config.json (accounts and tokens), aria_users.json (sign-in accounts), aria_settings.json, aria_session.key
  data/<path>          the data folder: reference data and what was learned from it, review state, library state, the knowledge base, local procedures

Left out: logs, development scratch, old backups, patches and temporary files.

The file holds secrets (Active IQ tokens, password hashes, the session key). Keep it as you would keep the settings file; whoever holds it can sign in as the owner.

Restore never overwrites while the program runs. The restore is checked (manifest, checksums, safe paths, version) and staged in restore_pending/; it is applied at
the next start, after a safety backup of what is being replaced. `python server.py --restore FILE` applies it at once on a stopped program.
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path

FORMAT = 1
ROOT_FILES = ("aiq_config.json", "aria_users.json", "aria_settings.json", "aria_session.key")
DB_NAME = "aiq_cache.db"
EXCLUDE_DIRS = {"dev", "reference_backup", "archive_unused", "__pycache__", "backups", "restore_pending"}
EXCLUDE_SUFFIX = (".log", ".patch", ".bak", ".tmp", ".pyc", "-wal", "-shm")
EXCLUDE_NAMES = {"server_console.log", "server.pid"}
BACKUP_DIR = "backups"
PENDING_DIR = "restore_pending"


class RestoreError(Exception):
    pass


def _ver(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v or ""))[:4]) or (0,)


def _sha(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def _skip(rel_parts, name):
    if any(p in EXCLUDE_DIRS for p in rel_parts):
        return True
    return name in EXCLUDE_NAMES or name.endswith(EXCLUDE_SUFFIX)


def plan(data_root, script_dir):
    """[(archive name, source path)] of everything a backup holds, without the database (it is copied separately)."""
    data_root, script_dir = Path(data_root), Path(script_dir)
    out = []
    for n in ROOT_FILES:
        p = data_root / n
        if p.is_file():
            out.append((f"root/{n}", p))
    d = script_dir / "data"
    if d.is_dir():
        for dirpath, dirnames, filenames in os.walk(d):
            rel = Path(dirpath).relative_to(d).parts
            dirnames[:] = [x for x in dirnames if x not in EXCLUDE_DIRS]
            for f in filenames:
                if _skip(rel, f):
                    continue
                p = Path(dirpath) / f
                out.append(("data/" + "/".join(rel + (f,)), p))
    return out


def estimate(data_root, script_dir):
    items = plan(data_root, script_dir)
    total = sum(p.stat().st_size for _, p in items if p.exists())
    db = Path(data_root) / DB_NAME
    return {"files": len(items) + (1 if db.exists() else 0), "bytes": total + (db.stat().st_size if db.exists() else 0)}


def create(data_root, script_dir, dest=None, app_version="", label=""):
    """Write a backup. dest: a file path, or None for backups/autotam-backup-<time>.zip under the data root. Returns {path, files, bytes, name}."""
    data_root, script_dir = Path(data_root), Path(script_dir)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    if dest is None:
        (data_root / BACKUP_DIR).mkdir(parents=True, exist_ok=True)
        dest = data_root / BACKUP_DIR / f"autotam-backup-{stamp}{('-' + label) if label else ''}.zip"
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="autotam-bk-"))
    try:
        entries = []   # (arcname, path, mtime)
        src_db = data_root / DB_NAME
        if src_db.exists():
            copy = tmp / DB_NAME
            src = sqlite3.connect(str(src_db), timeout=60)
            try:
                dst = sqlite3.connect(str(copy))
                try:
                    src.backup(dst)
                finally:
                    dst.close()
            finally:
                src.close()
            entries.append(("db/" + DB_NAME, copy, src_db.stat().st_mtime))
        for arc, p in plan(data_root, script_dir):
            entries.append((arc, p, p.stat().st_mtime))
        manifest = {"format": FORMAT, "app": "AutoTAM", "appVersion": app_version, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "label": label, "files": {}}
        part = dest.with_suffix(".zip.part")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for arc, p, mt in entries:
                try:
                    h = _sha(p)
                    zi = zipfile.ZipInfo.from_file(p, arc)
                    zi.date_time = time.localtime(mt)[:6] if mt > 315532800 else (1980, 1, 1, 0, 0, 0)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    with open(p, "rb") as fh, z.open(zi, "w", force_zip64=p.stat().st_size > (1 << 30)) as out:
                        shutil.copyfileobj(fh, out, 1 << 20)
                    manifest["files"][arc] = {"sha256": h, "size": p.stat().st_size}
                except FileNotFoundError:
                    continue   # a file that went away while the backup ran
            z.writestr("manifest.json", json.dumps(manifest, indent=1))
        os.replace(part, dest)
        return {"path": str(dest), "name": dest.name, "files": len(manifest["files"]), "bytes": dest.stat().st_size, "appVersion": app_version}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def list_backups(data_root):
    d = Path(data_root) / BACKUP_DIR
    out = []
    if d.is_dir():
        for p in d.glob("*.zip"):
            try:
                st = p.stat()
                out.append({"name": p.name, "bytes": st.st_size, "modified": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(st.st_mtime))})
            except OSError:
                pass
    return sorted(out, key=lambda x: x["modified"], reverse=True)


def _safe_target(arc, data_root, script_dir):
    """Where an archive member goes, or None for a name that is not part of a backup. Never outside the two roots."""
    if arc == "db/" + DB_NAME:
        return Path(data_root) / DB_NAME
    m = re.match(r"^root/([^/\\]+)$", arc)
    if m and m.group(1) in ROOT_FILES:
        return Path(data_root) / m.group(1)
    if arc.startswith("data/") and not arc.endswith("/"):
        rel = arc[5:]
        parts = rel.split("/")
        if any(p in ("", ".", "..") or ":" in p or "\\" in p for p in parts):
            return None
        base = (Path(script_dir) / "data").resolve()
        t = (base / rel).resolve()
        try:
            t.relative_to(base)
        except ValueError:
            return None
        return t
    return None


def verify(zip_path, app_version="", force=False):
    """Check a backup without touching anything. Returns its manifest summary or raises RestoreError."""
    try:
        z = zipfile.ZipFile(zip_path)
    except Exception:
        raise RestoreError("This is not a backup file (it is not a valid zip file).")
    with z:
        if "manifest.json" not in z.namelist():
            raise RestoreError("This zip file is not an AutoTAM backup (it has no manifest).")
        try:
            man = json.loads(z.read("manifest.json").decode("utf-8"))
        except Exception:
            raise RestoreError("The manifest of this backup cannot be read.")
        if man.get("app") != "AutoTAM" or int(man.get("format") or 0) != FORMAT:
            raise RestoreError("This is not an AutoTAM backup of a format this version can read.")
        if app_version and man.get("appVersion") and _ver(man["appVersion"]) > _ver(app_version) and not force:
            raise RestoreError(f"This backup was made by version {man['appVersion']}, which is newer than this program ({app_version}). Install the newer version first, then restore.")
        names = set(z.namelist())
        bad = z.testzip()
        if bad:
            raise RestoreError(f"The backup is damaged ({bad} cannot be read).")
        for arc, meta in man.get("files", {}).items():
            if arc not in names:
                raise RestoreError(f"The backup is incomplete: {arc} is missing.")
            h = hashlib.sha256()
            with z.open(arc) as fh:
                for b in iter(lambda: fh.read(1 << 20), b""):
                    h.update(b)
            if h.hexdigest() != meta.get("sha256"):
                raise RestoreError(f"The backup is damaged: the checksum of {arc} does not match.")
        for arc in man.get("files", {}):
            if _safe_target(arc, "/r", "/s") is None:
                raise RestoreError(f"The backup holds a file that does not belong in a backup ({arc}).")
    return {"appVersion": man.get("appVersion"), "created": man.get("created"), "label": man.get("label"), "files": len(man.get("files", {})),
            "hasDatabase": ("db/" + DB_NAME) in man.get("files", {}), "bytes": sum(int(m.get("size") or 0) for m in man.get("files", {}).values())}


def stage(upload_path, data_root, app_version="", force=False):
    """Verify an uploaded backup and keep it in restore_pending/ to be applied at the next start."""
    info = verify(upload_path, app_version, force)
    d = Path(data_root) / PENDING_DIR
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True, exist_ok=True)
    shutil.move(str(upload_path), str(d / "backup.zip"))
    (d / "pending.json").write_text(json.dumps({**info, "staged": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=1), encoding="utf-8")
    return info


def pending(data_root):
    p = Path(data_root) / PENDING_DIR / "pending.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def cancel_pending(data_root):
    shutil.rmtree(Path(data_root) / PENDING_DIR, ignore_errors=True)


def apply(zip_path, data_root, script_dir, app_version="", force=False):
    """Replace the installation's state with a backup. The program must not be running. A safety backup of the current state is made first."""
    data_root, script_dir = Path(data_root), Path(script_dir)
    info = verify(zip_path, app_version, force)
    safety = None
    if (data_root / DB_NAME).exists() or (script_dir / "data").exists():
        try:
            safety = create(data_root, script_dir, app_version=app_version, label="before-restore")["path"]
        except Exception as e:
            raise RestoreError(f"The current state could not be backed up first ({e}); nothing was changed.")
    restored = 0
    with zipfile.ZipFile(zip_path) as z:
        man = json.loads(z.read("manifest.json").decode("utf-8"))
        for arc in man["files"]:
            target = _safe_target(arc, data_root, script_dir)
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".restoring")
            with z.open(arc) as src, open(tmp, "wb") as out:
                shutil.copyfileobj(src, out, 1 << 20)
            if arc == "db/" + DB_NAME:
                for suffix in ("-wal", "-shm"):
                    try:
                        os.remove(str(target) + suffix)
                    except OSError:
                        pass
            os.replace(tmp, target)
            try:   # keep the original time: the reference data the new install ships is newer and is taken in by the next start where this copy is older
                zi = z.getinfo(arc)
                ts = time.mktime(zi.date_time + (0, 0, -1))
                os.utime(target, (ts, ts))
            except Exception:
                pass
            restored += 1
    return {**info, "restored": restored, "safetyBackup": safety}


def apply_pending(data_root, script_dir, app_version=""):
    """At start, before anything opens the database: apply a staged restore. Returns a result dict, an error dict, or None when nothing is staged."""
    data_root = Path(data_root)
    z = data_root / PENDING_DIR / "backup.zip"
    if not z.is_file():
        return None
    try:
        res = apply(z, data_root, script_dir, app_version, force=True)
        cancel_pending(data_root)
        return {"ok": True, **res}
    except Exception as e:
        shutil.rmtree(data_root / PENDING_DIR, ignore_errors=True)
        return {"ok": False, "error": str(e)}
