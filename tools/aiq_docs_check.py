"""Ongoing check of AutoTAM against NetApp's published Active IQ (Digital Advisor) API documentation.

    python tools/aiq_docs_check.py            run the check, print the report
    python tools/aiq_docs_check.py --report   print the last report

The reference updater keeps the documentation pages (data/library_refreshed/Active-IQ-API/); this reads them and answers three questions each time it runs (the
session-start routine runs it after every sweep, so a change in NetApp's practices shows up the same day):
  1. FACTS: do the pages still say what AutoTAM is built on (300 requests per 5 minutes, 60 second time-out, 1 hour access token, 7 day refresh token, 90 day personal
     token, 429 / 504 codes), and does the code still stay inside them? A fact that is no longer found, or a limit the code exceeds, is reported.
  2. EXAMPLES: every example query on the sample-queries page is validated against the published schema; a failing one means the documentation and the schema disagree
     or the schema moved. The roots and fields the examples use that none of AutoTAM's own queries read are listed (candidates for new content).
  3. CHANGES: a fact line whose wording changed since the last run is listed so it is read and answered.
The report goes to data/aiq_docs_report.json; maintenance.py prints it at session start.
"""
import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

try:
    import vendor_path  # noqa: F401
except ImportError:
    pass

ROOT = Path(__file__).resolve().parents[1]
FOLDER = "library_refreshed/Active-IQ-API"
REPORT = "aiq_docs_report.json"
# Example-query errors known to be the documentation's own (checked 2026-11-21 against the published schema); remove an entry when the page is corrected.
KNOWN_DOC_ERRORS = ["usedSnapshotsAndFlexClonesKiB", "usedWithoutSnapshotsAndFlexClonesKiB", "Cannot query field 'system' on type 'Query'", "Cannot query field 'id' on type 'System'"]
# Words the prose pages use that are not schema names: REST parameters, JSON keys of the token call, placeholders, product words (read 2026-11-21).
KNOWN_TERMS = {"iOS", "vCenters", "accessToken", "refreshToken", "filterByPlatform", "variableName", "getSystems",
  # REST path segments in the table of retired REST endpoints on the migration page (read 2026-12-21)
  "acknowledgeRisk", "allDetails", "byPriority", "getOntapList", "ontapFirmware", "systemList"}

# (id, page file contains, regex that must still match, what it says, how AutoTAM follows it)
FACTS = [
    ("rate-limit", "rate-query-limits", r"300\s+requests", "300 requests per five-minute period per originating IP", "limiter"),
    ("rate-window", "rate-query-limits", r"(five|5)[ -]minute", "the window is five minutes", "limiter"),
    ("timeout", "rate-query-limits", r"60\s+seconds", "a request longer than 60 seconds is ended (504)", "capture"),
    ("code-429", "error-handling", r"429", "HTTP 429 when the limit is passed", "retry"),
    ("code-504", "rate-query-limits", r"REQUEST_TIMEOUT", "HTTP 504 REQUEST_TIMEOUT", "retry"),
    ("err-unauth", "error-handling", r"UNAUTHENTICATED", "UNAUTHENTICATED for a missing or expired token", "auth"),
    ("err-forbidden", "error-handling", r"FORBIDDEN", "FORBIDDEN for a missing role", "auth"),
    ("access-1h", "authentication", r"(1|one)\s*hour|60\s*minutes", "access token valid one hour", "auth"),
    ("refresh-7d", "authentication", r"7\s*days|seven\s*days", "refresh token valid seven days, replaced at each use", "auth"),
    ("pat-90d", "decide-token-type", r"90\s*days", "personal access token up to 90 days", "pat"),
    ("pagination", "pagination", r"pageSize", "lists are paged with pageSize and after", "paging"),
]


def _pages(root):
    d = Path(root) / "data" / FOLDER
    return {p.name: p.read_text(encoding="utf-8", errors="replace") for p in sorted(d.glob("*.md"))} if d.is_dir() else {}


def _code_limits(root):
    """What the code does about the limits: (calls allowed per 300 s by the limiter, calls per 300 s the capture paces to)."""
    out = {"limiter": None, "capture": None}
    s = (Path(root) / "server.py").read_text(encoding="utf-8", errors="replace")
    m = re.search(r'ARIA_GQL_BUDGET",\s*"(\d+)"', s)
    out["limiter"] = int(m.group(1)) if m else None
    c = (Path(root) / "tools" / "aiq_raw_capture.py").read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^MIN_INTERVAL\s*=\s*([\d.]+)", c, re.M)
    out["capture"] = int(300 / float(m.group(1))) if m else None
    return out


def _short(name):
    m = re.search(r"(?:active-iq|digital-advisor-automation)-(.+?)-html", name)
    return (m.group(1) if m else name)[:50]


