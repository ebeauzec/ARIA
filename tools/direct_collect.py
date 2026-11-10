"""The collector: runs the adapters of every configured source, in parallel, within limits, and records what each returned.

  * parallel, but bounded: `workers` collections at once, and at most `per_site` at once on the same site (so a small link is not flooded)
  * every source has its own time budget (inside the adapter's client); one slow or dead system never holds up the others
  * a result is saved per source whatever happened, so a status page can say which systems were reached, which were not and why
  * "pin" mode with no fingerprint yet learns it on the first connection (trust on first use) when `learn_pins` is on, and holds every later connection to it
  * a source collected less than `min_age_minutes` ago is skipped unless `force` is set, so a schedule and a manual run do not repeat each other

Nothing here runs unless something calls it: AutoTAM's server starts it only when at least one source is configured and the owner has turned collection on.
"""
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

ADAPTER_MODULES = {"pure": "direct_pure", "pure1": "direct_pure1", "ontap": "direct_ontap", "santricity": "direct_santricity", "storagegrid": "direct_storagegrid"}


def adapter(vendor):
    """The collect function of a vendor, or None when that adapter is not available in this build."""
    name = ADAPTER_MODULES.get(vendor)
    if not name:
        return None
    try:
        mod = __import__(name)
    except ImportError:
        return None
    return getattr(mod, "collect", None)


def _age_minutes(iso):
    try:
        t = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - t).total_seconds() / 60
    except (TypeError, ValueError):
        return None


def _identify(store, source, scheme="https", sleep=time.sleep, **_):
    """A source typed with an address only: find out what answers there, record the type, and return the source with it. (source, error or None)"""
    import direct_identify
    r = direct_identify.identify(source, store.credential_for(source), scheme=scheme, sleep=sleep)
    if not r.get("ok"):
        return source, r.get("error") or {"kind": "unknown-array", "message": "the type of system could not be found", "detail": "", "status": None, "path": ""}
    store.set_vendor(source["id"], r["vendor"], r.get("port"))
    fresh = store.source(source["id"]) or dict(source, vendor=r["vendor"], port=r.get("port") or source.get("port"))
    return fresh, None


def _alternates(source):
    """Other management addresses this system reported earlier (not the one that just failed)."""
    try:
        import json
        res = json.loads(source.get("resolved") or "{}")
    except (TypeError, ValueError):
        return []
    return [a for a in (res.get("addresses") or []) if a and a != source.get("host")][:4]


def collect_one(store, source, learn_pins=False, **adapter_opts):
    """Collect one source and save the result. Returns a short dict for the run summary."""
    started = time.time()
    if source.get("vendor") == "auto":
        source, ierr = _identify(store, source, **adapter_opts)
        if ierr:
            store.save_result(source["id"], False, None, error=ierr)
            return {"id": source["id"], "label": source["label"], "ok": False, "error": ierr, "seconds": round(time.time() - started, 1)}
    fn = adapter(source["vendor"])
    if fn is None:
        err = {"kind": "unsupported", "message": "no collector for " + source["vendor"] + " in this build", "detail": "", "status": None, "path": ""}
        store.save_result(source["id"], False, None, error=err)
        return {"id": source["id"], "label": source["label"], "ok": False, "error": err, "seconds": 0}
    cred = store.credential_for(source)
    try:
        res = fn(source, cred, **adapter_opts)
    except Exception as e:   # an adapter must not take the run down: report it as an internal error of that source
        res = {"ok": False, "error": {"kind": "internal", "message": "the collector failed for this system", "detail": repr(e)[:300], "status": None, "path": ""}, "payload": None}
    if not res.get("ok") and (res.get("error") or {}).get("kind") in ("dns", "refused", "timeout", "network"):   # the address is down: try another one the system itself reported earlier
        for alt in _alternates(source):
            try:
                r2 = fn(dict(source, host=alt), cred, **adapter_opts)
            except Exception:
                continue
            if r2.get("ok"):
                if isinstance(r2.get("payload"), dict) and isinstance(r2["payload"].get("identity"), dict):
                    r2["payload"]["identity"]["answered_by"] = alt
                res = r2
                break
    if res.get("ok") and source["vendor"] in ("pure", "pure1") and isinstance(res.get("payload"), dict):   # what the Pure library knows about the Purity release (never fails the collection)
        try:
            import pure_library
            pure_library.enrich(res["payload"], os.path.dirname(store.db_path))
        except Exception:
            pass
    if learn_pins and source.get("tls") == "pin" and not source.get("pin") and res.get("seen_fingerprint"):
        store.set_pin(source["id"], res["seen_fingerprint"])
    if res.get("ok"):   # what the system calls itself replaces a label the owner did not type, and tells duplicates apart
        try:
            import direct_identify
            store.set_resolved(source["id"], direct_identify.resolved_from_payload(source["vendor"], res.get("payload"), source))
        except Exception:
            pass
    store.save_result(source["id"], bool(res.get("ok")), res.get("payload"), error=res.get("error"), duration_ms=res.get("duration_ms") or int((time.time() - started) * 1000),
                      seen_fingerprint=res.get("seen_fingerprint", ""), api_version=res.get("api_version", ""), partial=bool(res.get("partial")))
    return {"id": source["id"], "label": source["label"], "ok": bool(res.get("ok")), "partial": bool(res.get("partial")), "error": res.get("error"), "seconds": round(time.time() - started, 1)}


def run(store, ids=None, vendors=None, workers=8, per_site=3, min_age_minutes=0, force=True, learn_pins=False, progress=None, **adapter_opts):
    """Collect every enabled source (or the given ids/vendors). Returns the run summary and records it."""
    todo = [s for s in store.sources(enabled_only=True) if (not ids or s["id"] in set(ids)) and (not vendors or s["vendor"] in set(vendors))]
    if not force and min_age_minutes:
        due = []
        for s in todo:
            r = store.result(s["id"], with_payload=False)
            age = _age_minutes(r["collected_at"]) if r else None
            if age is None or age >= min_age_minutes:
                due.append(s)
        todo = due
    run_id = store.start_run(len(todo))
    sems, lock = {}, threading.Lock()

    def site_sem(s):
        key = (s.get("customer") or "", s.get("site") or s["host"].rsplit(".", 1)[0])
        with lock:
            return sems.setdefault(key, threading.BoundedSemaphore(max(1, per_site)))

    def task(s):
        with site_sem(s):
            return collect_one(store, s, learn_pins=learn_pins, **adapter_opts)

    results = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = {ex.submit(task, s): s for s in todo}
        for f in as_completed(futs):
            try:
                r = f.result()
            except Exception as e:   # collect_one catches its own; this is the last guard
                s = futs[f]
                r = {"id": s["id"], "label": s["label"], "ok": False, "error": {"kind": "internal", "detail": repr(e)[:200]}, "seconds": 0}
            results.append(r)
            if progress:
                progress(len(results), len(todo), r)
    reached = sum(1 for r in results if r["ok"])
    by_kind = {}
    for r in results:
        if not r["ok"]:
            k = (r.get("error") or {}).get("kind", "unknown")
            by_kind[k] = by_kind.get(k, 0) + 1
    summary = {"run": run_id, "total": len(todo), "reached": reached, "failed": len(results) - reached, "partial": sum(1 for r in results if r.get("partial")), "failed_by_kind": by_kind,
               "slowest": sorted(({"label": r["label"], "seconds": r["seconds"]} for r in results), key=lambda x: -x["seconds"])[:5]}
    store.finish_run(run_id, reached, summary["failed"], summary)
    return summary
