"""Read-only client for the REST 2.x APIs of Pure Storage FlashArray (Purity//FA) and FlashBlade (Purity//FB), written for AutoTAM's collector.

Standard library only, like the rest of AutoTAM, so it runs where nothing can be installed. Every call is a GET except the login and logout of the session;
the client never changes anything on an array. It is built for many arrays at once: each failure is classified (so a table can say *why* an array was
not reached), every request has a time budget, transient errors are retried with a back-off, and a missing endpoint on an older Purity release is reported
as "not supported", not as a failure of the whole array.

How a session works (Pure's documented REST 2.x flow):
  * GET  https://<array>/api/api_version          no login; lists the REST versions the array supports ("version" on FlashArray, "versions" on FlashBlade)
  * FlashArray  POST /api/<2.x>/login   header  api-token: <token>   -> response header  x-auth-token: <session>
  * FlashBlade  POST /api/login         header  api-token: <token>   -> response header  x-auth-token: <session>
  * every later call: header  x-auth-token: <session>, path /api/<2.x>/<endpoint>; a list answers {"items": [...], "continuation_token": ..., "more_items_remaining": ...}
The kind of array is told by the login path that works, and confirmed by the `os` field of /arrays ("Purity//FA" or "Purity//FB").

TLS: arrays often have a self-signed certificate, so three modes exist: "verify" (the system trust store, or `ca_file`), "pin" (accept only the
certificate with this SHA-256 fingerprint; the first connection can record it) and "insecure" (no check; the collector marks the array so a report can say so).
"""
import hashlib
import json
import random
import socket
import ssl
import time
import urllib.parse
from http.client import HTTPConnection, HTTPSConnection, HTTPException

USER_AGENT = "AutoTAM-collector/1.0 (read-only)"

# error kinds, in the words a table shows
K_DNS, K_REFUSED, K_TIMEOUT, K_TLS_CERT, K_TLS, K_AUTH, K_FORBIDDEN = "dns", "refused", "timeout", "certificate", "tls", "auth", "forbidden"
K_API_OLD, K_NOT_FOUND, K_RATE, K_SERVER, K_NETWORK, K_BAD, K_PIN = "api-too-old", "not-supported", "rate-limit", "server", "network", "bad-response", "pin-mismatch"
K_UNKNOWN_ARRAY = "unknown-array"
RETRYABLE = {K_TIMEOUT, K_RATE, K_SERVER, K_NETWORK}

MESSAGES = {
    K_DNS: "the host name does not resolve",
    K_REFUSED: "the connection was refused (wrong port or the management service is off)",
    K_TIMEOUT: "the array did not answer in time",
    K_TLS_CERT: "the certificate is not trusted (self-signed or from an unknown authority): add its CA, or pin its fingerprint",
    K_TLS: "the TLS handshake failed",
    K_AUTH: "the API token was refused",
    K_FORBIDDEN: "the account is not allowed to read this",
    K_API_OLD: "the array offers no REST 2.x API (Purity too old)",
    K_NOT_FOUND: "this array's Purity release has no such endpoint",
    K_RATE: "the array asked the client to slow down",
    K_SERVER: "the array reported an internal error",
    K_NETWORK: "the network connection failed",
    K_BAD: "the array's answer was not what the API documents",
    K_PIN: "the certificate is not the pinned one",
    K_UNKNOWN_ARRAY: "the host answered, but not as a FlashArray or FlashBlade",
}


class PureError(Exception):
    def __init__(self, kind, detail="", status=None, path=""):
        self.kind, self.detail, self.status, self.path = kind, str(detail or ""), status, path
        super().__init__(f"{kind}: {MESSAGES.get(kind, '')}" + (f" ({self.detail})" if self.detail else ""))

    def as_dict(self):
        return {"kind": self.kind, "message": MESSAGES.get(self.kind, ""), "detail": self.detail[:300], "status": self.status, "path": self.path}


def fingerprint(der):
    """SHA-256 of a DER certificate, as lower-case hex with colons (what browsers and `openssl x509 -fingerprint` show)."""
    h = hashlib.sha256(der).hexdigest()
    return ":".join(h[i:i + 2] for i in range(0, len(h), 2))


def norm_fingerprint(fp):
    return "".join(c for c in str(fp or "").lower() if c in "0123456789abcdef")


def _ver_key(v):
    out = []
    for p in str(v).split("."):
        out.append(int(p) if p.isdigit() else -1)
    return out


def classify(exc):
    """The error kind of an exception raised by the socket or ssl layers."""
    if isinstance(exc, PureError):
        return exc.kind
    if isinstance(exc, socket.gaierror):
        return K_DNS
    if isinstance(exc, ConnectionRefusedError):
        return K_REFUSED
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return K_TIMEOUT
    if isinstance(exc, ssl.SSLCertVerificationError):
        return K_TLS_CERT
    if isinstance(exc, ssl.SSLError):
        # "certificate verify failed" can arrive as a plain SSLError on some builds
        return K_TLS_CERT if "CERTIFICATE_VERIFY_FAILED" in str(exc) else K_TLS
    if isinstance(exc, (ConnectionError, OSError, HTTPException)):
        return K_NETWORK
    return K_NETWORK


