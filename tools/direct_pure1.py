"""Pure1 (Pure Storage's cloud service) as a direct source: one source is the Pure1 account, and it returns the facts of every array Pure1 manages.

Sign-in is OAuth 2.0 token exchange: AutoTAM signs a short-lived JWT (RS256) with the private key of a Pure1 API application, trades it at
POST /oauth2/1.0/token for an access token, then reads with 'Authorization: Bearer <token>'. The credential is {app_id, private_key (PEM), key_id (optional)}.
Signing needs the `cryptography` package; when it is not installed the source says so (no other part of AutoTAM needs it).

Read-only, fail-soft per endpoint, defensive per field, like the other collectors. The field and metric names follow Pure's published REST 1.x
reference as far as it could be read; the first run on a real account shows what to correct (endpoint_errors names every endpoint that did not answer).
"""
import base64
import json
import time
import urllib.parse
from datetime import datetime, timezone

import pure_client as pc
from pure_client import PureError, K_AUTH, K_BAD
from direct_rest import BasicRest

DEFAULT_HOST = "api.pure1.purestorage.com"
API = "/api/1.latest"
TB = 1024 ** 4
CAPACITY_METRIC = "array_total_capacity"
USED_METRICS = ("array_total_used", "array_total_physical_space", "array_effective_used_space")


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def sign_jwt(app_id, private_key_pem, key_id=None, now=None, lifetime=600):
    """A signed JWT for the token exchange. Raises PureError(auth) when the key cannot be read or `cryptography` is missing."""
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
    except ImportError:
        raise PureError(K_AUTH, "the 'cryptography' package is needed to sign in to Pure1 and is not installed")
    try:
        key = serialization.load_pem_private_key(str(private_key_pem).encode("utf-8"), password=None)
    except Exception as e:   # bad PEM, encrypted key, wrong type
        raise PureError(K_AUTH, "the private key could not be read (it must be an unencrypted RSA key in PEM form): " + type(e).__name__)
    t = int(now or time.time())
    head = {"alg": "RS256", "typ": "JWT"}
    if key_id:
        head["kid"] = key_id
    body = {"iss": app_id, "iat": t, "exp": t + lifetime}
    signing = _b64(json.dumps(head, separators=(",", ":")).encode()) + "." + _b64(json.dumps(body, separators=(",", ":")).encode())
    sig = key.sign(signing.encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
    return signing + "." + _b64(sig)


class Pure1Rest(BasicRest):
    def __init__(self, host, **kw):
        super().__init__(host, "", "", **kw)
        self.extra_headers = {}

    def connect_oauth(self, app_id, private_key, key_id=None):
        self._t0 = time.time()
        jwt = sign_jwt(app_id, private_key, key_id)
        form = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:token-exchange", "subject_token": jwt,
                                       "subject_token_type": "urn:ietf:params:oauth:token-type:jwt"}).encode("ascii")
        try:
            _, _, raw = self._request("POST", "/oauth2/1.0/token", headers={"Content-Type": "application/x-www-form-urlencoded"}, auth=False, body=form)
        except PureError as e:
            if e.kind in ("auth", "forbidden") or e.status in (400, 401, 403):
                raise PureError(K_AUTH, "Pure1 refused the application id or key", status=e.status, path="/oauth2/1.0/token")
            raise
        d = self._json(raw, "/oauth2/1.0/token")
        tok = d.get("access_token") if isinstance(d, dict) else None
        if not tok:
            raise PureError(K_BAD, "the token exchange gave no access token", path="/oauth2/1.0/token")
        self.extra_headers = {"Authorization": "Bearer " + tok}
        self.kind = "pure1"
        self.version = "1.latest"
        return self

    def items(self, path, params=None, max_pages=60):
        """A Pure1 list: {"items": [...], "continuation_token": ...}; every page is read."""
        params = dict(params or {})
        out, pages = [], 0
        while True:
            d = self.jget(path, params)
            if not isinstance(d, dict):
                return d
            out.extend(d.get("items") or [])
            pages += 1
            tok = d.get("continuation_token")
            if not tok or pages >= max_pages:
                return out
            params["continuation_token"] = tok

    def try_items(self, path, params=None, max_pages=60):
        try:
            return self.items(path, params, max_pages), None
        except PureError as e:
            return [], e.as_dict()


