"""Collect one Pure Storage array (FlashArray or FlashBlade) through its REST 2.x API and reduce it to the facts AutoTAM uses.

collect(source, credential, **opts) never raises: it returns {"ok", "partial", "error", "payload", ...}. A missing endpoint (an older Purity), a refused read or
a field that is not there is recorded in payload["endpoint_errors"] / left empty, and the rest of the array is still collected, so one gap does not hide a
whole array. Every field is read defensively: the shapes follow Pure's published REST 2.x documentation as far as it could be read, and a field that was not
confirmed is read with a fallback and listed in FIELD_NOTES, so the first run on a real array shows what to correct (see diagnose()).

Capacity is kept in TB as AutoTAM keeps it for NetApp (binary terabytes: bytes / 1024^4).
"""
import time
from datetime import datetime, timezone

import pure_client as pc

TB = float(1024 ** 4)
MS_DAY = 86400000.0

# endpoints read per kind (path, what it feeds). A path missing on a given Purity release is reported, not fatal.
FA_ENDPOINTS = ["arrays", "arrays/space", "arrays/performance", "controllers", "hardware", "drives", "alerts", "volumes", "hosts", "host-groups", "connections", "pods",
                "protection-groups", "array-connections", "network-interfaces", "ports", "certificates", "admins", "directory-services", "dns"]
FB_ENDPOINTS = ["arrays", "arrays/space", "arrays/performance", "blades", "hardware", "file-systems", "buckets", "object-store-accounts", "alerts", "network-interfaces",
                "array-connections", "certificates", "admins", "directory-services", "dns"]

# fields read with a fallback because their exact place was not confirmed in the documentation that could be read
FIELD_NOTES = {
    "arrays.model": "FlashArray model: read from /arrays 'model', else from the first controller",
    "arrays/space.space.total_physical": "physical space used; /arrays 'space' is used if /arrays/space is missing",
    "alerts.state": "alerts whose state is not closed or flagged are counted as open",
    "admins.api_token": "API-token age and expiry per administrator",
    "volumes.space": "per-volume space, summarised: the largest volumes",
}


def g(d, path, default=None):
    """d['a']['b'] by 'a.b', or the default when any step is missing."""
    cur = d
    for k in path.split("."):
        if isinstance(cur, dict) and k in cur and cur[k] is not None:
            cur = cur[k]
        else:
            return default
    return cur


