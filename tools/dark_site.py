"""Dark site mode: no connection leaves the local network.

For sites with no internet (or where Active IQ, Pure1 and NetApp's web pages must not be reached). While the mode is on, any outgoing TCP connection to an address that is
not on the local network (loopback, private ranges, link-local) is refused at the socket, whatever part of AutoTAM asked for it: the Active IQ harvest, token refresh, the
reference updater, Pure1, the vulnerability feed. Systems read directly are on the local network and keep working; one on a public address can be listed under "allow".
The setting is a small file (dark_site.json) in the data folder and is read when the server starts and whenever it is changed.
Standard library only.
"""
import errno
import ipaddress
import json
import os
import socket
import threading

_LOCK = threading.Lock()
_STATE = {"enabled": False, "allow": [], "path": None, "installed": False}
_REAL_CONNECT = socket.socket.connect
_REAL_CONNECT_EX = socket.socket.connect_ex


class DarkSiteError(OSError):
    pass


def enabled():
    return bool(_STATE["enabled"])


def settings():
    return {"enabled": bool(_STATE["enabled"]), "allow": list(_STATE["allow"])}


def _permitted(host):
    h = str(host or "").strip().lower().strip("[]")
    if h in ("localhost", ""):
        return True
    if h in _STATE["allow"]:
        return True
    try:
        ip = ipaddress.ip_address(h.split("%")[0])
    except ValueError:
        return False                       # a name that was not resolved first: refused unless it is on the allow list
    return ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_unspecified


def _guard(address):
    if not _STATE["enabled"]:
        return
    host = address[0] if isinstance(address, tuple) and address else address
    if not _permitted(host):
        raise DarkSiteError(errno.ENETUNREACH, "Dark site mode is on: connections outside the local network are blocked (%s)" % host)


def _connect(self, address):
    if self.family in (socket.AF_INET, socket.AF_INET6):
        _guard(address)
    return _REAL_CONNECT(self, address)


def _connect_ex(self, address):
    if self.family in (socket.AF_INET, socket.AF_INET6):
        try:
            _guard(address)
        except DarkSiteError as e:
            return e.errno
    return _REAL_CONNECT_EX(self, address)


def _save():
    p = _STATE["path"]
    if not p:
        return
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"enabled": bool(_STATE["enabled"]), "allow": _STATE["allow"]}, fh)
    os.replace(tmp, p)


def install(data_dir):
    """Read the saved setting and put the guard on the socket. Safe to call more than once."""
    with _LOCK:
        _STATE["path"] = os.path.join(str(data_dir), "dark_site.json")
        try:
            with open(_STATE["path"], encoding="utf-8") as fh:
                d = json.load(fh)
            _STATE["enabled"] = bool(d.get("enabled"))
            _STATE["allow"] = [str(x).strip().lower() for x in d.get("allow") or [] if str(x).strip()]
        except (OSError, ValueError):
            pass
        if not _STATE["installed"]:
            socket.socket.connect = _connect
            socket.socket.connect_ex = _connect_ex
            _STATE["installed"] = True
    return settings()


def configure(enabled_=None, allow=None):
    with _LOCK:
        if enabled_ is not None:
            _STATE["enabled"] = bool(enabled_)
        if allow is not None:
            _STATE["allow"] = sorted({str(x).strip().lower() for x in allow if str(x).strip()})
        _save()
    return settings()