def collect(source, credential, connect_timeout=8, read_timeout=30, deadline=240, retries=2, scheme="https", sleep=time.sleep, now_ms=None):
    started = time.time()
    out = {"ok": False, "partial": False, "error": None, "payload": None, "api_version": "", "seen_fingerprint": "", "duration_ms": 0, "kind": "pure1"}
    cred = credential or {}
    if not cred.get("app_id") or not cred.get("private_key"):
        out["error"] = {"kind": "auth", "message": "no credential with a Pure1 application id and private key is set for this source", "detail": "", "status": None, "path": ""}
        return out
    c = Pure1Rest(source.get("host") or DEFAULT_HOST, port=source.get("port") or 443, tls=source.get("tls") or "verify", ca_file=source.get("ca_file") or None,
                  pin=source.get("pin") or None, connect_timeout=connect_timeout, read_timeout=read_timeout, deadline=deadline, retries=retries, scheme=scheme, sleep=sleep)
    try:
        c.connect_oauth(cred["app_id"], cred["private_key"], cred.get("key_id"))
    except PureError as e:
        out["error"] = e.as_dict()
        out["seen_fingerprint"] = c.seen_fingerprint or ""
        out["duration_ms"] = int((time.time() - started) * 1000)
        c.close()
        return out
    out["api_version"], out["seen_fingerprint"] = c.version, c.seen_fingerprint or ""
    errs = {}
    arrays, e = c.try_items(API + "/arrays")
    if e:
        errs["arrays"] = e
    alerts, e = c.try_items(API + "/alerts", {"filter": "state='open'"})
    if e:
        errs["alerts"] = e
    names, e = c.try_items(API + "/metrics")
    if e:
        errs["metrics"] = e
    have = {str(m.get("name")) for m in names if isinstance(m, dict)}
    hist = {}
    cap_names = [n for n in (CAPACITY_METRIC,) + USED_METRICS if n in have]
    if cap_names and arrays:
        end = int((now_ms or time.time() * 1000))
        ids = ",".join(str(a.get("id")) for a in arrays if a.get("id"))
        hist, e = c.try_items(API + "/metrics/history", {"names": ",".join(cap_names), "resource_ids": ids, "start_time": end - 3 * 3600 * 1000, "end_time": end, "resolution": 3600000})
        if e:
            errs["metrics/history"] = e
    contracts, long_hist = [], []
    if arrays:      # optional: support contracts and a daily capacity history (a growth trend on the first read); a missing one is not an error
        contracts, _e = c.try_items(API + "/arrays/support-contracts")
        names_ = ",".join(cap_names)
        if names_:
            end_ = int(now_ms or time.time() * 1000)
            long_hist, _e = c.try_items(API + "/metrics/history", {"names": names_, "resource_ids": ",".join(str(a.get("id")) for a in arrays if a.get("id")), "start_time": end_ - 90 * 86400000, "end_time": end_, "resolution": 86400000})
    c.close()
    if "arrays" in errs:
        out["error"] = errs["arrays"]
        out["duration_ms"] = int((time.time() - started) * 1000)
        return out
    payload = normalise(arrays, alerts, hist if isinstance(hist, list) else [], have, extra={"contracts": contracts if isinstance(contracts, list) else [], "long": long_hist if isinstance(long_hist, list) else [], "now_ms": now_ms})
    payload["endpoint_errors"] = {k: {"kind": v["kind"], "detail": v["detail"]} for k, v in errs.items()}
    out.update(ok=True, partial=bool(errs), payload=payload, duration_ms=int((time.time() - started) * 1000))
    return out


def _last(series):
    """Last numeric value of a metric's data: [[time, value], ...]."""
    for p in reversed(series or []):
        try:
            if p[1] is not None:
                return float(p[1])
        except (TypeError, ValueError, IndexError):
            continue
    return None


