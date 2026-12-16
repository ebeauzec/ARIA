"""Collect one StorageGRID grid through its Grid Management API (the Admin Node) and reduce it to the facts AutoTAM uses.

Active IQ gives AutoTAM little for StorageGRID capacity and health, so this reads node health, active alerts, capacity from the grid's own metrics, and the
configuration worth checking (license, certificate, NTP, DNS, SNMP, audit). Read-only: the only POST is the sign-in. The account needs the "Root access"
or a group with view permissions for the sections read (see docs/DIRECT_COLLECTION.md). Single sign-on is not supported by a script: use a local account.
"""
import time
from datetime import datetime, timezone

import direct_rest as dr
import pure_client as pc
from direct_pure import g, num

TB = float(1024 ** 4)

# "certificate": grid/management-certificate is the path NetApp's own Ansible collection uses; a release without it falls back to grid/server-certificate (collect)
ENDPOINTS = [
    ("health", "grid/node-health", {}), ("alerts", "grid/alerts", {}), ("license", "grid/license", {}), ("ntp", "grid/ntp-servers", {}), ("dns", "grid/dns-servers", {}),
    ("snmp", "grid/snmp", {}), ("certificate", "grid/management-certificate", {}), ("accounts", "grid/accounts", {}), ("watermarks", "grid/storage-watermarks", {}), ("audit", "grid/audit", {}),
    ("version", "grid/config/product-version", {}),
    ("topology", "grid/health/topology", {"depth": "grid"}),   # deprecated since 11.6 but still the one place that carries the grid's own name; fail-soft
]
# capacity and load from the grid's own Prometheus metrics: (key, query). Names are the documented StorageGRID metrics; a grid that lacks one simply has no figure.
METRICS = [("used_bytes", "storagegrid_storage_utilization_data_bytes"), ("usable_bytes", "storagegrid_storage_utilization_usable_space_bytes"),
           ("total_bytes", "storagegrid_storage_utilization_total_space_bytes"),
           ("metadata_bytes", "storagegrid_storage_utilization_metadata_bytes"), ("cpu_pct", "storagegrid_node_cpu_utilization_percentage")]


def collect(source, credential, connect_timeout=8, read_timeout=45, deadline=240, retries=2, scheme="https", sleep=time.sleep, endpoints=None):
    started = time.time()
    out = {"ok": False, "partial": False, "error": None, "payload": None, "api_version": "", "seen_fingerprint": "", "duration_ms": 0, "kind": "storagegrid"}
    cred = credential or {}
    if not cred.get("username") or not cred.get("password"):
        out["error"] = {"kind": "auth", "message": "no credential with a user name and password is set for this source", "detail": "", "status": None, "path": ""}
        return out
    c = dr.GridRest(source["host"], cred["username"], cred["password"], port=source.get("port") or 443, tls=source.get("tls") or "verify", ca_file=source.get("ca_file") or None,
                    pin=source.get("pin") or None, connect_timeout=connect_timeout, read_timeout=read_timeout, deadline=deadline, retries=retries, scheme=scheme, sleep=sleep)
    try:
        c.connect()
    except pc.PureError as e:
        out["error"] = e.as_dict()
        out["seen_fingerprint"] = c.seen_fingerprint or ""
        out["duration_ms"] = int((time.time() - started) * 1000)
        c.close()
        return out
    out["seen_fingerprint"], out["api_version"] = c.seen_fingerprint or "", c.api
    raw, errs = {}, {}
    for key, ep, params in (endpoints and [e for e in ENDPOINTS if e[0] in endpoints] or ENDPOINTS):
        data, err = c.try_data(ep, params)
        raw[key] = data
        if err:
            errs[key] = err
    if "certificate" in errs and errs["certificate"].get("kind") == pc.K_NOT_FOUND:   # a release that names the Grid Manager certificate differently
        alt, aerr = c.try_data("grid/server-certificate")
        if not aerr:
            raw["certificate"] = alt
            errs.pop("certificate")
    metrics = {}
    for key, q in METRICS:
        data, err = c.try_data("grid/metric-query", {"query": q})
        metrics[key] = data
        if err and "metric-query" not in errs:
            errs["metric-query"] = err
    raw["metrics"] = metrics
    extra_raw, extra_missing = {}, []
    if endpoints is None:
        try:
            import direct_extra as dx
            extra_raw, extra_missing = dx.collect_grid(c)
        except Exception:
            extra_raw = {}
    c.close()
    if len(errs) >= len(ENDPOINTS) and not any(raw.get(k) for k in ("health", "alerts")):
        out["error"] = next(iter(errs.values()))
        out["duration_ms"] = int((time.time() - started) * 1000)
        return out
    payload = normalise(raw, source)
    if extra_raw:
        try:
            import direct_extra as dx
            ex, more = dx.normalise_grid(extra_raw)
            if ex:
                payload["extra"] = ex
            payload["findings"] = payload["findings"] + more
            payload["extra_missing"] = extra_missing
        except Exception:
            pass
    payload["endpoint_errors"] = {k: {"kind": v["kind"], "detail": v["detail"]} for k, v in errs.items()}
    out.update(ok=True, partial=bool(errs), payload=payload, duration_ms=int((time.time() - started) * 1000))
    return out


