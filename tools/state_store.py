"""Owner state kept in the database as well as in files.

Two tables in the cache database (aiq_cache.db):

  app_kv       key/value state of the browser (custom subgroups, saved filters, ...), so it no longer lives only in one browser's localStorage.
  file_mirror  a copy of each owner-edited settings file (aiq_config.json, ...). The file stays the working copy: a manual edit of the file is written to
               the database; when the file is missing or still blank after a re-installation, it is restored from the database.

Secrets already sit in the files, so the mirror holds nothing the files do not. Browser tokens are never accepted by the key/value store.
"""
import hashlib
import json
import re
import threading
import time
from pathlib import Path

KV_KEY_RE = re.compile(r'^(aiq|aria|autotam)_[A-Za-z0-9_]{1,80}$')
KV_REFUSED = re.compile(r'token|password|secret|credential', re.I)
KV_MAX_BYTES = 2_000_000

_lock = threading.Lock()


def ensure(db):
    db.execute("CREATE TABLE IF NOT EXISTS app_kv (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS file_mirror (name TEXT PRIMARY KEY, content TEXT NOT NULL, sha256 TEXT NOT NULL, updated_at TEXT NOT NULL)")
    db.commit()


def _now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def key_ok(key):
    return bool(isinstance(key, str) and KV_KEY_RE.match(key) and not KV_REFUSED.search(key))


def kv_all(db):
    ensure(db)
    return {k: v for k, v in db.execute("SELECT key, value FROM app_kv")}


def kv_set(db, key, value):
    """Store one value (a string). An empty string deletes the key. Returns True when stored."""
    if not key_ok(key) or not isinstance(value, str) or len(value.encode('utf-8')) > KV_MAX_BYTES:
        return False
    ensure(db)
    if key == 'aiq_custom_groups':   # a list that gets shorter keeps the longer one as 'aiq_custom_groups_previous': an emptied list once wiped the owner's subgroups with no way back
        try:
            row = db.execute("SELECT value FROM app_kv WHERE key = ?", (key,)).fetchone()
            old = json.loads(row[0]) if row else []
            new = json.loads(value) if value else []
            if isinstance(old, list) and old and isinstance(new, list) and len(new) < len(old):
                db.execute("INSERT INTO app_kv (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                           ('aiq_custom_groups_previous', row[0], _now()))
        except (ValueError, TypeError):
            pass
    if value == '':
        db.execute("DELETE FROM app_kv WHERE key = ?", (key,))
    else:
        db.execute("INSERT INTO app_kv (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at", (key, value, _now()))
    db.commit()
    return True


# ── file mirror ─────────────────────────────────────────────────────

def _blank(name, text):
    if not text or not text.strip():
        return True
    try:
        obj = json.loads(text)
    except Exception:
        return False
    if obj in ({}, [], None):
        return True
    if isinstance(obj, dict):
        return not any(obj.values())   # the blank template a fresh install writes has only empty values
    return False


def mirror_files(db, files):
    """files: {name: Path}. Brings the files and the database into step, once. Returns {name: 'saved' | 'restored' | 'same' | 'none'}.
    A file that has content and differs from the copy is written to the database (a manual edit). A missing or blank file is restored from the copy."""
    ensure(db)
    out = {}
    with _lock:
        for name, path in files.items():
            path = Path(path)
            try:
                text = path.read_text(encoding='utf-8') if path.exists() else ''
            except Exception:
                out[name] = 'none'
                continue
            row = db.execute("SELECT content, sha256 FROM file_mirror WHERE name = ?", (name,)).fetchone()
            if _blank(name, text):
                if row and not _blank(name, row[0]):
                    try:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(row[0], encoding='utf-8')
                        out[name] = 'restored'
                    except Exception:
                        out[name] = 'none'
                else:
                    out[name] = 'none'
                continue
            sha = hashlib.sha256(text.encode('utf-8')).hexdigest()
            if row and row[1] == sha:
                out[name] = 'same'
                continue
            db.execute("INSERT INTO file_mirror (name, content, sha256, updated_at) VALUES (?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET content = excluded.content, sha256 = excluded.sha256, updated_at = excluded.updated_at",
                       (name, text, sha, _now()))
            db.commit()
            out[name] = 'saved'
    return out


def watch(db_factory, files, every=30, log=None):
    """Background thread: keeps the mirror in step with the files (manual edits and the app's own writes)."""
    def run():
        while True:
            time.sleep(every)
            try:
                db = db_factory()
                try:
                    r = mirror_files(db, files)
                finally:
                    db.close()
                if log and any(v in ('saved', 'restored') for v in r.values()):
                    log('  [MIRROR] ' + ', '.join(f'{k}: {v}' for k, v in r.items() if v in ('saved', 'restored')))
            except Exception:
                pass
    t = threading.Thread(target=run, daemon=True, name='file-mirror')
    t.start()
    return t
