"""The Pure Storage reference library: what AutoTAM knows about Purity releases and vulnerabilities, kept beside the NetApp library and used the same way
(a library that is read, checked against each system, and turned into findings). Standard library only; no AI.

Sources, and only these:
  * vulnerabilities: the National Vulnerability Database (public, no sign-in): every CVE whose CPE vendor is purestorage, read through its REST feed. The
    affected Purity versions are taken from the CVE's own text and CPE ranges; a CVE with no readable range is listed but never reported as a finding.
  * releases and lifecycle: Pure's release centre, end-of-life schedule and security bulletins need a Pure sign-in, so AutoTAM does not read them. A person
    who has access exports a table (JSON or CSV) and imports it here; it is stored as given, with its source and import date, and used exactly like the
    NVD data. Nothing about releases is invented.

Files (in <data dir>/pure_library/): advisories.json, releases.json, state.json. Everything is read defensively and written atomically.
"""
import csv
import io
import json
import os
import re
import tempfile
import time
import urllib.parse
from datetime import datetime, timezone, date

NVD = "https://services.nvd.nist.gov/rest/json/cves/2.0"
QUERIES = ("virtualMatchString=cpe:2.3:a:purestorage:*", "keywordSearch=Purity")
SUBDIR = "pure_library"
SHIPPED = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reference", "pure-library")   # the copy that ships with the program
PRODUCTS = ("FA", "FB")


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _dir(data_dir):
    d = os.path.join(str(data_dir), SUBDIR)
    os.makedirs(d, exist_ok=True)
    return d


