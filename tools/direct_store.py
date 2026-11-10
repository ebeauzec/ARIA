"""Where AutoTAM keeps the systems it collects from directly (Pure Storage arrays, and NetApp ONTAP, E-Series and StorageGRID systems), the credentials used,
and what each collection returned.

Nothing here changes what AutoTAM already does: the tables are created on first use and nothing reads them unless a source is configured.

  * sources      one row per system: vendor, address, customer, site, how to trust its certificate, which credential to use
  * credentials  kept in their own file (direct_credentials.json, git-ignored, owner-only where the system allows it), never in the database, never
                 returned by any function here except to the collector: a listing says only *that* a credential exists. A credential can be shared by
                 many sources (one read-only account per customer or site), or a source can carry its own.
  * results      the latest collection of each source (payload as JSON) and a small daily summary, so trends can be built without any other history
  * runs         one row per collection run: how many sources were reached and why the others were not

The CSV import/export carries addresses and labels only. A secret never travels in a CSV.
"""
import csv
import io
import json
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timezone

VENDORS = ("auto", "pure", "pure1", "ontap", "santricity", "storagegrid")   # "auto": the type is found from the system itself (tools/direct_identify.py)
TLS_MODES = ("verify", "pin", "insecure")
CSV_COLUMNS = ["label", "vendor", "host", "port", "customer", "site", "credential", "tls", "pin", "ca_file", "enabled", "tags", "notes"]
DEFAULT_PORT = {"auto": 0, "pure": 443, "pure1": 443, "ontap": 443, "santricity": 8443, "storagegrid": 443}   # 0: each type is tried on its own port
_HOST_RX = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.\-]{0,251}[A-Za-z0-9])?$|^\[[0-9A-Fa-f:.]+\]$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS direct_sources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  label TEXT NOT NULL, vendor TEXT NOT NULL, host TEXT NOT NULL, port INTEGER NOT NULL,
  customer TEXT DEFAULT '', site TEXT DEFAULT '', credential TEXT DEFAULT '',
  tls TEXT NOT NULL DEFAULT 'verify', pin TEXT DEFAULT '', ca_file TEXT DEFAULT '',
  enabled INTEGER NOT NULL DEFAULT 1, tags TEXT DEFAULT '', notes TEXT DEFAULT '',
  added_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  label_auto INTEGER NOT NULL DEFAULT 0, resolved TEXT DEFAULT '', resolved_at TEXT DEFAULT '', identity_key TEXT DEFAULT '',
  UNIQUE (vendor, host, port)
);
CREATE TABLE IF NOT EXISTS direct_results (
  source_id INTEGER PRIMARY KEY, collected_at TEXT NOT NULL, ok INTEGER NOT NULL, duration_ms INTEGER DEFAULT 0,
  error_kind TEXT DEFAULT '', error_detail TEXT DEFAULT '', seen_fingerprint TEXT DEFAULT '', api_version TEXT DEFAULT '',
  payload TEXT DEFAULT '', partial INTEGER DEFAULT 0, notes TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS direct_daily (
  source_id INTEGER NOT NULL, day TEXT NOT NULL, summary TEXT NOT NULL, PRIMARY KEY (source_id, day)
);
CREATE TABLE IF NOT EXISTS direct_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, finished_at TEXT DEFAULT '', total INTEGER DEFAULT 0,
  reached INTEGER DEFAULT 0, failed INTEGER DEFAULT 0, summary TEXT DEFAULT ''
);
"""


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean_host(h):
    """A bare host name or address: no scheme, path, port or credentials. Returns '' when it is not one."""
    h = str(h or "").strip()
    h = re.sub(r"^[a-z][a-z0-9+.-]*://", "", h, flags=re.I)
    h = h.split("/")[0].split("?")[0]
    if "@" in h:
        h = h.rsplit("@", 1)[1]
    if h.startswith("["):
        end = h.find("]")
        h = h[:end + 1] if end > 0 else ""
    elif h.count(":") == 1:
        h = h.split(":")[0]
    return h if _HOST_RX.match(h) else ""


class Store:
    def __init__(self, db_path, cred_path):
        self.db_path, self.cred_path = str(db_path), str(cred_path)
        self._lock = threading.Lock()
        self._ready = False

    # ── database ──────────────────────────────────────────────────────────────────────────────────
    def _db(self):
        db = sqlite3.connect(self.db_path, timeout=30)
        db.row_factory = sqlite3.Row
        if not self._ready:
            db.executescript(SCHEMA)
            have = {r[1] for r in db.execute("PRAGMA table_info(direct_sources)")}
            for col, ddl in (("label_auto", "INTEGER NOT NULL DEFAULT 0"), ("resolved", "TEXT DEFAULT ''"), ("resolved_at", "TEXT DEFAULT ''"), ("identity_key", "TEXT DEFAULT ''")):
                if col not in have:   # a database made before the system's own name was read
                    db.execute(f"ALTER TABLE direct_sources ADD COLUMN {col} {ddl}")
            db.commit()
            self._ready = True
        return db

    # ── sources ───────────────────────────────────────────────────────────────────────────────────
    def validate(self, s):
        """(clean dict, [problems]) for one source."""
        out, bad = {}, []
        out["vendor"] = str(s.get("vendor") or "").strip().lower()
        if out["vendor"] not in VENDORS:
            bad.append("vendor must be one of " + ", ".join(VENDORS))
        out["host"] = clean_host(s.get("host") or ("api.pure1.purestorage.com" if out["vendor"] == "pure1" else ""))
        if not out["host"]:
            bad.append("host is missing or not a host name or address")
        try:
            out["port"] = int(s.get("port") or DEFAULT_PORT.get(out["vendor"], 443))
            if not (1 <= out["port"] <= 65535 or (out["port"] == 0 and out["vendor"] == "auto")):
                raise ValueError
        except (TypeError, ValueError):
            out["port"] = DEFAULT_PORT.get(out["vendor"], 443)
            bad.append("port must be 1-65535")
        out["label"] = str(s.get("label") or out["host"]).strip()[:120] or out["host"]
        out["label_auto"] = 1 if out["label"] == out["host"] else 0   # no name typed: the system's own name is used once it is read
        out["customer"] = str(s.get("customer") or "").strip()[:120]
        out["site"] = str(s.get("site") or "").strip()[:120]
        out["credential"] = str(s.get("credential") or "").strip()[:80]
        out["tls"] = str(s.get("tls") or "verify").strip().lower()
        if out["tls"] not in TLS_MODES:
            bad.append("tls must be one of " + ", ".join(TLS_MODES))
            out["tls"] = "verify"
        out["pin"] = re.sub(r"[^0-9a-fA-F]", "", str(s.get("pin") or "")).lower()
        if out["tls"] == "pin" and out["pin"] and len(out["pin"]) != 64:
            bad.append("pin must be a SHA-256 fingerprint (64 hex digits)")
        out["ca_file"] = str(s.get("ca_file") or "").strip()[:300]
        en = s.get("enabled", True)
        out["enabled"] = 0 if str(en).strip().lower() in ("0", "false", "no", "off", "n") else 1
        out["tags"] = str(s.get("tags") or "").strip()[:200]
        out["notes"] = str(s.get("notes") or "").strip()[:400]
        return out, bad

    def upsert_source(self, s):
        """Add or update by (vendor, host, port). Returns ('added'|'updated', id) or raises ValueError with the problems."""
        c, bad = self.validate(s)
        if bad:
            raise ValueError("; ".join(bad))
        t = now()
        with self._lock:
            db = self._db()
            try:
                if c["vendor"] == "auto":   # the same address under a type that was already found is the same system
                    row = db.execute("SELECT id, label, label_auto FROM direct_sources WHERE host=? AND (port=? OR ?=0) ORDER BY id LIMIT 1", (c["host"], c["port"], c["port"])).fetchone()
                else:
                    row = db.execute("SELECT id, label, label_auto FROM direct_sources WHERE vendor=? AND host=? AND port=?", (c["vendor"], c["host"], c["port"])).fetchone()
                    if not row:   # an earlier automatic row of this address becomes this type
                        row = db.execute("SELECT id, label, label_auto FROM direct_sources WHERE vendor='auto' AND host=? AND (port=? OR port=0)", (c["host"], c["port"])).fetchone()
                        if row:
                            db.execute("UPDATE direct_sources SET vendor=?, port=? WHERE id=?", (c["vendor"], c["port"], row["id"]))
                if row:
                    label, auto = (row["label"], row["label_auto"]) if c["label_auto"] else (c["label"], 0)
                    db.execute("UPDATE direct_sources SET label=?, label_auto=?, customer=?, site=?, credential=?, tls=?, pin=?, ca_file=?, enabled=?, tags=?, notes=?, updated_at=? WHERE id=?",
                               (label, auto, c["customer"], c["site"], c["credential"], c["tls"], c["pin"], c["ca_file"], c["enabled"], c["tags"], c["notes"], t, row["id"]))
                    db.commit()
                    return "updated", row["id"]
                cur = db.execute("INSERT INTO direct_sources (label, vendor, host, port, customer, site, credential, tls, pin, ca_file, enabled, tags, notes, added_at, updated_at, label_auto) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                 (c["label"], c["vendor"], c["host"], c["port"], c["customer"], c["site"], c["credential"], c["tls"], c["pin"], c["ca_file"], c["enabled"], c["tags"], c["notes"], t, t, c["label_auto"]))
                db.commit()
                return "added", cur.lastrowid
            finally:
                db.close()

    def set_vendor(self, source_id, vendor, port=None):
        """An automatic source found out what it is: record the type (and the port that answered)."""
        with self._lock:
            db = self._db()
            try:
                if port:
                    db.execute("UPDATE direct_sources SET vendor=?, port=? WHERE id=?", (vendor, int(port), int(source_id)))
                else:
                    db.execute("UPDATE direct_sources SET vendor=? WHERE id=?", (vendor, int(source_id)))
                db.commit()
            except sqlite3.IntegrityError:   # another row already is this type, host and port: keep the automatic one as it is
                pass
            finally:
                db.close()

    def set_resolved(self, source_id, resolved):
        """What the system itself says it is (name, serial, model, release, nodes, management addresses). A label the owner did not type is replaced by the system's name."""
        if not isinstance(resolved, dict):
            return
        with self._lock:
            db = self._db()
            try:
                row = db.execute("SELECT label, label_auto FROM direct_sources WHERE id=?", (int(source_id),)).fetchone()
                if not row:
                    return
                label = resolved.get("name") if (row["label_auto"] and resolved.get("name")) else row["label"]
                db.execute("UPDATE direct_sources SET resolved=?, resolved_at=?, identity_key=?, label=? WHERE id=?",
                           (json.dumps(resolved, separators=(",", ":")), now(), str(resolved.get("key") or "")[:200], str(label)[:120], int(source_id)))
                db.commit()
            finally:
                db.close()

    def set_pin(self, source_id, fingerprint):
        """Record the fingerprint seen on a first connection so later connections are held to it."""
        with self._lock:
            db = self._db()
            try:
                db.execute("UPDATE direct_sources SET pin=?, tls='pin', updated_at=? WHERE id=?", (re.sub(r"[^0-9a-fA-F]", "", fingerprint).lower(), now(), int(source_id)))
                db.commit()
            finally:
                db.close()

    def delete_source(self, source_id):
        with self._lock:
            db = self._db()
            try:
                for t in ("direct_results", "direct_daily"):
                    db.execute(f"DELETE FROM {t} WHERE source_id=?", (int(source_id),))
                n = db.execute("DELETE FROM direct_sources WHERE id=?", (int(source_id),)).rowcount
                db.commit()
                return n
            finally:
                db.close()

    def sources(self, vendor=None, enabled_only=False):
        db = self._db()
        try:
            q, a = "SELECT * FROM direct_sources", []
            w = []
            if vendor:
                w.append("vendor=?")
                a.append(vendor)
            if enabled_only:
                w.append("enabled=1")
            if w:
                q += " WHERE " + " AND ".join(w)
            return [dict(r) for r in db.execute(q + " ORDER BY customer, site, label", a)]
        finally:
            db.close()

    def primary_ids(self):
        """The same system can be added twice under two addresses (the cluster address and a node address, the two controllers of an array, a name and an IP).
        Returns (set of ids to use, {id: label of the one used instead}). Per identity key the source read most recently wins; ties go to the lowest id."""
        best, dup = {}, {}
        for r in self.status():
            key = r.get("identity_key") or ""
            if not key:
                continue
            rank = (1 if r.get("ok") == 1 else 0, str(r.get("collected_at") or ""), -int(r["id"]))
            if key not in best or rank > best[key][0]:
                best[key] = (rank, r)
        keep = {v[1]["id"] for v in best.values()}
        for r in self.status():
            key = r.get("identity_key") or ""
            if key and r["id"] not in keep:
                dup[r["id"]] = best[key][1]["label"]
        return keep, dup

    def source(self, source_id):
        db = self._db()
        try:
            r = db.execute("SELECT * FROM direct_sources WHERE id=?", (int(source_id),)).fetchone()
            return dict(r) if r else None
        finally:
            db.close()

    # ── CSV ───────────────────────────────────────────────────────────────────────────────────────
    def import_csv(self, text, dry_run=False):
        """Add or update sources from CSV text. Returns {'added', 'updated', 'errors': [(line, problem)], 'rows'}. A bad row is reported and skipped, the rest are applied."""
        rd = csv.DictReader(io.StringIO(text.lstrip("﻿")))
        names = [(n or "").strip().lower() for n in (rd.fieldnames or [])]
        res = {"added": 0, "updated": 0, "errors": [], "rows": 0}
        if "host" not in names:
            res["errors"].append((1, "the first line must name the columns, and one of them must be host"))
            return res
        rd.fieldnames = names
        for i, row in enumerate(rd, start=2):
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if k}
            if not any(row.values()):
                continue
            res["rows"] += 1
            for secret in ("password", "token", "api_token", "secret", "api-token"):
                if row.get(secret):
                    res["errors"].append((i, f"a column named {secret} was ignored: a secret never goes in a CSV; name a credential instead"))
                    row[secret] = ""
            try:
                if dry_run:
                    _, bad = self.validate(row)
                    if bad:
                        raise ValueError("; ".join(bad))
                    continue
                what, _ = self.upsert_source(row)
                res[what] += 1
            except ValueError as e:
                res["errors"].append((i, str(e)))
        return res

    def export_csv(self):
        out = io.StringIO()
        w = csv.writer(out, lineterminator="\n")
        w.writerow(CSV_COLUMNS)
        for s in self.sources():
            w.writerow([s["label"], s["vendor"], s["host"], s["port"], s["customer"], s["site"], s["credential"], s["tls"], s["pin"], s["ca_file"], s["enabled"], s["tags"], s["notes"]])
        return out.getvalue()

    # ── credentials ───────────────────────────────────────────────────────────────────────────────
    def _read_creds(self):
        try:
            with open(self.cred_path, encoding="utf-8") as fh:
                d = json.load(fh)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def set_credential(self, name, fields):
        """fields: for Pure {'api_token'}, for ONTAP, E-Series and StorageGRID {'username', 'password'}. Replaces the credential of that name."""
        name = str(name or "").strip()[:80]
        if not name or not isinstance(fields, dict) or not fields:
            raise ValueError("a credential needs a name and its fields")
        clean = {k: str(v) for k, v in fields.items() if k in ("api_token", "username", "password", "app_id", "private_key", "key_id") and str(v)}
        if not clean:
            raise ValueError("nothing to store: give api_token, or username and password")
        with self._lock:
            d = self._read_creds()
            d[name] = dict(clean, updated=now())
            tmp = self.cred_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(d, fh, indent=1)
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, self.cred_path)

    def delete_credential(self, name):
        with self._lock:
            d = self._read_creds()
            if name in d:
                del d[name]
                with open(self.cred_path, "w", encoding="utf-8") as fh:
                    json.dump(d, fh, indent=1)
                return True
            return False

    def credential_names(self):
        """What exists, never the secrets: [{'name', 'kind', 'updated', 'used_by'}]."""
        d = self._read_creds()
        uses = {}
        for s in self.sources():
            uses[s["credential"]] = uses.get(s["credential"], 0) + 1
        return [{"name": n, "kind": "token" if "api_token" in v else "pure1" if "app_id" in v else "login", "updated": v.get("updated", ""), "used_by": uses.get(n, 0)} for n, v in sorted(d.items())]

    def credential_for(self, source):
        """The secret fields for a source: for the collector only."""
        return self._read_creds().get(source.get("credential") or "", None)

    # ── results ───────────────────────────────────────────────────────────────────────────────────
    def save_result(self, source_id, ok, payload=None, error=None, duration_ms=0, seen_fingerprint="", api_version="", partial=False, notes=""):
        err = error or {}
        with self._lock:
            db = self._db()
            try:
                db.execute("INSERT OR REPLACE INTO direct_results (source_id, collected_at, ok, duration_ms, error_kind, error_detail, seen_fingerprint, api_version, payload, partial, notes) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (int(source_id), now(), 1 if ok else 0, int(duration_ms), err.get("kind", ""), str(err.get("detail", ""))[:300], seen_fingerprint, api_version,
                            json.dumps(payload, separators=(",", ":")) if payload is not None else "", 1 if partial else 0, notes[:400]))
                if ok and isinstance(payload, dict) and payload.get("summary"):
                    db.execute("INSERT OR REPLACE INTO direct_daily (source_id, day, summary) VALUES (?,?,?)",
                               (int(source_id), datetime.now(timezone.utc).strftime("%Y-%m-%d"), json.dumps(payload["summary"], separators=(",", ":"))))
                db.commit()
            finally:
                db.close()

    def result(self, source_id, with_payload=True):
        db = self._db()
        try:
            r = db.execute("SELECT * FROM direct_results WHERE source_id=?", (int(source_id),)).fetchone()
            if not r:
                return None
            d = dict(r)
            pl = d.pop("payload", "")
            if with_payload:
                try:
                    d["payload"] = json.loads(pl) if pl else None
                except ValueError:
                    d["payload"] = None
            return d
        finally:
            db.close()

    def history(self, source_id, days=400):
        db = self._db()
        try:
            rows = db.execute("SELECT day, summary FROM direct_daily WHERE source_id=? ORDER BY day DESC LIMIT ?", (int(source_id), int(days))).fetchall()
            out = []
            for r in reversed(rows):
                try:
                    out.append({"day": r["day"], **json.loads(r["summary"])})
                except ValueError:
                    pass
            return out
        finally:
            db.close()

    def status(self):
        """One row per source with the outcome of its last collection, for the status page."""
        db = self._db()
        try:
            rows = db.execute("""SELECT s.*, r.collected_at, r.ok, r.duration_ms, r.error_kind, r.error_detail, r.partial, r.api_version, r.seen_fingerprint, r.notes AS result_notes
                                 FROM direct_sources s LEFT JOIN direct_results r ON r.source_id = s.id ORDER BY s.customer, s.site, s.label""").fetchall()
            return [dict(r) for r in rows]
        finally:
            db.close()

    # ── runs ──────────────────────────────────────────────────────────────────────────────────────
    def start_run(self, total):
        with self._lock:
            db = self._db()
            try:
                cur = db.execute("INSERT INTO direct_runs (started_at, total) VALUES (?,?)", (now(), int(total)))
                db.commit()
                return cur.lastrowid
            finally:
                db.close()

    def finish_run(self, run_id, reached, failed, summary):
        with self._lock:
            db = self._db()
            try:
                db.execute("UPDATE direct_runs SET finished_at=?, reached=?, failed=?, summary=? WHERE id=?", (now(), int(reached), int(failed), json.dumps(summary)[:4000], int(run_id)))
                db.commit()
            finally:
                db.close()

    def last_runs(self, n=10):
        db = self._db()
        try:
            return [dict(r) for r in db.execute("SELECT * FROM direct_runs ORDER BY id DESC LIMIT ?", (int(n),))]
        finally:
            db.close()