class PureClient:
    """One array. Use as a context manager, or call connect() and close().

    host, port      management address (port 443 unless the array was moved)
    token           the API token of a read-only user (or None when `session` is given)
    flavor          "auto", "flasharray" or "flashblade"
    tls             "verify" | "pin" | "insecure";  ca_file for "verify" with a private CA;  pin = sha256 fingerprint for "pin"
    connect_timeout, read_timeout, deadline   seconds: the TCP connect, one read, and the whole of a call with its retries
    retries         extra attempts for a transient error
    scheme          "https" (always, outside the tests)
    """

    def __init__(self, host, token, flavor="auto", port=443, tls="verify", ca_file=None, pin=None, connect_timeout=8, read_timeout=30,
                 deadline=120, retries=2, scheme="https", user_agent=USER_AGENT, page_size=500, max_pages=400, sleep=time.sleep):
        self.host, self.port, self.token = str(host).strip(), int(port or 443), token
        self.flavor, self.tls, self.ca_file, self.pin = flavor, tls, ca_file, norm_fingerprint(pin)
        self.connect_timeout, self.read_timeout, self.deadline, self.retries = connect_timeout, read_timeout, deadline, max(0, retries)
        self.scheme, self.user_agent, self.page_size, self.max_pages, self._sleep = scheme, user_agent, page_size, max_pages, sleep
        self.versions, self.version, self.session, self.seen_fingerprint = [], None, None, None
        self.kind = None            # "flasharray" or "flashblade" once connected
        self.calls = []             # (path, status, milliseconds, note) of every request, for the diagnostic report
        self._conn = None
        self._t0 = None

    # ── connection ────────────────────────────────────────────────────────────────────────────────
    def _context(self):
        if self.tls == "insecure" or self.tls == "pin":
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            return ctx
        ctx = ssl.create_default_context(cafile=self.ca_file) if self.ca_file else ssl.create_default_context()
        return ctx

    def _open(self):
        if self._conn is not None:
            return self._conn
        if self.scheme == "http":
            conn = HTTPConnection(self.host, self.port, timeout=self.connect_timeout)
        else:
            conn = HTTPSConnection(self.host, self.port, timeout=self.connect_timeout, context=self._context())
        conn.connect()
        conn.sock.settimeout(self.read_timeout)
        if self.scheme == "https":
            try:
                der = conn.sock.getpeercert(binary_form=True)
            except (ValueError, AttributeError):
                der = None
            if der:
                self.seen_fingerprint = fingerprint(der)
                if self.tls == "pin" and self.pin and norm_fingerprint(self.seen_fingerprint) != self.pin:
                    conn.close()
                    raise PureError(K_PIN, "saw " + self.seen_fingerprint, path="(tls)")
        self._conn = conn
        return conn

    def close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *a):
        self.logout()
        self.close()

    # ── one request, with the retry loop ──────────────────────────────────────────────────────────
    def _request(self, method, path, params=None, headers=None, auth=True, retry=True, body=None):
        qs = ("?" + urllib.parse.urlencode(params, doseq=True)) if params else ""
        attempt, last = 0, None
        t_end = (self._t0 or time.time()) + self.deadline if self._t0 else time.time() + self.deadline
        while True:
            started = time.time()
            try:
                conn = self._open()
                h = {"Accept": "application/json", "User-Agent": self.user_agent}
                if auth and self.session:
                    h["x-auth-token"] = self.session
                if auth and getattr(self, "extra_headers", None):
                    h.update(self.extra_headers)   # a subclass that signs in another way (basic, bearer) sets these
                if headers:
                    h.update(headers)
                conn.request(method, path + qs, body=body, headers=h)
                resp = conn.getresponse()
                rbody = resp.read()
                ms = int((time.time() - started) * 1000)
                status = resp.status
                self.calls.append((path, status, ms, ""))
                if status in (401, 403):
                    raise PureError(K_AUTH if status == 401 else K_FORBIDDEN, _msg(rbody), status, path)
                if status == 404:
                    raise PureError(K_NOT_FOUND, _msg(rbody), status, path)
                if status == 429:
                    ra = resp.getheader("Retry-After")
                    raise PureError(K_RATE, "retry after " + str(ra) if ra else "", status, path)
                if status >= 500:
                    raise PureError(K_SERVER, _msg(rbody), status, path)
                if status >= 400:
                    raise PureError(K_BAD, _msg(rbody), status, path)
                if resp.getheader("Connection", "").lower() == "close":
                    self.close()
                return status, resp, rbody
            except PureError as e:
                last = e
                if e.kind in (K_TLS_CERT, K_PIN):
                    self.close()
            except (socket.timeout, TimeoutError, ssl.SSLError, ConnectionError, OSError, HTTPException) as e:
                self.close()
                last = PureError(classify(e), repr(e)[:200], path=path)
                self.calls.append((path, 0, int((time.time() - started) * 1000), last.kind))
            if not retry or last.kind not in RETRYABLE or attempt >= self.retries or time.time() >= t_end:
                raise last
            wait = min(20.0, (2 ** attempt) + random.random())
            if last.kind == K_RATE and last.detail.startswith("retry after "):
                try:
                    wait = min(30.0, float(last.detail.split()[-1]))
                except ValueError:
                    pass
            self._sleep(wait)
            attempt += 1

    def _json(self, body, path):
        try:
            return json.loads(body.decode("utf-8")) if body else {}
        except (ValueError, UnicodeDecodeError):
            raise PureError(K_BAD, "not JSON", path=path)

    # ── session ───────────────────────────────────────────────────────────────────────────────────
    def connect(self):
        """Discover the REST versions, log in, tell the kind of array. Raises PureError."""
        self._t0 = time.time()
        _, _, body = self._request("GET", "/api/api_version", auth=False)
        d = self._json(body, "/api/api_version")
        vs = d.get("version") or d.get("versions") or []
        if not isinstance(vs, list):
            raise PureError(K_UNKNOWN_ARRAY, "no version list", path="/api/api_version")
        self.versions = sorted([str(v) for v in vs], key=_ver_key)
        v2 = [v for v in self.versions if v.startswith("2.") and v[2:].replace(".", "").isdigit()]
        if not v2:
            if not self.versions:
                raise PureError(K_UNKNOWN_ARRAY, "empty version list", path="/api/api_version")
            raise PureError(K_API_OLD, "versions: " + ", ".join(self.versions[-3:]), path="/api/api_version")
        self.version = v2[-1]
        order = {"flasharray": ["flasharray", "flashblade"], "flashblade": ["flashblade", "flasharray"]}.get(self.flavor, ["flasharray", "flashblade"])
        err = None
        for kind in order:
            path = f"/api/{self.version}/login" if kind == "flasharray" else "/api/login"
            try:
                _, resp, _ = self._request("POST", path, headers={"api-token": self.token or ""}, auth=False)
            except PureError as e:
                if e.kind == K_NOT_FOUND and self.flavor == "auto":
                    err = e
                    continue
                raise
            tok = resp.getheader("x-auth-token")
            if not tok:
                raise PureError(K_BAD, "login gave no x-auth-token", path=path)
            self.session, self.kind = tok, kind
            return self
        raise PureError(K_UNKNOWN_ARRAY, "no login endpoint answered" + (": " + err.detail if err else ""), path="/api/login")

    def logout(self):
        if not self.session:
            return
        try:
            path = f"/api/{self.version}/logout" if self.kind == "flasharray" else "/api/logout"
            self._request("POST", path, retry=False)
        except PureError:
            pass
        self.session = None

    # ── reads ─────────────────────────────────────────────────────────────────────────────────────
    def _base(self):
        return f"/api/{self.version}"

    def get(self, endpoint, params=None, paginate=True):
        """Every item of a list endpoint (all pages), or the object of a single-object answer. Raises PureError.
        A session that expired is renewed once."""
        path = self._base() + "/" + endpoint.lstrip("/")
        params = dict(params or {})
        items, token, pages, relogins = [], None, 0, 0
        while True:
            q = dict(params)
            if paginate:
                q.setdefault("limit", self.page_size)
                if token:
                    q["continuation_token"] = token
            try:
                _, _, body = self._request("GET", path, params=q)
            except PureError as e:
                if e.kind == K_AUTH and relogins < 3 and self.token:   # a session that ended: log in again (a token that is really refused fails the same login)
                    relogins += 1
                    self.session = None
                    self.connect()
                    continue
                raise
            d = self._json(body, path)
            if not isinstance(d, dict) or "items" not in d:
                return d
            items.extend(d.get("items") or [])
            pages += 1
            token = d.get("continuation_token")
            if not paginate or not token or not d.get("more_items_remaining", bool(token)) or pages >= self.max_pages:
                return items

    def try_get(self, endpoint, params=None, paginate=True, default=None):
        """(data, None) or (default, error dict): a missing endpoint or a refused read is recorded and the collection carries on."""
        try:
            return self.get(endpoint, params, paginate), None
        except PureError as e:
            return default, e.as_dict()


def _msg(body):
    try:
        d = json.loads(body.decode("utf-8"))
        errs = d.get("errors") if isinstance(d, dict) else None
        if errs and isinstance(errs, list) and isinstance(errs[0], dict):
            return str(errs[0].get("message") or errs[0])[:200]
        if isinstance(d, dict):
            return str(d.get("message") or d.get("msg") or "")[:200]
    except Exception:
        pass
    return (body[:120].decode("utf-8", "replace") if body else "")
