"""Collect one E-Series array through SANtricity Web Services (embedded in the controllers of the E2800, E5700, EF300, EF600 and newer; port 8443 by default,
base path /devmgr/v2) and reduce it to the facts AutoTAM uses. Active IQ gives AutoTAM almost no capacity or health detail for E-Series, so this reads the array's own
pools, drives, controllers and its Recovery Guru failures. Read-only (GET only). Embedded Web Services manages only the array it is installed on (system id 1);
a Web Services Proxy that manages many arrays is a separate source type, not covered here.
"""
import time
from datetime import datetime, timezone

import direct_rest as dr
import pure_client as pc
from direct_pure import g, num

TB = float(1024 ** 4)
BASE = "/devmgr/v2/storage-systems/1"
ENDPOINTS = [("system", BASE), ("controllers", BASE + "/controllers"), ("drives", BASE + "/drives"), ("pools", BASE + "/storage-pools"),
             ("volumes", BASE + "/volumes"), ("hosts", BASE + "/hosts"), ("failures", BASE + "/failures"), ("hardware", BASE + "/hardware-inventory"),
             ("asup", "/devmgr/v2/device-asup")]   # AutoSupport settings are array-independent in Web Services; fail-soft, field names read defensively (unverified live)


def collect(source, credential, connect_timeout=8, read_timeout=45, deadline=240, retries=2, scheme="https", sleep=time.sleep, endpoints=None):
    started = time.time()
    out = {"ok": False, "partial": False, "error": None, "payload": None, "api_version": "", "seen_fingerprint": "", "duration_ms": 0, "kind": "santricity"}
    cred = credential or {}
    if not cred.get("username") or not cred.get("password"):
        out["error"] = {"kind": "auth", "message": "no credential with a user name and password is set for this source", "detail": "", "status": None, "path": ""}
        return out
    c = dr.BasicRest(source["host"], cred["username"], cred["password"], port=source.get("port") or 8443, tls=source.get("tls") or "verify", ca_file=source.get("ca_file") or None,
                     pin=source.get("pin") or None, connect_timeout=connect_timeout, read_timeout=read_timeout, deadline=deadline, retries=retries, scheme=scheme, sleep=sleep)
    try:
        sysd = c.connect(BASE, kind="santricity")
        if not isinstance(sysd, dict):
            raise pc.PureError(pc.K_UNKNOWN_ARRAY, "not a SANtricity answer", path=BASE)
    except pc.PureError as e:
        out["error"] = e.as_dict()
        out["seen_fingerprint"] = c.seen_fingerprint or ""
        out["duration_ms"] = int((time.time() - started) * 1000)
        c.close()
        return out
    out["seen_fingerprint"] = c.seen_fingerprint or ""
    raw, errs = {"system": sysd}, {}
    for key, path in (endpoints and [e for e in ENDPOINTS if e[0] in endpoints] or ENDPOINTS):
        if key == "system":
            continue
        data, err = c.try_jget(path, default=[])
        raw[key] = data
        if err:
            errs[key] = err
    c.close()
    out["api_version"] = str(g(sysd, "fwVersion") or g(sysd, "firmwareVersion") or "")
    payload = normalise(raw)
    payload["endpoint_errors"] = {k: {"kind": v["kind"], "detail": v["detail"]} for k, v in errs.items()}
    out.update(ok=True, partial=bool(errs), payload=payload, duration_ms=int((time.time() - started) * 1000))
    return out


def _listed(raw, key):
    return [x for x in (raw.get(key) or []) if isinstance(x, dict)] if isinstance(raw.get(key), list) else []


