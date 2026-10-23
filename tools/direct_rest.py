"""REST clients for the NetApp systems AutoTAM can read directly: ONTAP (HTTP basic), E-Series SANtricity Web Services (HTTP basic) and StorageGRID's Grid
Management API (a bearer token from a sign-in). They reuse the request loop of pure_client (time limits, retries, error classes, TLS modes, certificate
pinning) so every vendor fails and reports in the same way. Read-only: nothing here sends anything but GET, apart from StorageGRID's sign-in.
"""
import base64
import json
import re

import pure_client as pc
from pure_client import PureError, K_AUTH, K_BAD, K_NOT_FOUND, K_UNKNOWN_ARRAY  # noqa: F401


class BasicRest(pc.PureClient):
    """JSON over HTTPS with HTTP basic authentication (ONTAP, SANtricity)."""

    def __init__(self, host, username, password, **kw):
        kw.setdefault("page_size", 1000)
        super().__init__(host, token=None, **kw)
        raw = f"{username or ''}:{password or ''}".encode("utf-8")
        self.extra_headers = {"Authorization": "Basic " + base64.b64encode(raw).decode("ascii")}
        self.username = username
        self.kind = None

    def connect(self, probe, probe_params=None, kind=None):
        """Prove the address, the account and the API with one cheap read; returns its JSON."""
        import time as _t
        self._t0 = _t.time()
        d = self.jget(probe, probe_params)
        self.kind = kind
        return d

    def jget(self, path, params=None):
        _, _, body = self._request("GET", path, params=params)
        return self._json(body, path)

    def try_jget(self, path, params=None, default=None):
        try:
            return self.jget(path, params), None
        except PureError as e:
            return default, e.as_dict()

    def records(self, path, params=None, max_pages=60):
        """An ONTAP list: {"records": [...], "_links": {"next": {"href": ...}}}; every page is read, up to max_pages."""
        params = dict(params or {})
        params.setdefault("max_records", self.page_size)
        out, nxt, pages = [], None, 0
        while True:
            if nxt:
                d = self._json(self._request("GET", nxt)[2], nxt)
            else:
                d = self.jget(path, params)
            if not isinstance(d, dict):
                return d
            if "records" not in d:
                return d
            out.extend(d.get("records") or [])
            pages += 1
            nxt = ((d.get("_links") or {}).get("next") or {}).get("href")
            if not nxt or pages >= max_pages:
                return out

    def try_records(self, path, params=None, default=None, max_pages=60):
        try:
            return self.records(path, params, max_pages), None
        except PureError as e:
            return default if default is not None else [], e.as_dict()


class GridRest(BasicRest):
    """StorageGRID Grid Management API: sign in with POST /api/<v>/authorize, then 'Authorization: Bearer <token>'. The API version is the highest of
    v4, v3 that answers; every answer is {"responseTime", "status", "apiVersion", "data"}."""
    VERSIONS = ("v4", "v3")

    def __init__(self, host, username, password, **kw):
        super().__init__(host, username, password, **kw)
        self.extra_headers = {}
        self.password = password
        self.api = None

    def connect(self, *a, **k):
        import time as _t
        self._t0 = _t.time()
        last = None
        for v in self.VERSIONS:
            body = json.dumps({"username": self.username, "password": self.password, "cookie": False, "csrfToken": False}).encode("utf-8")
            try:
                _, _, raw = self._request("POST", f"/api/{v}/authorize", headers={"Content-Type": "application/json"}, auth=False, body=body)
            except PureError as e:
                last = e
                if e.kind == K_NOT_FOUND:
                    continue
                raise
            d = self._json(raw, f"/api/{v}/authorize")
            tok = d.get("data") if isinstance(d, dict) else None
            if not tok or not isinstance(tok, str):
                raise PureError(K_BAD, "the sign-in gave no token", path=f"/api/{v}/authorize")
            self.extra_headers = {"Authorization": "Bearer " + tok}
            self.api = v
            self.kind = "storagegrid"
            return self
        raise PureError(K_UNKNOWN_ARRAY, "no Grid Management API answered" + (": " + last.detail if last else ""), path="/api/v4/authorize")

    def data(self, endpoint, params=None):
        """The `data` of a /grid or /org operation."""
        d = self.jget(f"/api/{self.api}/{endpoint.lstrip('/')}", params)
        if isinstance(d, dict) and "data" in d:
            return d["data"]
        return d

    def try_data(self, endpoint, params=None, default=None):
        try:
            return self.data(endpoint, params), None
        except PureError as e:
            return default, e.as_dict()


_DURATION_RX = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$")


def iso_duration_seconds(s):
    """ONTAP gives lag as an ISO 8601 duration ("PT2H3M"). Returns seconds, or None when it is not one."""
    m = _DURATION_RX.match(str(s or ""))
    if not m:
        return None
    d, h, mi, sec = (float(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + sec