def num(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def tb(b):
    return round(num(b) / TB, 3) if b is not None else None


def first(items):
    return items[0] if isinstance(items, list) and items else {}


def _days_until(ms, now_ms):
    return None if ms is None else int((num(ms) - now_ms) // MS_DAY)


def collect(source, credential, connect_timeout=8, read_timeout=30, deadline=180, retries=2, scheme="https", sleep=time.sleep, endpoints=None):
    started = time.time()
    out = {"ok": False, "partial": False, "error": None, "payload": None, "api_version": "", "seen_fingerprint": "", "duration_ms": 0, "kind": ""}
    cred = credential or {}
    if not cred.get("api_token"):
        out["error"] = {"kind": "auth", "message": "no credential with an API token is set for this source", "detail": "", "status": None, "path": ""}
        return out
    c = pc.PureClient(source["host"], cred["api_token"], flavor="auto", port=source.get("port") or 443, tls=source.get("tls") or "verify", ca_file=source.get("ca_file") or None,
                      pin=source.get("pin") or None, connect_timeout=connect_timeout, read_timeout=read_timeout, deadline=deadline, retries=retries, scheme=scheme, sleep=sleep)
    try:
        c.connect()
    except pc.PureError as e:
        out["error"] = e.as_dict()
        out["seen_fingerprint"] = c.seen_fingerprint or ""
        out["duration_ms"] = int((time.time() - started) * 1000)
        c.close()
        return out
    out["api_version"], out["kind"], out["seen_fingerprint"] = c.version, c.kind, c.seen_fingerprint or ""
    raw, errs = {}, {}
    for ep in (endpoints or (FA_ENDPOINTS if c.kind == "flasharray" else FB_ENDPOINTS)):
        data, err = c.try_get(ep, default=[])
        raw[ep] = data
        if err:
            errs[ep] = err
    extra_raw, extra_missing = {}, []
    if endpoints is None and "arrays" not in errs:    # the optional extras (support, notification set-up, replica links, space history); never an error
        try:
            import direct_extra as dx
            extra_raw, extra_missing = dx.collect_pure(c, c.kind == "flasharray")
        except Exception:
            extra_raw = {}
    c.logout()
    c.close()
    if "arrays" in errs and not raw.get("arrays"):
        out["error"] = errs["arrays"]
        out["duration_ms"] = int((time.time() - started) * 1000)
        return out
    payload = normalise(raw, c.kind, c.version)
    if extra_raw:
        try:
            import direct_extra as dx
            ex, more = dx.normalise_pure(extra_raw, c.kind == "flasharray", payload["capacity"])
            if ex:
                payload["extra"] = ex
            payload["findings"] = payload["findings"] + more
            payload["extra_missing"] = extra_missing
        except Exception:
            pass
    try:    # the deeper analysis (host paths, SafeMode, snapshot freshness, space held by unused volumes, settings, network, hot volumes)
        import direct_pure_analysis as da
        analysis, more = da.analyse(raw, c.kind == "flasharray", payload, extra_raw)
        if analysis:
            payload["analysis"] = analysis
        payload["findings"] = payload["findings"] + more
    except Exception:
        pass
    payload["endpoint_errors"] = {k: {"kind": v["kind"], "detail": v["detail"]} for k, v in errs.items()}
    out.update(ok=True, partial=bool(errs), payload=payload, duration_ms=int((time.time() - started) * 1000))
    return out


# ── reduce the raw answers to facts ──────────────────────────────────────────────────────────────
def normalise(raw, kind, version, now_ms=None):
    now_ms = now_ms or datetime.now(timezone.utc).timestamp() * 1000
    fa = kind == "flasharray"
    arr = first(raw.get("arrays"))
    ctl = raw.get("controllers") or []
    model = g(arr, "model") or (first(ctl).get("model") if ctl else None) or ("FlashArray" if fa else "FlashBlade")
    ident = {"vendor": "Pure Storage", "product": "FlashArray" if fa else "FlashBlade", "name": arr.get("name") or "", "id": arr.get("id") or "", "model": model,
             "os": arr.get("os") or ("Purity//FA" if fa else "Purity//FB"), "os_version": arr.get("version") or "", "rest_version": version, "kind": kind}

    sp = first(raw.get("arrays/space")) or {}
    space = sp.get("space") if isinstance(sp.get("space"), dict) else (arr.get("space") if isinstance(arr.get("space"), dict) else {})
    cap_b = num(sp.get("capacity") or arr.get("capacity"))
    used_b = num(space.get("total_physical"))
    cap = {"capacity_tb": tb(cap_b) if cap_b else None, "used_tb": tb(used_b) if space else None, "used_pct": round(100 * used_b / cap_b, 1) if cap_b else None,
           "provisioned_tb": tb(space.get("total_provisioned")), "virtual_tb": tb(space.get("virtual")), "snapshots_tb": tb(space.get("snapshots")),
           "data_reduction": round(num(space.get("data_reduction")), 2) or None, "total_reduction": round(num(space.get("total_reduction")), 2) or None}

    pf = first(raw.get("arrays/performance")) or {}
    perf = {"read_iops": num(pf.get("reads_per_sec")), "write_iops": num(pf.get("writes_per_sec")), "read_mbps": round(num(pf.get("read_bytes_per_sec")) / 1e6, 1),
            "write_mbps": round(num(pf.get("write_bytes_per_sec")) / 1e6, 1), "read_latency_ms": round(num(pf.get("usec_per_read_op")) / 1000, 2),
            "write_latency_ms": round(num(pf.get("usec_per_write_op")) / 1000, 2)}

    def bad(x):
        return str(x.get("status", "")).lower() not in ("ok", "healthy", "ready", "online", "connected", "")
    hw = raw.get("hardware") or []
    hw_bad = [{"name": h.get("name"), "type": h.get("type"), "status": h.get("status")} for h in hw if bad(h)]
    members = raw.get("blades") if not fa else raw.get("drives")
    members_bad = [{"name": m.get("name"), "status": m.get("status")} for m in (members or []) if bad(m)]
    health = {"controllers": [{"name": c_.get("name"), "mode": c_.get("mode"), "status": c_.get("status"), "model": c_.get("model")} for c_ in ctl],
              "controllers_not_ready": [c_.get("name") for c_ in ctl if bad(c_)], "hardware_total": len(hw), "hardware_problems": hw_bad,
              ("drives_total" if fa else "blades_total"): len(members or []), ("drives_problems" if fa else "blades_problems"): members_bad}

    open_alerts = [a for a in (raw.get("alerts") or []) if str(a.get("state", "open")).lower() not in ("closed", "resolved")]
    sev = {}
    for a in open_alerts:
        sev[str(a.get("severity", "info")).lower()] = sev.get(str(a.get("severity", "info")).lower(), 0) + 1
    alerts = {"open": len(open_alerts), "by_severity": sev, "items": [{"id": a.get("id"), "severity": a.get("severity"), "name": a.get("name"), "summary": a.get("summary"), "component": a.get("component_name"),
                                                                       "created": a.get("created")} for a in sorted(open_alerts, key=lambda x: {"critical": 0, "warning": 1}.get(str(x.get("severity")).lower(), 2))[:50]]}

    inv = {}
    if fa:
        vols = [v for v in (raw.get("volumes") or []) if not v.get("destroyed")]
        big = sorted(vols, key=lambda v: -num(g(v, "space.total_physical")))[:10]
        inv = {"volumes": len(vols), "hosts": len(raw.get("hosts") or []), "host_groups": len(raw.get("host-groups") or []), "connections": len(raw.get("connections") or []),
               "volumes_largest": [{"name": v.get("name"), "physical_tb": tb(g(v, "space.total_physical")), "provisioned_tb": tb(v.get("provisioned")), "reduction": g(v, "space.data_reduction")} for v in big],
               "hosts_list": [{"name": h.get("name"), "personality": h.get("personality"), "host_group": g(h, "host_group.name"), "iqns": len(h.get("iqns") or []), "wwns": len(h.get("wwns") or [])} for h in (raw.get("hosts") or [])[:200]]}
    else:
        fs = [f for f in (raw.get("file-systems") or []) if not f.get("destroyed")]
        bk = [b for b in (raw.get("buckets") or []) if not b.get("destroyed")]
        inv = {"file_systems": len(fs), "buckets": len(bk), "object_store_accounts": len(raw.get("object-store-accounts") or []),
               "file_systems_largest": [{"name": f.get("name"), "virtual_tb": tb(g(f, "space.virtual")), "physical_tb": tb(g(f, "space.total_physical")), "nfs": bool(g(f, "nfs.enabled")), "smb": bool(g(f, "smb.enabled"))}
                                        for f in sorted(fs, key=lambda f: -num(g(f, "space.virtual")))[:10]],
               "buckets_versioning_off": [b.get("name") for b in bk if str(b.get("versioning", "none")).lower() in ("none", "unversioned")][:50]}

    prot = {"pods": [{"name": p.get("name"), "status": [a.get("status") for a in (p.get("arrays") or [])], "mediator_status": p.get("mediator_status"), "promotion": p.get("promotion_status")} for p in (raw.get("pods") or [])],
            "protection_groups": [{"name": p.get("name"), "targets": p.get("target_count"), "volumes": p.get("volume_count")} for p in (raw.get("protection-groups") or [])],
            "replication_links": [{"remote": g(a, "remote.name") or a.get("management_address"), "status": a.get("status"), "type": a.get("type")} for a in (raw.get("array-connections") or [])]}

    certs = [{"name": c_.get("name"), "status": c_.get("status"), "days_left": _days_until(c_.get("valid_to"), now_ms)} for c_ in (raw.get("certificates") or [])]
    admins = raw.get("admins") or []
    ds_ = raw.get("directory-services") or []
    sec = {"admins": len(admins), "admins_token_no_expiry": [a.get("name") for a in admins if isinstance(a.get("api_token"), dict) and not g(a, "api_token.expires_at") and g(a, "api_token.created_at")],
           "admin_names": [a.get("name") for a in admins][:50], "directory_service_enabled": any(d.get("enabled") for d in ds_) if ds_ else None,
           "certificates": certs, "dns_servers": sorted({n for d in (raw.get("dns") or []) for n in (d.get("nameservers") or [])}),
           "network_interfaces": len(raw.get("network-interfaces") or [])}

    findings = derive_findings(ident, cap, perf, health, alerts, prot, sec, inv)
    summary = {"used_tb": cap["used_tb"], "capacity_tb": cap["capacity_tb"], "used_pct": cap["used_pct"], "data_reduction": cap["data_reduction"], "read_iops": perf["read_iops"],
               "write_iops": perf["write_iops"], "read_latency_ms": perf["read_latency_ms"], "write_latency_ms": perf["write_latency_ms"], "alerts_open": alerts["open"],
               "alerts_critical": sev.get("critical", 0), "volumes": inv.get("volumes", inv.get("file_systems"))}
    return {"identity": ident, "capacity": cap, "performance": perf, "health": health, "alerts": alerts, "inventory": inv, "protection": prot, "security": sec, "findings": findings,
            "summary": summary, "collected": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def derive_findings(ident, cap, perf, health, alerts, prot, sec, inv):
    """Things worth a person's attention that follow directly from what the array reported. No threshold is invented beyond the ones NetApp-side AutoTAM already uses (80 and 90% capacity)."""
    f = []

    def add(fid, sev, title, detail, evidence=None):
        f.append({"id": fid, "severity": sev, "title": title, "detail": detail, "evidence": evidence or {}})
    p = cap.get("used_pct")
    if p is not None and p >= 90:
        add("capacity-90", "critical", "Array capacity is above 90%", f"{p}% of {cap['capacity_tb']} TB is used.", {"used_pct": p})
    elif p is not None and p >= 80:
        add("capacity-80", "warning", "Array capacity is above 80%", f"{p}% of {cap['capacity_tb']} TB is used.", {"used_pct": p})
    if health["controllers_not_ready"]:
        add("controller-state", "critical", "A controller is not ready", ", ".join(health["controllers_not_ready"]), {"controllers": health["controllers_not_ready"]})
    if health["hardware_problems"]:
        add("hardware-status", "warning", f"{len(health['hardware_problems'])} hardware component(s) not in a normal state", ", ".join(f"{h['name']} ({h['status']})" for h in health["hardware_problems"][:8]), {"components": health["hardware_problems"][:20]})
    mem = health.get("drives_problems") if "drives_problems" in health else health.get("blades_problems")
    if mem:
        add("member-status", "warning", f"{len(mem)} drive(s) or blade(s) not healthy", ", ".join(f"{m['name']} ({m['status']})" for m in mem[:8]), {"members": mem[:20]})
    crit = alerts["by_severity"].get("critical", 0)
    if crit:
        add("alerts-critical", "critical", f"{crit} critical alert(s) open on the array", "; ".join(str(a.get("summary") or a.get("name")) for a in alerts["items"] if str(a.get("severity")).lower() == "critical")[:300], {"count": crit})
    for l in prot["replication_links"]:
        if str(l.get("status") or "").lower() not in ("connected", "replicating", "ok", ""):
            add("replication-link", "warning", "A replication connection is not connected", f"{l.get('remote')}: {l.get('status')}", l)
    for p_ in prot["pods"]:
        if p_.get("mediator_status") and str(p_["mediator_status"]).lower() not in ("online", "ok"):
            add("pod-mediator", "warning", "A pod's mediator is not online", f"{p_['name']}: {p_['mediator_status']}", p_)
    for c_ in sec["certificates"]:
        if c_["days_left"] is not None and c_["days_left"] < 30:
            add("certificate-expiry", "warning" if c_["days_left"] >= 0 else "critical", "A certificate is about to expire" if c_["days_left"] >= 0 else "A certificate has expired", f"{c_['name']}: {c_['days_left']} days", c_)
    if sec["admins_token_no_expiry"]:
        add("admin-token-no-expiry", "info", "Administrator API tokens never expire", ", ".join(sec["admins_token_no_expiry"][:10]), {"admins": sec["admins_token_no_expiry"][:30]})
    if sec["directory_service_enabled"] is False:
        add("directory-service-off", "info", "No directory service is enabled", "Administrators sign in with local accounts only.", {})
    if inv.get("buckets_versioning_off"):
        add("bucket-versioning-off", "info", f"{len(inv['buckets_versioning_off'])} bucket(s) without versioning", ", ".join(inv["buckets_versioning_off"][:8]), {"buckets": inv["buckets_versioning_off"][:30]})
    return f


def diagnose(source, credential, **kw):
    """A report for the first run on a real array: which endpoints answered, which fields were found, which fallbacks were used. No data values, only names."""
    r = collect(source, credential, **kw)
    if not r["ok"]:
        return {"ok": False, "error": r["error"]}
    pl = r["payload"]
    return {"ok": True, "kind": r["kind"], "api_version": r["api_version"], "endpoint_errors": pl["endpoint_errors"], "field_notes": FIELD_NOTES,
            "missing_facts": [k for k, v in {"model": pl["identity"]["model"], "capacity": pl["capacity"]["capacity_tb"], "used": pl["capacity"]["used_tb"], "reduction": pl["capacity"]["data_reduction"],
                                              "performance": pl["performance"]["read_iops"] or pl["performance"]["write_iops"], "controllers": pl["health"]["controllers"]}.items() if not v]}