def normalise(raw, now=None):
    now = now or datetime.now(timezone.utc)
    sysd = raw.get("system") if isinstance(raw.get("system"), dict) else {}
    ctl, drives, pools, vols, fails = (_listed(raw, k) for k in ("controllers", "drives", "pools", "volumes", "failures"))
    ident = {"vendor": "NetApp", "product": "E-Series", "name": sysd.get("name") or sysd.get("label") or "", "model": sysd.get("model") or (ctl[0].get("modelName") if ctl else "") or "",
             "os_version": sysd.get("fwVersion") or sysd.get("firmwareVersion") or (ctl[0].get("appVersion") if ctl else "") or "", "serial": sysd.get("chassisSerialNumber") or "", "status": sysd.get("status"), "boot_time": sysd.get("bootTime") or None, "nvsram": sysd.get("nvsramVersion") or None,
             "kind": "santricity", "wwn": sysd.get("wwn") or ""}
    _addrs = []
    try:
        from direct_identify import _deep_find
        for _c in ctl:   # the address of each controller (both controllers answer the same Web Services); the field name is read wherever it sits
            _deep_find(_c, "ipv4Address", _addrs)
    except Exception:
        pass
    ident["mgmt_addresses"] = [a for a in dict.fromkeys(_addrs) if a and a != "0.0.0.0"]
    pool_rows, tot, used = [], 0.0, 0.0
    for p in pools:
        t_, f_ = num(p.get("totalRaidedSpace")), num(p.get("freeSpace"))
        u_ = num(p.get("usedSpace")) or max(0.0, t_ - f_)
        tot, used = tot + t_, used + u_
        pool_rows.append({"name": p.get("label") or p.get("name"), "raid": p.get("raidLevel"), "total_tb": round(t_ / TB, 2), "used_tb": round(u_ / TB, 2), "used_pct": round(100 * u_ / t_, 1) if t_ else None,
                          "status": p.get("state") or p.get("status")})
    cap = {"unconfigured_tb": round(num(sysd.get("unconfiguredSpace")) / TB, 2) if sysd.get("unconfiguredSpace") is not None else None, "pools": pool_rows, "total_tb": round(tot / TB, 2) if tot else None, "used_tb": round(used / TB, 2) if tot else None, "used_pct": round(100 * used / tot, 1) if tot else None}

    def not_ok(x):
        return str(x.get("status", "optimal")).lower() not in ("optimal", "ok", "normal", "")
    bad_ctl = [{"name": g(c, "physicalLocation.label") or c.get("label") or c.get("controllerRef"), "status": c.get("status")} for c in ctl if not_ok(c)]
    bad_dr = [{"slot": g(d, "physicalLocation.slot", d.get("driveRef")), "status": d.get("status"), "tray": g(d, "physicalLocation.trayRef")} for d in drives if not_ok(d)]
    health = {"controllers": len(ctl), "controllers_not_optimal": bad_ctl, "drives": len(drives), "drives_not_optimal": bad_dr[:60],
              "drive_types": sorted({str(d.get("driveMediaType")) for d in drives if d.get("driveMediaType")}),
              "failures": [{"type": f.get("failureType"), "object": f.get("objectType"), "detail": str(f.get("objectRef") or "")[:200]} for f in fails][:50]}
    inv = {"volumes": len(vols), "hosts": len(_listed(raw, "hosts")),
           "volumes_largest": [{"name": v.get("label") or v.get("name"), "tb": round(num(v.get("capacity")) / TB, 2)} for v in sorted(vols, key=lambda v: -num(v.get("capacity")))[:10]]}
    asup = raw.get("asup") if isinstance(raw.get("asup"), dict) else {}
    asup_on = next((asup[k] for k in ("asupEnabled", "enabled", "asupEnable") if isinstance(asup.get(k), bool)), None)
    hwi = raw.get("hardware") if isinstance(raw.get("hardware"), dict) else {}
    batts = [x for x in (hwi.get("batteries") or []) if isinstance(x, dict)]
    ctl_rows = []
    for i, c in enumerate(ctl):
        cache = num(c.get("cacheMemorySize"))
        ctl_rows.append({"name": g(c, "physicalLocation.label") or c.get("label") or "Controller " + "AB"[i % 2], "status": str(c.get("status") or "").title() or None,
                         "battery": str(next((b.get("status") for b in batts if g(b, "physicalLocation.slot") == g(c, "physicalLocation.slot") and g(b, "physicalLocation.trayRef") == g(c, "physicalLocation.trayRef")), batts[i].get("status") if i < len(batts) else "") or "").title() or None, "cache_gb": round(cache / 1024, 1) if cache else None,
                         "nvsram": hwi.get("nvsramVersion") or sysd.get("nvsramVersion") or None, "boot_time": c.get("bootTime") or None, "model": c.get("modelName"), "firmware": c.get("appVersion")})
    by_tray = {}
    for d in drives:
        tray = g(d, "physicalLocation.trayRef") or "0"
        by_tray.setdefault(tray, []).append({"bay": g(d, "physicalLocation.slot"), "type": d.get("driveMediaType"), "size_bytes": num(d.get("rawCapacity")), "status": str(d.get("status") or "").title() or None})
    hardware = {"controllers": ctl_rows, "trays": [{"id": k, "drives": v} for k, v in sorted(by_tray.items())]}
    findings = derive_findings(cap, health)
    try:
        import direct_extra as dx
        extra, _more = dx.normalise_eseries(raw)
    except Exception:
        extra = {}
    return {"identity": ident, "capacity": cap, "health": health, "inventory": inv, "findings": findings, "asup": {"enabled": asup_on, "destination": asup.get("destinationAddress") or None}, "hardware": hardware, **({"extra": extra} if extra else {}),
            "summary": {"used_tb": cap["used_tb"], "capacity_tb": cap["total_tb"], "used_pct": cap["used_pct"], "failures": len(fails), "drives_not_optimal": len(bad_dr)},
            "collected": now.strftime("%Y-%m-%dT%H:%M:%SZ")}


def derive_findings(cap, health):
    f = []

    def add(fid, sev, title, detail, evidence=None):
        f.append({"id": fid, "severity": sev, "title": title, "detail": detail, "command": "", "evidence": evidence or {}})
    if health["failures"]:
        add("recovery-guru", "high", f"{len(health['failures'])} Recovery Guru failure(s) open", "; ".join(str(x["type"]) for x in health["failures"][:5]), {"failures": health["failures"][:20]})
    if health["controllers_not_optimal"]:
        add("controller-status", "high", "A controller is not optimal", ", ".join(f"{c['name']} ({c['status']})" for c in health["controllers_not_optimal"]), {"controllers": health["controllers_not_optimal"]})
    if health["drives_not_optimal"]:
        add("drive-status", "high", f"{len(health['drives_not_optimal'])} drive(s) not optimal", ", ".join(str(d["status"]) for d in health["drives_not_optimal"][:8]), {"drives": health["drives_not_optimal"][:20]})
    for p in cap["pools"]:
        if p["used_pct"] is not None and p["used_pct"] >= 90:
            add("pool-90", "high", "A pool is above 90% used", f"{p['name']}: {p['used_pct']}%", p)
        elif p["used_pct"] is not None and p["used_pct"] >= 80:
            add("pool-80", "medium", "A pool is above 80% used", f"{p['name']}: {p['used_pct']}%", p)
    return f