def _schema_names(schema):
    """Every type, field, argument and enum value the published schema has."""
    names = set(schema.type_map)
    for t in schema.type_map.values():
        for fn, f in (getattr(t, "fields", None) or {}).items():
            names.add(fn)
            names.update(getattr(f, "args", None) or {})
        names.update(getattr(t, "values", None) or {})
    return names


# Figures that are two different rules about the same thing, read in the pages 2026-11-21: a refresh token is valid 7 days, and the chain of refreshes ends 90 days after the login that made it.
CONSISTENT = {("refresh token", "days"): ("90",), ("personal access token", "days"): ("90",)}
TOPICS = ["refresh token", "access token", "personal access token", "requests", "timeout", "timed out"]


def _cross_page(pages):
    """Two pages that give a different figure for the same thing (a number and unit in a sentence about the same topic)."""
    seen = {}
    for name, t in pages.items():
        for sent in re.split(r"(?<=[.!?])\s+|\n", t):
            low = sent.lower()
            for tp in TOPICS:
                if tp in low:
                    for v, u in re.findall(r"\b(\d+)\s*(requests|seconds|minutes|hours|days|months)\b", low):
                        seen.setdefault((tp, u), {}).setdefault(v, set()).add(_short(name))
    out = []
    for (tp, u), vals in seen.items():
        vals = {v: pg for v, pg in vals.items() if v not in CONSISTENT.get((tp, u), ())}
        if len(vals) > 1:
            out.append("the pages disagree on the %s (%s): %s" % (tp, u, "; ".join("%s %s on %s" % (v, u, ", ".join(sorted(pg))) for v, pg in sorted(vals.items()))))
    return out


def extract_queries(text):
    """The complete query / mutation documents in a page: a line starting with query or mutation up to its closing brace."""
    docs, lines, i = [], text.split("\n"), 0
    while i < len(lines):
        if re.match(r"\s*(query|mutation)\b", lines[i]):
            buf, depth, started = [], 0, False
            while i < len(lines):
                buf.append(lines[i])
                depth += lines[i].count("{") - lines[i].count("}")
                started = started or "{" in lines[i]
                i += 1
                if started and depth <= 0:
                    break
            docs.append("\n".join(buf))
        else:
            i += 1
    return docs


def _own_fields(root):
    """Every field name AutoTAM's own queries (api_queries.json) mention."""
    names = set()
    try:
        d = json.loads((Path(root) / "api_queries.json").read_text(encoding="utf-8"))
    except Exception:
        return names
    def walk(o):
        if isinstance(o, str):
            names.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", o))
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(d)
    return names


