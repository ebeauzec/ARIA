"""Find out what a management address is, and what the system calls itself, so the owner types only an address.

  identify(source, credential)            a source of type "auto": probes the address (Pure, ONTAP, StorageGRID, E-Series) and returns the type and port that answered
  resolved_from_payload(vendor, payload)  after a collection: the system's own name, serial, model, release, nodes and management addresses, and the identity key

The identity key is the same whichever address was typed (cluster address, node address, either controller of an array, a host name or an IP): ONTAP uses the
cluster UUID, E-Series the chassis serial number (or WWN), StorageGRID the license serial (or grid name), Pure the array id. Two sources with the same key are one system.
Read-only: every probe is a GET (StorageGRID's sign-in is the only POST, and only when its public version list did not answer).
"""
import time

import direct_rest as dr
import pure_client as pc

CONNECTIVITY = (pc.K_DNS, pc.K_TIMEOUT, pc.K_NETWORK, pc.K_TLS_CERT, pc.K_TLS, pc.K_PIN)   # nothing else can be learned from this address until these are fixed
SANTRICITY_BASE = "/devmgr/v2/storage-systems/1"


def _client(cls, source, cred, port, **kw):
    args = (source["host"], (cred or {}).get("username", ""), (cred or {}).get("password", ""))
    return cls(*args, port=port, tls=source.get("tls") or "verify", ca_file=source.get("ca_file") or None, pin=source.get("pin") or None,
               connect_timeout=kw.get("connect_timeout", 6), read_timeout=kw.get("read_timeout", 15), deadline=kw.get("deadline", 40), retries=kw.get("retries", 1),
               scheme=kw.get("scheme", "https"), sleep=kw.get("sleep", time.sleep))


def _probe_pure(source, cred, port, **kw):
    c = _client(dr.BasicRest, source, cred, port, **kw)
    try:
        _, _, body = c._request("GET", "/api/api_version", auth=False)
        d = c._json(body, "/api/api_version")
        if isinstance(d, dict) and (isinstance(d.get("version"), list) or isinstance(d.get("versions"), list)):
            return {"vendor": "pure", "fingerprint": c.seen_fingerprint or ""}
    finally:
        c.close()
    return None


def _probe_ontap(source, cred, port, **kw):
    c = _client(dr.BasicRest, source, cred, port, **kw)
    try:
        d = c.jget("/api/cluster", {"fields": "name,uuid,version"})
        if isinstance(d, dict) and "version" in d and ("uuid" in d or "name" in d):
            return {"vendor": "ontap", "name": d.get("name") or "", "fingerprint": c.seen_fingerprint or ""}
    finally:
        c.close()
    return None


def _probe_grid(source, cred, port, **kw):
    c = _client(dr.GridRest, source, cred, port, **kw)
    try:
        try:   # the public list of API versions answers without a sign-in on a StorageGRID Admin Node
            _, _, body = c._request("GET", "/api/versions", auth=False)
            d = c._json(body, "/api/versions")
            if isinstance(d, dict) and isinstance(d.get("data"), list) and any(str(v).startswith("v") for v in d["data"]) and "apiVersion" in d:
                return {"vendor": "storagegrid", "fingerprint": c.seen_fingerprint or ""}
        except pc.PureError as e:
            if e.kind in CONNECTIVITY:
                raise
        if (cred or {}).get("username"):
            c.connect()
            return {"vendor": "storagegrid", "fingerprint": c.seen_fingerprint or ""}
    finally:
        c.close()
    return None


def _probe_eseries(source, cred, port, **kw):
    c = _client(dr.BasicRest, source, cred, port, **kw)
    try:
        d = c.jget(SANTRICITY_BASE)
        if isinstance(d, dict) and any(k in d for k in ("fwVersion", "firmwareVersion", "wwn", "chassisSerialNumber")):
            return {"vendor": "santricity", "name": d.get("name") or d.get("label") or "", "fingerprint": c.seen_fingerprint or ""}
    finally:
        c.close()
    return None


# (probe, ports tried when the owner left the port empty)
PROBES = (("pure", _probe_pure, (443,)), ("ontap", _probe_ontap, (443,)), ("storagegrid", _probe_grid, (443,)), ("santricity", _probe_eseries, (8443, 443)))