def _metric_by_node(data):
    """{node: value} from a Prometheus instant-query answer ({"result": [{"metric": {"instance": ...}, "value": [ts, "v"]}]})."""
    res = {}
    for r in (g(data, "result") or []) if isinstance(data, dict) else []:
        inst = g(r, "metric.instance") or g(r, "metric.node_name") or "?"
        try:
            res[inst] = res.get(inst, 0.0) + float((r.get("value") or [0, 0])[1])
        except (TypeError, ValueError, IndexError):
            pass
    return res


def _pem_expiry(cert):
    """The expiry date of the Grid Manager certificate. The API returns the certificate (serverCertificateEncoded, PEM, sometimes on one line), not a date,
    so it is read from the certificate itself with the standard library; None when it cannot be read."""
    import re
    import ssl
    import tempfile
    import os
    pem = (cert or {}).get("serverCertificateEncoded") or (cert or {}).get("publicKey") or ""
    m = re.search(r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----", str(pem), re.S)
    if not m:
        return None
    b64 = re.sub(r"\s+", "", m.group(1))
    text = "-----BEGIN CERTIFICATE-----" + chr(10) + chr(10).join(b64[i:i + 64] for i in range(0, len(b64), 64)) + chr(10) + "-----END CERTIFICATE-----" + chr(10)
    fd, path = tempfile.mkstemp(suffix=".pem")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
        info = ssl._ssl._test_decode_cert(path)   # stdlib parser; no certificate verification is involved
        return datetime.fromtimestamp(ssl.cert_time_to_seconds(info["notAfter"]), tz=timezone.utc).isoformat()
    except Exception:
        return None
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _days_to(s, now):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return int((d - now).total_seconds() // 86400)
    except (TypeError, ValueError):
        return None


def normalise(raw, source=None, now=None):
    now = now or datetime.now(timezone.utc)
    health = raw.get("health") if isinstance(raw.get("health"), list) else []
    alerts = [a for a in (raw.get("alerts") if isinstance(raw.get("alerts"), list) else []) if str(a.get("status", "active")).lower() in ("active", "firing", "")]
    nodes = [{"name": n.get("name"), "type": n.get("type"), "severity": n.get("severity"), "state": n.get("state")} for n in health]
    sev_rank = {"critical": 0, "major": 1, "minor": 2, "notice": 3}
    bad_nodes = [n for n in nodes if str(n.get("severity") or "normal").lower() not in ("normal", "ok", "none")]
    m = raw.get("metrics") or {}
    used, usable = _metric_by_node(m.get("used_bytes")), _metric_by_node(m.get("usable_bytes"))
    total = _metric_by_node(m.get("total_bytes"))
    meta_t = sum(_metric_by_node(m.get("metadata_bytes")).values())   # NetApp's metric list: data_bytes is object data only; the object metadata on volume 0 is its own metric (Active IQ counts it in used)
    used_t = sum(used.values())
    base = sum(total.values()) or (sum(used.values()) + sum(usable.values()))
    cap = {"metadata_tb": round(meta_t / TB, 2) if meta_t else None, "used_tb": round(used_t / TB, 2) if used else None, "usable_tb": round(sum(usable.values()) / TB, 2) if usable else None, "total_tb": round(base / TB, 2) if base else None,
           "used_pct": round(100 * used_t / base, 1) if base and used else None,
           "per_node": [{"node": k, "used_tb": round(used[k] / TB, 2), "total_tb": round(total.get(k, 0) / TB, 2) if total.get(k) else None,
                         "used_pct": round(100 * used[k] / (total[k] if total.get(k) else used[k] + usable.get(k, 0)), 1) if (total.get(k) or usable.get(k) is not None) else None} for k in sorted(used)]}
    lic = raw.get("license") if isinstance(raw.get("license"), dict) else {}
    cert = raw.get("certificate") if isinstance(raw.get("certificate"), dict) else {}
    ver = raw.get("version")
    topo = raw.get("topology") if isinstance(raw.get("topology"), dict) else {}
    grid_name = str(topo.get("name") or "").strip() if str(topo.get("type") or "").lower() in ("grid", "") else ""
    lic_serial = str(lic.get("licenseSerialNumber") or lic.get("serialNumber") or "").strip()
    ident = {"vendor": "NetApp", "product": "StorageGRID", "name": grid_name or (source or {}).get("label") or (source or {}).get("host") or "", "os_version": (ver.get("productVersion") if isinstance(ver, dict) else str(ver or "")) or "",
             "nodes": len(nodes), "kind": "storagegrid", "grid_name": grid_name, "license_serial": lic_serial, "mgmt_addresses": []}
    cfg = {"ntp_servers": len(raw.get("ntp") or []) if isinstance(raw.get("ntp"), list) else None, "dns_servers": len(raw.get("dns") or []) if isinstance(raw.get("dns"), list) else None,
           "snmp_enabled": g(raw.get("snmp") or {}, "enabled"), "audit_enabled": g(raw.get("audit") or {}, "enabled"), "license_days_left": _days_to(lic.get("expiryDate"), now),
           "certificate_days_left": _days_to(cert.get("expiryDate") or _pem_expiry(cert), now), "tenants": len(raw.get("accounts") or []) if isinstance(raw.get("accounts"), list) else None,
           "soft_read_only_watermark": g(raw.get("watermarks") or {}, "softReadOnly")}
    al = {"active": len(alerts), "by_severity": {}, "items": []}
    for a in sorted(alerts, key=lambda x: sev_rank.get(str(x.get("severity")).lower(), 9)):
        al["by_severity"][str(a.get("severity")).lower()] = al["by_severity"].get(str(a.get("severity")).lower(), 0) + 1
        if len(al["items"]) < 50:
            al["items"].append({"name": a.get("name"), "severity": a.get("severity"), "nodes": a.get("nodes"), "since": a.get("triggeredAt")})
    findings = derive_findings(ident, nodes, bad_nodes, cap, al, cfg)
    return {"identity": ident, "nodes": nodes, "capacity": cap, "alerts": al, "config": cfg, "findings": findings,
            "summary": {"used_tb": cap["used_tb"], "capacity_tb": cap["total_tb"], "used_pct": cap["used_pct"], "alerts_active": al["active"], "alerts_major": al["by_severity"].get("major", 0) + al["by_severity"].get("critical", 0),
                        "nodes_not_normal": len(bad_nodes)},
            "collected": now.strftime("%Y-%m-%dT%H:%M:%SZ")}


def derive_findings(ident, nodes, bad_nodes, cap, al, cfg):
    f = []

    def add(fid, sev, title, detail, evidence=None):
        f.append({"id": fid, "severity": sev, "title": title, "detail": detail, "command": "", "evidence": evidence or {}})
    if bad_nodes:
        add("node-health", "high" if any(str(n["severity"]).lower() in ("major", "critical") for n in bad_nodes) else "medium", f"{len(bad_nodes)} node(s) not in a normal state", ", ".join(f"{n['name']} ({n['severity']})" for n in bad_nodes[:8]), {"nodes": bad_nodes[:30]})
    big = al["by_severity"].get("critical", 0) + al["by_severity"].get("major", 0)
    if big:
        add("alerts-major", "high", f"{big} major or critical alert(s) active", "; ".join(str(i["name"]) for i in al["items"] if str(i["severity"]).lower() in ("major", "critical"))[:300], {"count": big})
    p = cap.get("used_pct")
    if p is not None and p >= 90:
        add("capacity-90", "high", "Grid storage is above 90% used", f"{p}%", {"used_pct": p})
    elif p is not None and p >= 80:
        add("capacity-80", "medium", "Grid storage is above 80% used", f"{p}%", {"used_pct": p})
    for n in cap.get("per_node", []):
        if n.get("used_pct") is not None and n["used_pct"] >= 90:
            add("node-capacity-90", "high", "A storage node is above 90% used", f"{n['node']}: {n['used_pct']}%", n)
    d = cfg.get("license_days_left")
    if d is not None and d < 90:
        add("license-expiry", "high" if d < 0 else "medium", "The StorageGRID license is expired" if d < 0 else "The StorageGRID license expires within 90 days", f"{d} days", {"days": d})
    d = cfg.get("certificate_days_left")
    if d is not None and d < 30:
        add("certificate-expiry", "high" if d < 0 else "medium", "The management certificate has expired" if d < 0 else "The management certificate expires within 30 days", f"{d} days", {"days": d})
    if cfg.get("ntp_servers") == 0:
        add("ntp-none", "medium", "No NTP server is configured", "", {})
    if cfg.get("dns_servers") == 0:
        add("dns-none", "medium", "No DNS server is configured", "", {})
    if cfg.get("snmp_enabled") is False:
        add("snmp-off", "info", "SNMP is not enabled", "", {})
    if cfg.get("audit_enabled") is False:
        add("audit-off", "info", "Audit logging is not enabled", "", {})
    return f
