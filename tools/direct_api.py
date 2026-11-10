"""The web API of AutoTAM's direct collection, as plain functions so the server needs only a few lines to expose it (and tests need no server).

    handle(ctx, method, route, query, body) -> (status, object)      or (status, ("text/csv", text)) for the CSV export

`ctx` carries the Store, the data directory and the run manager. Everything here is for administrators (the server's role check refuses the rest by default:
paths it does not list are closed to viewers). Secrets go in through POST /api/direct/credentials and never come out again: no route returns them.

Routes
  GET  /api/direct/status                 settings, counts, last runs, whether a run is going, credential names (never secrets), per-source outcome
  GET  /api/direct/sources                the configured sources
  POST /api/direct/sources                {source} or {sources: [...]} add or update (by vendor + host + port)
  POST /api/direct/sources/delete         {id}
  POST /api/direct/import                 {csv, dry_run}  bulk add/update from CSV text (addresses and labels only)
  GET  /api/direct/export                 CSV of the sources
  POST /api/direct/credentials            {name, api_token} or {name, username, password}
  POST /api/direct/credentials/delete     {name}
  POST /api/direct/test                   {id} collect one source now and say what happened
  POST /api/direct/collect                {ids, vendors, learn_pins} start a run in the background (one at a time)
  GET  /api/direct/result?id=             the latest collection of one source, with its facts
  GET  /api/direct/fleet                  the facts of every source that was reached (what the app overlays on its data)
  POST /api/direct/settings               {enabled, interval_hours, workers, per_site, min_age_minutes}
"""
import json
import os
import threading
import time
from datetime import datetime, timezone

import direct_collect as dcol
import direct_store as ds

DEFAULT_SETTINGS = {"enabled": False, "interval_hours": 12, "workers": 8, "per_site": 3, "min_age_minutes": 30}


class Context:
    def __init__(self, data_dir):
        self.data_dir = str(data_dir)
        self.store = ds.Store(os.path.join(self.data_dir, "aiq_cache.db"), os.path.join(self.data_dir, "direct_credentials.json"))
        self.settings_path = os.path.join(self.data_dir, "direct_settings.json")
        self.lock = threading.Lock()
        self.run = {"running": False, "done": 0, "total": 0, "started": None, "summary": None, "errors": []}
        self.library_running = False
        self.after_run = None      # called (no arguments) after a collection run: the server mirrors the reads into the history and reporting tables
        self.adapter_opts = {}     # extra options for the adapters (the tests use plain HTTP and no waiting)
        if os.environ.get("ARIA_DIRECT_PLAIN_HTTP") == "1":   # test switch only: lets a development server read the simulated systems, which have no certificate
            self.adapter_opts["scheme"] = "http"

    def start_library_sweep(self):
        """Refresh the Pure library from the NVD in the background (one at a time). False when one is already running."""
        with self.lock:
            if self.library_running:
                return False
            self.library_running = True

        def work():
            try:
                import pure_library as pl
                pl.sweep(self.data_dir)
            except Exception:
                pass
            finally:
                self.library_running = False
        threading.Thread(target=work, name="pure-library", daemon=True).start()
        return True

    # ── settings ──────────────────────────────────────────────────────────────────────────────────
    def settings(self):
        d = dict(DEFAULT_SETTINGS)
        try:
            with open(self.settings_path, encoding="utf-8") as fh:
                d.update({k: v for k, v in json.load(fh).items() if k in DEFAULT_SETTINGS})
        except (OSError, ValueError):
            pass
        return d

    def save_settings(self, new):
        d = self.settings()
        for k, default in DEFAULT_SETTINGS.items():
            if k in new:
                v = new[k]
                if isinstance(default, bool):
                    d[k] = bool(v) if not isinstance(v, str) else v.strip().lower() in ("1", "true", "yes", "on")
                else:
                    try:
                        d[k] = max(1, min(int(v), 168 if k == "interval_hours" else 64 if k in ("workers", "per_site") else 10080))
                    except (TypeError, ValueError):
                        pass
        tmp = self.settings_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1)
        os.replace(tmp, self.settings_path)
        return d

    # ── a run in the background ───────────────────────────────────────────────────────────────────
    def start_run(self, ids=None, vendors=None, learn_pins=False, force=True, **adapter_opts):
        """Start a collection in a thread. Returns (started, reason). Only one run at a time."""
        with self.lock:
            if self.run["running"]:
                return False, "a collection is already running"
            st = self.settings()
            self.run = {"running": True, "done": 0, "total": 0, "started": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "summary": None, "errors": []}

        def progress(done, total, r):
            self.run["done"], self.run["total"] = done, total

        def work():
            try:
                summary = dcol.run(self.store, ids=ids, vendors=vendors, workers=st["workers"], per_site=st["per_site"], min_age_minutes=st["min_age_minutes"], force=force, learn_pins=learn_pins,
                                   progress=progress, **{**self.adapter_opts, **adapter_opts})
                self.run["summary"] = summary
                if self.after_run:
                    try:
                        self.after_run()
                    except Exception as e:   # the mirror is best-effort and never fails the run
                        self.run["errors"].append("mirror: " + repr(e)[:200])
            except Exception as e:   # a run must never leave the flag set
                self.run["errors"].append(repr(e)[:300])
            finally:
                self.run["running"] = False
        threading.Thread(target=work, name="direct-collect", daemon=True).start()
        return True, ""


