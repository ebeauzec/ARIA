"""One estate, one set of rules, on the server.

The same check the browser runs after the system lists are merged (`_normaliseEstate` in app.js): harmless corrections (trimmed names, upper-case states, numbers held as text,
dates in one ISO form) and a list of what cannot be fixed, so a figure that breaks a rule is named instead of silently shown. Nothing is guessed: a value that cannot be read is
left as it was and listed. Running it on the server means every consumer of the merged estate (the API, the exports, the harvest log) sees the same corrected records and the
same issue list; the browser check stays as a second pass and finds nothing left to fix.
"""
import math
import re
from datetime import datetime, timezone

NUMS = ["capacityUsedKB", "capacityAllocatedKB", "clusterCapacityUtilPct", "efficiencyRatio", "nodeCount", "snapMirrorCount"]
DATES = ["hwEndOfSupport", "hwEndOfAvailability", "lastRebootTime", "originalShipDate", "latestAsupDate", "contractEndDate", "swEndOfLimitedSupport", "warrantyEndDate"]
TEXT = ["systemName", "serialNumber", "customerName", "model", "platform", "clusterName"]
_NOT_ONTAP = re.compile(r"storagegrid|^sg\d|santricity|e-?series|^ef\d|pure|flasharray|flashblade", re.I)
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}(T|$)")


def _num(v):
    try:
        n = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def _parse_date(v):
    """A datetime for an ISO-like date or timestamp, None when it cannot be read."""
    t = str(v).strip()
    try:
        d = datetime.fromisoformat(t.replace("Z", "+00:00"))
    except ValueError:
        try:
            d = datetime.strptime(t, "%d %b %Y")
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def normalise(systems):
    """Correct what is safe to correct in place and return {checked, fixed, issues, bySource}."""
    out = {"checked": 0, "fixed": {}, "issues": [], "bySource": {"aiq": 0, "direct": 0, "both": 0}}
    seen = {}

    def fix(s, f, why):
        out["fixed"][why] = out["fixed"].get(why, 0) + 1
        s.setdefault("_normalised", {})[f] = why

    def bad(s, f, what):
        out["issues"].append({"system": s.get("systemName") or s.get("serialNumber") or "(unnamed)", "serial": s.get("serialNumber") or "", "field": f, "problem": what,
                              "source": "direct" if s.get("_direct") else "Active IQ"})

    for s in systems or []:
        if not isinstance(s, dict):
            continue
        out["checked"] += 1
        out["bySource"]["direct" if s.get("_direct") else ("both" if s.get("_directFilled") else "aiq")] += 1
        for f in TEXT:
            if isinstance(s.get(f), str) and s[f] != s[f].strip():
                s[f] = s[f].strip()
                fix(s, f, "trimmed text")
        st = s.get("systemState")
        if isinstance(st, str) and st and st != st.upper():
            s["systemState"] = st.upper()
            fix(s, "systemState", "upper-case state")
        for f in NUMS:
            v = s.get(f)
            if isinstance(v, str) and v.strip() != "":
                n = _num(v)
                if n is not None:
                    s[f] = int(n) if n.is_integer() else n
                    fix(s, f, "number held as text")
                else:
                    bad(s, f, f'"{v}" is not a number')
            elif isinstance(v, float) and not math.isfinite(v):
                bad(s, f, "not a finite number")
        for f in DATES:
            v = s.get(f)
            if not v or not isinstance(v, str):
                continue
            d = _parse_date(v)
            if d is None:
                bad(s, f, f'"{v}" is not a date')
                continue
            if not _ISO.match(v):
                s[f] = d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
                fix(s, f, "date in ISO form")
        if not s.get("serialNumber"):
            bad(s, "serialNumber", "no serial number")
        if not s.get("systemName"):
            bad(s, "systemName", "no system name")
        u = s.get("clusterCapacityUtilPct")
        if isinstance(u, (int, float)) and (u < 0 or u > 100):
            bad(s, "clusterCapacityUtilPct", f"utilisation {u}% is outside 0 to 100")
        c = s.get("capacityUsedKB")
        if isinstance(c, (int, float)) and c < 0:
            bad(s, "capacityUsedKB", "used capacity is negative")
        if s.get("hwEndOfAvailability") and s.get("hwEndOfSupport"):
            a, b = _parse_date(s["hwEndOfAvailability"]), _parse_date(s["hwEndOfSupport"])
            if a and b and b < a:
                bad(s, "hwEndOfSupport", "end of support is before end of availability")
        rel = s.get("osVersion") or s.get("ontapVersion")
        plat = " ".join(str(s.get(k) or "") for k in ("platform", "systemType", "productType", "model"))
        if rel and not _NOT_ONTAP.search(plat) and not re.match(r"^\d+\.\d+", re.sub(r"^NetApp Release\s+", "", str(rel), flags=re.I)):
            bad(s, "osVersion", f'release "{rel}" is not in the form 9.x')
        ser = s.get("serialNumber")
        if ser:
            if ser in seen:
                bad(s, "serialNumber", f"listed twice (also {seen[ser]})")
            else:
                seen[ser] = "direct" if s.get("_direct") else "Active IQ"
    return out