def check(root=ROOT, schema=None, now=None):
    root = Path(root)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    pages = _pages(root)
    rep = {"at": now.isoformat(), "pages": len(pages), "facts": [], "examples": {}, "unused": [], "changed": [], "problems": []}
    if not pages:
        rep["problems"].append("no Active IQ documentation pages are kept yet (the reference updater has not read them)")
    code = _code_limits(root)
    for fid, key, rx, what, area in FACTS:
        txt = "\n".join(t for n, t in pages.items() if key in n)
        ok = bool(txt) and bool(re.search(rx, txt, re.I))
        rep["facts"].append({"id": fid, "says": what, "found": ok})
        if pages and not ok:
            rep["problems"].append(f"the documentation no longer states: {what} (page '{key}'): read it and amend the code and docs/ACTIVEIQ_API_FACTS.md")
    if code["limiter"] is not None and code["limiter"] >= 300:
        rep["problems"].append(f"the call limiter allows {code['limiter']} calls per 300 s, the published limit is 300")
    if code["capture"] is not None and code["capture"] >= 300:
        rep["problems"].append(f"the raw capture paces to {code['capture']} calls per 300 s, the published limit is 300")
    rep["code"] = code
    # fact lines: hash each sentence holding a number and a unit so a changed figure is noticed
    sig = {}
    for n, t in pages.items():
        for ln in re.findall(r"[^.\n]*\b\d+\s*(?:requests|seconds|minutes|hours|days|months)\b[^.\n]*", t, re.I):
            sig[hashlib.sha1(ln.strip().lower().encode()).hexdigest()[:12]] = ln.strip()[:160]
    sp = root / "data" / "aiq_docs_state.json"
    try:
        old = json.loads(sp.read_text(encoding="utf-8")).get("sig", {})
    except Exception:
        old = None
    if old is not None:
        rep["changed"] = [{"line": v, "kind": "new or reworded"} for k, v in sig.items() if k not in old] + [{"line": v, "kind": "no longer on the page"} for k, v in old.items() if k not in sig]
    # examples against the schema
    if schema is None:
        try:
            import aiq_raw_capture as rc
            schema, why = rc.load_schema(root / "data", fetch=False)
            if schema is None:
                schema, why = rc.load_schema(root, fetch=False)
        except Exception as e:
            why = str(e)
        if schema is None:
            rep["examples"] = {"skipped": "no schema to validate against"}
    if schema:
        from graphql import parse, validate
        own = _own_fields(root)
        n = bad = 0
        unused = {}
        for name, t in pages.items():
            for q in extract_queries(t):
                n += 1
                q2 = re.sub(r"#[^\n]*", "", q)
                try:
                    errs = validate(schema, parse(q2))
                except Exception as e:
                    errs = [e]
                errs = [e for e in errs if "Syntax Error" not in str(e)]          # a fragment quoted in the prose (a placeholder such as "N"), not a whole query
                if errs:
                    bad += 1
                    for e in errs:
                        msg = str(e).splitlines()[0][:140]
                        if any(k in msg for k in KNOWN_DOC_ERRORS):
                            if (_short(name) + ": " + msg) not in rep.setdefault("documentationErrors", []):
                                rep["documentationErrors"].append(_short(name) + ": " + msg)       # NetApp's page is behind its own schema; AutoTAM does not use the field
                        elif msg not in " ".join(rep["problems"]):
                            rep["problems"].append("a documented example query (%s) fails against the published schema: %s" % (_short(name), msg))
                for f in set(re.findall(r"\b([a-zA-Z_][A-Za-z0-9_]*)\b(?=\s*[\({\n])", q2)):
                    if f not in own and f not in ("query", "mutation") and not f[0].isupper():
                        unused[f] = unused.get(f, 0) + 1
        rep["examples"] = {"queries": n, "failing": bad}
        names = _schema_names(schema)
        for pname, t in pages.items():
            ops = set(re.findall(r"\b(?:query|mutation)\s+([A-Za-z_]\w*)", t))
            toks = set(re.findall(r"`([A-Za-z_][A-Za-z0-9_]{3,})`", t)) | set(re.findall(r"\b([a-z]+[A-Z][A-Za-z0-9]+)\b", t)) | set(re.findall(r"\b([A-Z][A-Z0-9]+(?:_[A-Z0-9]+)+)\b", t))
            for x in sorted(toks):
                if x in names or x in ops or x in KNOWN_TERMS or re.match(r"(YOUR|[A-Z_]+)_(TOKEN|ERROR|EXCEEDED|FAILED|INPUT|TIMEOUT|SUCCESS)$", x):
                    continue
                if any(x in m for m in KNOWN_DOC_ERRORS):
                    continue
                rep["problems"].append("%s names '%s', which the published schema does not have (a documentation error, a REST term or a new name): read it, then add it to KNOWN_TERMS if it is harmless" % (_short(pname), x))
        rep["crossPage"] = _cross_page(pages)
        rep["problems"] += rep["crossPage"]
        rep["unused"] = sorted(unused)[:60]
    rep["failed"] = bool(rep["problems"])
    sp.parent.mkdir(exist_ok=True)
    sp.write_text(json.dumps({"at": rep["at"], "sig": sig}), encoding="utf-8")
    (root / "data" / REPORT).write_text(json.dumps(rep, indent=1), encoding="utf-8")
    return rep


def summary(rep):
    if not isinstance(rep, dict) or not rep.get("at"):
        return []
    ex = rep.get("examples") or {}
    out = [f"Active IQ documentation check ({rep.get('pages')} pages): "
           + ("PROBLEMS " if rep.get("problems") else "clean ")
           + f"({sum(1 for f in rep.get('facts', []) if f['found'])}/{len(rep.get('facts', []))} facts still stated, "
           + (f"{ex.get('queries')} example queries, {ex.get('failing')} failing" if 'queries' in ex else 'examples not checked') + ")"]
    out += ["  PROBLEM: " + p for p in rep.get("problems", [])[:6]]
    if rep.get("documentationErrors"):
        out.append(f"  Known errors in NetApp's own pages ({len(rep['documentationErrors'])}, listed in data/aiq_docs_report.json): " + "; ".join(rep["documentationErrors"][:2])[:200])
    out += ["  CHANGED on the pages (" + c["kind"] + "): " + c["line"] for c in rep.get("changed", [])[:6]]
    if rep.get("changed") or rep.get("problems"):
        out.append("  -> Read the page, amend code and docs/ACTIVEIQ_API_FACTS.md, then re-run python tools/aiq_docs_check.py")
    return out


def main(argv):
    if "--report" in argv:
        p = ROOT / "data" / REPORT
        rep = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    else:
        rep = check()
    print("\n".join(summary(rep)) or "no report")
    if "--report" not in argv and rep.get("unused"):
        print("Fields in the documented examples that AutoTAM's queries do not mention:", ", ".join(rep["unused"]))
    return 1 if rep.get("problems") else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