class Scheduler(threading.Thread):
    """Runs a collection every `interval_hours` while collection is enabled and at least one source exists. Does nothing otherwise, so a system that never
    configures a source never has this thread do any work."""

    def __init__(self, ctx, poll_seconds=300, log=print):
        super().__init__(name="direct-scheduler", daemon=True)
        self.ctx, self.poll, self.log, self._halt = ctx, poll_seconds, log, threading.Event()
        self.last = 0.0

    def stop(self):
        self._halt.set()

    def run(self):
        while not self._halt.wait(self.poll):
            try:
                st = self.ctx.settings()
                if not st["enabled"] or time.time() - self.last < st["interval_hours"] * 3600:
                    continue
                if not self.ctx.store.sources(enabled_only=True):
                    continue
                started, why = self.ctx.start_run(force=False)
                if started:
                    self.last = time.time()
                    self.log("  [DIRECT] scheduled collection started")
            except Exception as e:
                self.log("  [DIRECT] scheduler: " + repr(e)[:200])


def _src_public(s):
    out = {k: s[k] for k in ("id", "label", "vendor", "host", "port", "customer", "site", "credential", "tls", "pin", "ca_file", "enabled", "tags", "notes", "label_auto", "identity_key", "resolved_at") if k in s}
    try:
        out["resolved"] = json.loads(s.get("resolved") or "{}") if s.get("resolved") else {}
    except (TypeError, ValueError):
        out["resolved"] = {}
    return out


def _status_row(r):
    out = _src_public(r)
    out.update({k: r.get(k) for k in ("collected_at", "ok", "duration_ms", "error_kind", "error_detail", "partial", "api_version", "seen_fingerprint")})
    return out