def identify(source, credential, **kw):
    """-> {"ok": True, "vendor", "port", "seen_fingerprint"} or {"ok": False, "error": {...}}. Never raises."""
    typed = int(source.get("port") or 0)
    last, auth_guess, refused = None, None, set()
    for vendor, probe, ports in PROBES:
        for port in ([typed] if typed else list(ports)):
            if port in refused:
                continue
            try:
                hit = probe(source, credential, port, **kw)
            except pc.PureError as e:
                if e.kind == pc.K_REFUSED:
                    refused.add(port)
                if e.kind in CONNECTIVITY:
                    return {"ok": False, "error": e.as_dict(), "seen_fingerprint": ""}
                if e.kind in (pc.K_AUTH, pc.K_FORBIDDEN) and not auth_guess and vendor in ("ontap", "santricity"):
                    auth_guess = (vendor, port, e)   # the right kind of system, but this account is not accepted
                last = e
                continue
            except Exception as e:   # a probe must never take the collection down
                last = pc.PureError(pc.K_UNKNOWN_ARRAY, repr(e)[:200])
                continue
            if hit:
                return {"ok": True, "vendor": hit["vendor"], "port": port, "seen_fingerprint": hit.get("fingerprint", "")}
    if auth_guess:
        vendor, port, e = auth_guess
        return {"ok": True, "vendor": vendor, "port": port, "seen_fingerprint": "", "note": "type taken from the sign-in answer"}
    if last is not None and last.kind == pc.K_REFUSED:
        return {"ok": False, "error": last.as_dict()}
    err = {"kind": pc.K_UNKNOWN_ARRAY, "message": "this address did not answer as an ONTAP cluster, an E-Series array, a StorageGRID grid or a Pure Storage array",
           "detail": (last.detail if last else "")[:200], "status": getattr(last, "status", None), "path": getattr(last, "path", "")}
    return {"ok": False, "error": err}


def _deep_find(obj, key, out, depth=0):
    """Every value stored under `key` anywhere in a nested answer (E-Series nests controller addresses inside network interface objects)."""
    if depth > 6:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key and isinstance(v, str) and v:
                out.append(v)
            else:
                _deep_find(v, key, out, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            _deep_find(v, key, out, depth + 1)


def resolved_from_payload(vendor, payload, source=None):
    """What the system says it is, from a collected payload. Returns {} when the payload has no identity."""
    if not isinstance(payload, dict):
        return {}
    ident = payload.get("identity") if isinstance(payload.get("identity"), dict) else {}
    if not ident:
        return {}
    host = str((source or {}).get("host") or "")
    addrs = [a for a in (ident.get("mgmt_addresses") or []) if isinstance(a, str) and a]
    out = {"vendor": ident.get("vendor") or "", "product": ident.get("product") or "", "name": str(ident.get("name") or "").strip(), "model": ident.get("model") or "",
           "os_version": ident.get("os_version") or "", "serial": ident.get("serial") or "", "nodes": ident.get("nodes") if isinstance(ident.get("nodes"), int) else None}
    if vendor == "ontap":
        key = ident.get("uuid") and "ontap:" + str(ident["uuid"]) or (out["name"] and "ontap:" + out["name"])
        out["models"] = ident.get("models") or []
        out["serials"] = ident.get("serials") or []
        out["node_names"] = [n.get("name") for n in (payload.get("nodes") or []) if isinstance(n, dict) and n.get("name")]
    elif vendor == "santricity":
        sid = ident.get("serial") or ident.get("wwn")
        key = sid and "eseries:" + str(sid).strip().upper()
    elif vendor == "storagegrid":
        out["node_names"] = [n.get("name") for n in (payload.get("nodes") or []) if isinstance(n, dict) and n.get("name")]
        sid = ident.get("license_serial") or ident.get("grid_name")
        if not sid and out["node_names"]:   # neither is readable: the set of node names is the same from every Admin Node of the grid
            import hashlib
            sid = hashlib.sha1("|".join(sorted(out["node_names"])).encode("utf-8")).hexdigest()[:16]
        key = sid and "storagegrid:" + str(sid).strip()
    elif vendor == "pure":
        key = ident.get("id") and "pure:" + str(ident["id"]) or (out["name"] and "pure:" + out["name"])
    else:
        key = None
    out["key"] = key or ""
    seen = []
    for a in ([host] if host else []) + addrs:
        if a and a not in seen:
            seen.append(a)
    out["addresses"] = seen
    if not out["name"]:
        out["name"] = ""
    return out