def _read(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _write(path, obj):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _held(d, name, default):
    """A library file from the data folder, else the copy that ships (so a machine with no internet still has the vulnerabilities)."""
    got = _read(os.path.join(d, name), None)
    return got if got is not None else _read(os.path.join(SHIPPED, name), default)


def vkey(v):
    """Sortable form of a version such as '6.4.10' (missing parts count as 0); None when it has no number."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+){0,3})", str(v or ""))
    if not m:
        return None
    p = [int(x) for x in m.group(1).split(".")]
    return tuple(p + [0] * (4 - len(p)))


def line_of(v):
    """'6.4.10' -> '6.4' (a release line)."""
    k = vkey(v)
    return "%d.%d" % (k[0], k[1]) if k else ""


# ── vulnerabilities (NVD) ────────────────────────────────────────────────────────────────────────
_RANGE = re.compile(r"(\d+\.\d+(?:\.\d+)?)\s*(?:-|–|to|through)\s*(\d+\.\d+(?:\.\d+)?)")
_BEFORE = re.compile(r"(?:prior to|before|earlier than|below)\s+(?:version\s+)?(\d+\.\d+(?:\.\d+)?)", re.I)


def _products(text, cpes):
    blob = (text + " " + " ".join(cpes)).lower()
    out = set()
    if "purity//fa" in blob or "purity\\/\\/fa" in blob or "flasharray" in blob:
        out.add("FA")
    if "purity//fb" in blob or "purity\\/\\/fb" in blob or "flashblade" in blob:
        out.add("FB")
    return sorted(out)


_MARK = re.compile(r"purity[^a-z0-9]{0,6}(fa|fb)|flash(array|blade)", re.I)


def _product_at(text, pos):
    """The product a version in a description belongs to: the nearest Purity//FA or Purity//FB (FlashArray, FlashBlade) named before it, else None."""
    p = None
    for m in _MARK.finditer(text):
        if m.start() > pos:
            break
        t = (m.group(1) or m.group(2)).lower()
        p = "FA" if t in ("fa", "array") else "FB"
    return p


def _cpe_product(crit):
    parts = crit.split(":")
    name = parts[4].lower() if len(parts) > 4 else ""
    return "FB" if ("fb" in name or "blade" in name) else "FA" if ("fa" in name or "array" in name) else None


def parse_cve(item):
    """One NVD vulnerability -> a library entry, or None when it is not about a Pure product."""
    c = item.get("cve") or {}
    cid = c.get("id")
    if not cid:
        return None
    text = next((d.get("value", "") for d in c.get("descriptions", []) if d.get("lang") == "en"), "")
    cpes, ranges = [], []
    for conf in c.get("configurations", []) or []:
        for node in conf.get("nodes", []) or []:
            for m in node.get("cpeMatch", []) or []:
                crit = str(m.get("criteria", ""))
                if ":purestorage:" not in crit:
                    continue
                cpes.append(crit)
                lo, hi = m.get("versionStartIncluding"), m.get("versionEndExcluding") or m.get("versionEndIncluding")
                if lo or hi:
                    ranges.append({"from": lo, "to": hi, "to_inclusive": bool(m.get("versionEndIncluding")), "product": _cpe_product(crit)})
                else:
                    parts = crit.split(":")
                    if len(parts) > 5 and parts[5] not in ("*", "-", ""):
                        ranges.append({"from": parts[5], "to": parts[5], "to_inclusive": True, "product": _cpe_product(crit)})
    if not cpes and "pure storage" not in text.lower() and "purity" not in text.lower():
        return None
    for m in _RANGE.finditer(text):      # "Purity//FA 6.2.0 - 6.2.3, 6.1.0 - 6.1.12"
        ranges.append({"from": m.group(1), "to": m.group(2), "to_inclusive": True, "from_text": True, "product": _product_at(text, m.start())})
    for m in _BEFORE.finditer(text):
        ranges.append({"from": None, "to": m.group(1), "to_inclusive": False, "from_text": True, "product": _product_at(text, m.start())})
    cvss = None
    for k in ("cvssMetricV31", "cvssMetricV40", "cvssMetricV30", "cvssMetricV2"):
        for m in (c.get("metrics") or {}).get(k, []) or []:
            d = m.get("cvssData") or {}
            if d.get("baseScore") is not None:
                cvss = {"score": d["baseScore"], "severity": (d.get("baseSeverity") or m.get("baseSeverity") or "").lower(), "version": d.get("version")}
                break
        if cvss:
            break
    seen, uniq = set(), []
    for r in ranges:
        k = json.dumps(r, sort_keys=True)
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return {"id": cid, "published": (c.get("published") or "")[:10], "modified": (c.get("lastModified") or "")[:10], "summary": text[:600], "cvss": cvss,
            "products": _products(text, cpes), "ranges": uniq, "url": "https://nvd.nist.gov/vuln/detail/" + cid, "source": "National Vulnerability Database"}


def sweep(data_dir, fetch=None, sleep=time.sleep, page=200, max_pages=20, pause=6.5):
    """Read the NVD feed for Pure products and replace advisories.json. `fetch(url)` returns (text, error) like library_updater.http_get; without one that
    function is used. The NVD asks for six seconds between calls without an API key, which `pause` keeps. Returns a short report."""
    if fetch is None:
        import library_updater as lu
        fetch = lu.http_get
    entries, errors, calls = {}, [], 0
    for q in QUERIES:
        idx = 0
        for _ in range(max_pages):
            url = "%s?%s&resultsPerPage=%d&startIndex=%d" % (NVD, q, page, idx)
            if calls:
                sleep(pause)
            calls += 1
            r = fetch(url)
            body, err = (r if isinstance(r, tuple) else (r, None))
            if not body:
                errors.append({"query": q.split("=")[0], "error": str(err or "no answer")[:120]})
                break
            try:
                d = json.loads(body)
            except ValueError:
                errors.append({"query": q.split("=")[0], "error": "not JSON"})
                break
            for v in d.get("vulnerabilities", []) or []:
                e = parse_cve(v)
                if e:
                    entries[e["id"]] = e
            idx += page
            if idx >= int(d.get("totalResults") or 0):
                break
    path_dir = _dir(data_dir)
    state = _read(os.path.join(path_dir, "state.json"), {})
    if entries or not errors:        # a failed sweep never wipes what is already held
        _write(os.path.join(path_dir, "advisories.json"), {"updated": _now(), "source": "NVD", "items": sorted(entries.values(), key=lambda e: e["id"])})
        state.update(last_sweep=_now(), advisories=len(entries), sweep_errors=errors)
    else:
        state.update(last_sweep_failed=_now(), sweep_errors=errors)
    _write(os.path.join(path_dir, "state.json"), state)
    return {"advisories": len(entries), "errors": errors, "calls": calls}


# ── releases and lifecycle (imported) ────────────────────────────────────────────────────────────
COLUMNS = ("product", "version", "date", "type", "end_of_life", "source_url", "note")


def _norm_row(r):
    p = str(r.get("product") or "").strip().upper().replace("PURITY//", "").replace("FLASHARRAY", "FA").replace("FLASHBLADE", "FB")
    v = str(r.get("version") or "").strip()
    if p not in PRODUCTS or not vkey(v):
        return None, "product must be FA or FB and version a number such as 6.4.10"
    out = {"product": p, "version": v, "line": line_of(v)}
    for k in ("date", "end_of_life"):
        t = str(r.get(k) or "").strip()
        if t and not re.match(r"^\d{4}-\d{2}-\d{2}$", t):
            return None, k + " must be YYYY-MM-DD"
        out[k] = t
    out["type"] = str(r.get("type") or "").strip()[:40]
    out["source_url"] = str(r.get("source_url") or "").strip()[:300]
    out["note"] = str(r.get("note") or "").strip()[:300]
    return out, None


def import_releases(data_dir, text, fmt=None, source=""):
    """Add or replace release rows from JSON (a list of objects) or CSV (header row with the COLUMNS). Returns {'added','updated','errors'}."""
    text = str(text or "").lstrip("﻿")
    fmt = fmt or ("json" if text.lstrip()[:1] in "[{" else "csv")
    try:
        rows = json.loads(text) if fmt == "json" else list(csv.DictReader(io.StringIO(text)))
    except ValueError as e:
        return {"added": 0, "updated": 0, "errors": [str(e)[:120]]}
    if isinstance(rows, dict):
        rows = rows.get("releases") or rows.get("items") or []
    d = _dir(data_dir)
    cur = _held(d, "releases.json", {"items": []})
    by = {(x["product"], x["version"]): x for x in cur.get("items", [])}
    res = {"added": 0, "updated": 0, "errors": []}
    for i, r in enumerate(rows if isinstance(rows, list) else []):
        n, bad = _norm_row(r if isinstance(r, dict) else {})
        if bad:
            res["errors"].append("row %d: %s" % (i + 1, bad))
            continue
        n["imported"] = date.today().isoformat()
        n["import_source"] = str(source or "")[:120]
        res["updated" if (n["product"], n["version"]) in by else "added"] += 1
        by[(n["product"], n["version"])] = n
    if res["added"] or res["updated"]:
        _write(os.path.join(d, "releases.json"), {"updated": _now(), "items": sorted(by.values(), key=lambda x: (x["product"], vkey(x["version"])))})
        st = _read(os.path.join(d, "state.json"), {})
        st.update(last_import=_now(), releases=len(by))
        _write(os.path.join(d, "state.json"), st)
    return res


def status(data_dir):
    d = os.path.join(str(data_dir), SUBDIR)
    st = _read(os.path.join(d, "state.json"), {})
    adv = _held(d, "advisories.json", {"items": []}).get("items", [])
    rel = _held(d, "releases.json", {"items": []}).get("items", [])
    return {"advisories": len(adv), "releases": len(rel), "shipped": not os.path.exists(os.path.join(d, "advisories.json")), "last_sweep": st.get("last_sweep"), "last_sweep_failed": st.get("last_sweep_failed"), "last_import": st.get("last_import"),
            "sweep_errors": st.get("sweep_errors") or []}


# ── assessing a system ───────────────────────────────────────────────────────────────────────────
def _in_range(vk, r):
    lo, hi = vkey(r.get("from")), vkey(r.get("to"))
    if lo and vk < lo:
        return False
    if hi:
        return vk <= hi if r.get("to_inclusive") else vk < hi
    return lo is not None   # only a lower bound: not a firm range


def _firm(r):
    return bool(r.get("to") or r.get("from")) and (r.get("to") or r.get("from_text") is None)


def assess(data_dir, product, version, today=None):
    """What the library says about one Purity release: {'advisories': [...], 'release': {...} or None}. product is 'FA' or 'FB'."""
    d = os.path.join(str(data_dir), SUBDIR)
    vk = vkey(version)
    out = {"advisories": [], "release": None}
    if not vk or product not in PRODUCTS:
        return out
    for a in _held(d, "advisories.json", {"items": []}).get("items", []):
        if a.get("products") and product not in a["products"]:
            continue
        if any(_in_range(vk, r) for r in a.get("ranges", []) if r.get("to") and r.get("product") in (None, product)):
            out["advisories"].append({k: a[k] for k in ("id", "summary", "cvss", "url", "published")})
    rel = [x for x in _held(d, "releases.json", {"items": []}).get("items", []) if x["product"] == product]
    if rel:
        ln = line_of(version)
        same = [x for x in rel if x["line"] == ln]
        mine = next((x for x in same if vkey(x["version"]) == vk), None)
        latest = max(same, key=lambda x: vkey(x["version"])) if same else None
        t = (today or date.today())
        eol = (mine or {}).get("end_of_life") or next((x["end_of_life"] for x in same if x.get("end_of_life")), "")
        days = None
        if eol:
            try:
                days = (date.fromisoformat(eol) - t).days
            except ValueError:
                pass
        out["release"] = {"line": ln, "known": bool(mine), "type": (mine or latest or {}).get("type", ""), "latest_in_line": latest["version"] if latest else None,
                          "newer_in_line": bool(latest and vkey(latest["version"]) > vk), "end_of_life": eol, "days_to_end_of_life": days, "source_url": (mine or latest or {}).get("source_url", "")}
    return out


def _sev(cvss):
    s = (cvss or {}).get("score")
    return "critical" if s is not None and s >= 9 else "warning" if s is not None and s >= 7 else "info"


def findings_for(data_dir, product, version, today=None):
    a = assess(data_dir, product, version, today)
    out = []
    for x in a["advisories"]:
        sc = (x.get("cvss") or {})
        out.append({"id": "pure-advisory-" + x["id"], "severity": _sev(x.get("cvss")), "title": x["id"] + " affects this Purity release",
                    "detail": " ".join((x["summary"] or "").split())[:240] + ((" CVSS " + str(sc.get("score"))) if sc.get("score") is not None else ""), "evidence": {"cve": x["id"], "url": x["url"]}})
    r = a["release"]
    if r:
        if r["days_to_end_of_life"] is not None and r["days_to_end_of_life"] < 0:
            out.append({"id": "pure-release-eol", "severity": "critical", "title": "This Purity release line is past its end of life", "detail": "%s ended %s" % (r["line"], r["end_of_life"]), "evidence": r})
        elif r["days_to_end_of_life"] is not None and r["days_to_end_of_life"] < 180:
            out.append({"id": "pure-release-eol-soon", "severity": "warning", "title": "This Purity release line reaches its end of life within six months", "detail": "%s ends %s (%d days)" % (r["line"], r["end_of_life"], r["days_to_end_of_life"]), "evidence": r})
        if r["newer_in_line"]:
            out.append({"id": "pure-release-behind", "severity": "info", "title": "A newer release exists in this Purity line", "detail": "running %s, latest in the %s line is %s" % (version, r["line"], r["latest_in_line"]), "evidence": r})
    return out


def enrich(payload, data_dir):
    """Add library findings to a collected Pure payload (one array, or the systems of a Pure1 source). Never raises."""
    try:
        targets = payload.get("systems") if isinstance(payload.get("systems"), list) else [payload]
        for t in targets:
            idn = t.get("identity") or {}
            prod = "FB" if idn.get("product") == "FlashBlade" else "FA" if idn.get("product") == "FlashArray" else None
            if not prod or not idn.get("os_version"):
                continue
            f = findings_for(data_dir, prod, idn["os_version"])
            if f:
                t.setdefault("findings", []).extend(f)
            t["library"] = {"checked": _now(), "advisories": sum(1 for x in f if x["id"].startswith("pure-advisory-"))}
    except Exception:   # the library must never take a collection down
        pass
    return payload