def handle(ctx, method, route, query, body):
    st = ctx.store
    route = route.rstrip("/")
    body = body if isinstance(body, dict) else {}
    try:
        if route == "/api/direct/dark-site":      # no connection leaves the local network (tools/dark_site.py)
            import dark_site as ds
            if method == "POST":
                ds.configure(body.get("enabled") if "enabled" in body else None, body.get("allow") if isinstance(body.get("allow"), list) else None)
            return 200, dict(ds.settings(), ok=True)
        if method == "GET" and route == "/api/direct/status":
            _, dup = st.primary_ids()
            rows = [dict(_status_row(r), duplicate_of=dup.get(r["id"])) for r in st.status()]
            try:
                import dark_site as ds
                dark = ds.settings()
            except Exception:
                dark = {"enabled": False, "allow": []}
            return 200, {"ok": True, "dark_site": dark, "settings": ctx.settings(), "running": dict(ctx.run), "sources": rows, "credentials": st.credential_names(), "runs": st.last_runs(5),
                         "counts": {"sources": len(rows), "reached": sum(1 for r in rows if r.get("ok")), "failed": sum(1 for r in rows if r.get("ok") == 0), "never": sum(1 for r in rows if r.get("ok") is None)}}
        if method == "GET" and route == "/api/direct/sources":
            return 200, {"ok": True, "sources": [_src_public(s) for s in st.sources()]}
        if method == "POST" and route == "/api/direct/sources":
            items = body.get("sources") if isinstance(body.get("sources"), list) else [body.get("source") or body]
            res = {"added": 0, "updated": 0, "errors": []}
            for i, it in enumerate(items):
                try:
                    what, _ = st.upsert_source(it)
                    res[what] += 1
                except ValueError as e:
                    res["errors"].append({"index": i, "problem": str(e)})
            return (200 if not res["errors"] else 207), dict(res, ok=not res["errors"])
        if method == "POST" and route == "/api/direct/sources/delete":
            return 200, {"ok": True, "deleted": st.delete_source(int(body.get("id") or 0))}
        if method == "POST" and route == "/api/direct/import":
            r = st.import_csv(str(body.get("csv") or ""), dry_run=bool(body.get("dry_run")))
            return 200, dict(r, ok=not r["errors"], dry_run=bool(body.get("dry_run")))
        if method == "GET" and route == "/api/direct/export":
            return 200, ("text/csv; charset=utf-8", st.export_csv())
        if method == "POST" and route == "/api/direct/credentials":
            fields = {k: body.get(k) for k in ("api_token", "username", "password", "app_id", "private_key", "key_id") if body.get(k)}
            st.set_credential(body.get("name"), fields)
            return 200, {"ok": True, "credentials": st.credential_names()}
        if method == "POST" and route == "/api/direct/credentials/delete":
            return 200, {"ok": True, "deleted": st.delete_credential(str(body.get("name") or "")), "credentials": st.credential_names()}
        if method == "POST" and route == "/api/direct/test":
            s = st.source(int(body.get("id") or 0))
            if not s:
                return 404, {"ok": False, "error": "no such source"}
            r = dcol.collect_one(st, s, learn_pins=bool(body.get("learn_pins")), **ctx.adapter_opts)
            return 200, {"ok": True, "result": r, "status": _status_row(next((x for x in st.status() if x["id"] == s["id"]), {}))}
        if method == "POST" and route == "/api/direct/collect":
            ids = [int(i) for i in body.get("ids") or []] or None
            vendors = [str(v) for v in body.get("vendors") or []] or None
            started, why = ctx.start_run(ids=ids, vendors=vendors, learn_pins=bool(body.get("learn_pins")))
            return (202 if started else 409), {"ok": started, "message": "collection started" if started else why}
        if method == "GET" and route == "/api/direct/result":
            r = st.result(int((query.get("id") or ["0"])[0] or 0))
            return (200, {"ok": True, "result": r}) if r else (404, {"ok": False, "error": "no result yet"})
        if method == "GET" and route == "/api/direct/fleet":
            out = []
            _, dup = st.primary_ids()   # the same system added under two addresses is listed once
            for s in st.sources():
                if s["id"] in dup:
                    continue
                r = st.result(s["id"])
                if r and r["ok"] and r.get("payload"):
                    base = {"source": _src_public(s), "collected_at": r["collected_at"], "partial": bool(r["partial"]), "api_version": r["api_version"]}
                    if isinstance(r["payload"].get("systems"), list):   # a cloud source (Pure1): one entry per array it manages
                        for n, f in enumerate(r["payload"]["systems"]):
                            out.append(dict(base, source=dict(base["source"], label=(f.get("identity") or {}).get("name") or base["source"]["label"], via=base["source"]["label"]), facts=f, history=[]))
                    else:
                        out.append(dict(base, facts=r["payload"], history=st.history(s["id"], 120)))
            return 200, {"ok": True, "systems": out}
        if method == "GET" and route == "/api/direct/demo":     # the demo estate shown while demo mode is on (reference/demo/direct_demo.json, built by tools/dev/build_demo_direct.py)
            p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reference", "demo", "direct_demo.json")
            try:
                with open(p, encoding="utf-8") as fh:
                    return 200, json.load(fh)
            except (OSError, ValueError):
                return 404, {"ok": False, "error": "no demo data"}
        if method == "GET" and route == "/api/direct/library":
            import pure_library as pl
            return 200, {"ok": True, "library": dict(pl.status(ctx.data_dir), running=ctx.library_running)}
        if method == "POST" and route == "/api/direct/library/sweep":
            return (202 if ctx.start_library_sweep() else 409), {"ok": True}
        if method == "POST" and route == "/api/direct/library/import":
            import pure_library as pl
            r = pl.import_releases(ctx.data_dir, body.get("text"), body.get("format"), body.get("source") or "imported in Settings")
            return 200, dict(r, ok=not r["errors"] or bool(r["added"] or r["updated"]))
        if method == "POST" and route == "/api/direct/settings":
            return 200, {"ok": True, "settings": ctx.save_settings(body)}
    except ValueError as e:
        return 400, {"ok": False, "error": str(e)}
    except Exception as e:   # never take the server's request thread down
        return 500, {"ok": False, "error": "internal error: " + repr(e)[:200]}
    return 404, {"ok": False, "error": "unknown route"}