def _product(model):
    m = str(model or "").upper()
    return "FlashBlade" if m.startswith("FB") else "FlashArray"


def normalise(arrays, alerts, history, metric_names=(), extra=None):
    """One facts dict per array (the same shape as an on-prem Pure array) plus a source summary."""
    by = {}
    for m in history or []:
        if not isinstance(m, dict):
            continue
        v = _last(m.get("data"))
        for r in m.get("resources") or []:
            by.setdefault(str(r.get("id")), {})[str(m.get("name"))] = v
    open_by = {}
    for a in alerts or []:
        if not isinstance(a, dict):
            continue
        ctx = a.get("context") or {}
        open_by.setdefault(str(ctx.get("id") or ctx.get("name") or ""), []).append(a)
    systems = []
    px = {}
    if extra:
        try:
            import direct_extra as dx
            px = dx.pure1_extra(arrays, extra.get("contracts"), extra.get("long"), extra.get("now_ms"))
        except Exception:
            px = {}
    for a in arrays or []:
        if not isinstance(a, dict):
            continue
        aid = str(a.get("id") or "")
        met = by.get(aid, {})
        total = met.get(CAPACITY_METRIC)
        used = next((met[n] for n in USED_METRICS if met.get(n) is not None), None)
        cap = {}
        if total:
            cap = {"capacity_tb": round(total / TB, 2)}
            if used is not None:
                cap.update(used_tb=round(used / TB, 2), used_pct=round(100 * used / total, 1))
        al = open_by.get(aid) or open_by.get(str(a.get("name") or "")) or []
        sev = {}
        for x in al:
            k = str(x.get("severity") or "unknown").lower()
            sev[k] = sev.get(k, 0) + 1
        findings = []
        for key, sv, label in (("critical", "critical", "critical alert(s) open in Pure1"), ("warning", "warning", "warning alert(s) open in Pure1")):
            if sev.get(key):
                findings.append({"id": "pure1-alerts-" + key, "severity": sv, "title": f"{sev[key]} {label}", "detail": "; ".join(str(x.get("summary") or x.get("code") or "") for x in al if str(x.get("severity")).lower() == key)[:300], "evidence": {"count": sev[key]}})
        if cap.get("used_pct") is not None and cap["used_pct"] >= 90:
            findings.append({"id": "capacity-90", "severity": "critical", "title": "Array capacity is above 90%", "detail": f"{cap['used_pct']}% of {cap['capacity_tb']} TB is used.", "evidence": {"used_pct": cap["used_pct"]}})
        elif cap.get("used_pct") is not None and cap["used_pct"] >= 80:
            findings.append({"id": "capacity-80", "severity": "warning", "title": "Array capacity is above 80%", "detail": f"{cap['used_pct']}% of {cap['capacity_tb']} TB is used.", "evidence": {"used_pct": cap["used_pct"]}})
        ex_, ef_ = px.get(aid, ({}, []))
        findings.extend(ef_)
        systems.append({"identity": {"product": _product(a.get("model")), "name": a.get("name") or aid, "id": aid, "model": a.get("model"), "os_version": a.get("version"), "os": a.get("os"), "fqdn": a.get("fqdn"), "via": "Pure1"},
                        "capacity": cap, "alerts": {"open": len(al), "by_severity": sev, "items": [{"severity": x.get("severity"), "summary": x.get("summary"), "component": x.get("component_name"), "created": x.get("created")} for x in al[:50]]},
                        "findings": findings, **({"extra": ex_} if ex_ else {}), "summary": {"used_tb": cap.get("used_tb"), "capacity_tb": cap.get("capacity_tb"), "used_pct": cap.get("used_pct"), "alerts_open": len(al)}})
    return {"systems": systems, "identity": {"product": "Pure1", "name": "Pure1", "arrays": len(systems)},
            "summary": {"arrays": len(systems), "alerts_open": sum(len(v) for v in open_by.values())},
            "collected": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
