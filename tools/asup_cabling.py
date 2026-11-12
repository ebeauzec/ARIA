"""asup_cabling.py - cabling facts from the files of an AutoSupport bundle (used by asup_parser.parse_bundle).

Active IQ's schema reports which controller adapter and shelf module each drive uses, but not which shelf is cabled to which. An AutoSupport bundle does:
  SAS-EXPANDER-MAP.txt     per controller SAS channel (0a, 0b ...) the shelf modules in the order they are daisy-chained (level 1 is next to the controller), with
                           the module's WWN, serial number, product and slot (A or B)
  storage-shelf-port.xml   every shelf module port: connector and cable state, cable vendor, technology and length, the module's own WWN and the WWN at the
                           other end of the cable (remote-wwn, remote-phy)
  SAS-ADAPTER-STATE.txt    per controller SAS channel: link state, phy speeds and the error counters of each phy
  sas-port-info.xml        per controller SAS port: state, firmware, QSFP vendor and type, phy states, number of devices behind it
  device-discovery.xml     CDP / LLDP neighbours of the network ports: the switch or node and its port
Nothing here is inferred: a field that is not in the bundle is left out. The result is system["cabling"] with "source": "asup", read by the Cabling section
of the Action Planner (app.js _cabAnalyse).
"""
import re
import xml.etree.ElementTree as ET

STEMS = {
    "map": ("sas-expander-map",),
    "shelfport": ("storage-shelf-port",),
    "adapter": ("sas-adapter-state",),
    "sasport": ("sas-port-info",),
    "disc": ("device-discovery",),
    "shelftxt": ("storage-shelf",),
}


def _rows(raw):
    """The <ROW> elements of an AutoSupport table as {tag: text or [list items]}."""
    if not raw:
        return []
    t = raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else raw
    t = re.sub(r"<!DOCTYPE.*?\]>", "", t, flags=re.S)
    try:
        root = ET.fromstring(t.encode("utf-8"))
    except ET.ParseError:
        return []
    out = []
    for r in root.iter():
        if r.tag.split("}")[-1] != "ROW":
            continue
        d = {}
        for c in r:
            tag = c.tag.split("}")[-1]
            lis = [(li.text or "").strip() for li in c.iter() if li.tag.split("}")[-1] == "li"]
            d[tag] = lis if lis else (c.text or "").strip()
        out.append(d)
    return out


def _wwn(v):
    return re.sub(r"[^0-9a-f]", "", str(v or "").lower())


def parse_expander_map(raw):
    """[{channel, levels:[{level, wwn, serial, product, slot}]}]; the internal drawer expanders ("Level 1.1") are left out."""
    t = raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else (raw or "")
    chans, cur = [], None
    for line in t.splitlines():
        m = re.match(r"\s*Expanders on channel\s+(\S+?):", line)
        if m:
            cur = {"channel": m.group(1), "levels": []}
            chans.append(cur)
            continue
        m = re.match(r"\s*Level\s+(\d+):\s*WWN\s+([0-9a-fA-F]+),\s*ID\s+\d+,\s*Serial Number\s+'([^']*)',\s*Product\s+'([^']*)',\s*Rev\s+'[^']*',\s*Slot\s+(\w+)", line)
        if m and cur is not None:
            cur["levels"].append({"level": int(m.group(1)), "wwn": _wwn(m.group(2)), "serial": m.group(3).strip(), "product": m.group(4).strip(), "slot": m.group(5)})
    return [c for c in chans if c["levels"]]


def parse_adapter_state(raw):
    """{channel: {state, phys:[{phy, gbps, invalid, disparity, lost, reset}]}} from SAS-ADAPTER-STATE.txt."""
    t = raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else (raw or "")
    out, cur = {}, None
    for line in t.splitlines():
        m = re.match(r"\s*State for adapter channel\s+(\S+):\s*(\w+)", line)
        if m:
            cur = out[m.group(1)] = {"state": m.group(2), "phys": []}
            continue
        m = re.match(r"\s*(\d+)\s+([\d.]+)\s*Gb/s\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", line)
        if m and cur is not None:
            cur["phys"].append({"phy": int(m.group(1)), "gbps": float(m.group(2)), "invalid": int(m.group(3)), "disparity": int(m.group(4)), "lost": int(m.group(5)), "reset": int(m.group(6))})
    return out


def parse_shelf_blocks(raw):
    """{serial: shelf id} from the "Shelf id: / Shelf S/N:" text blocks of STORAGE-SHELF.txt (older bundles have no storage-shelf-port.xml)."""
    t = raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else (raw or "")
    out, cur = {}, {}
    for line in t.splitlines():
        m = re.match(r"\s*Shelf id:\s*(\S+)", line)
        if m:
            cur = {"id": m.group(1)}
            continue
        m = re.match(r"\s*Shelf S/N:\s*(\S+)", line)
        if m and cur.get("id") is not None:
            out.setdefault(m.group(1), cur["id"])
    return out


def parse(read):
    """read(stem) -> bytes or None. Returns the cabling dict, or None when the bundle has none of the files."""
    raw = {k: next((read(s) for s in v if read(s) is not None), None) for k, v in STEMS.items()}
    if not any(raw.values()):
        return None
    out = {"source": "asup"}
    chans = parse_expander_map(raw["map"]) if raw["map"] else []
    sp = _rows(raw["shelfport"])
    by_wwn = {}      # module expander WWN -> {shelf, module}
    ports = []
    for r in sp:
        w = _wwn(r.get("wwn"))
        if w:
            by_wwn.setdefault(w, {"shelf": r.get("shelf-name"), "module": r.get("module-id")})
        ports.append({"shelf": r.get("shelf-name"), "id": r.get("id"), "mod": r.get("module-id"), "internal": str(r.get("is-internal")).lower() == "true",
                      "conn": str(r.get("connector-state")).lower() == "connected", "err": str(r.get("is-error")).lower() == "true",
                      "wwn": _wwn(r.get("wwn")), "remote": _wwn(r.get("remote-wwn")), "rphy": r.get("remote-phy") or "",
                      "tech": r.get("cable-technology") or "", "len": r.get("cable-length") or "", "vendor": r.get("cable-vendor") or "", "swaps": r.get("swap-count") or ""})
    adapters = parse_adapter_state(raw["adapter"]) if raw["adapter"] else {}
    ids = parse_shelf_blocks(raw["shelftxt"]) if raw["shelftxt"] else {}
    chains = []
    for c in chans:
        lv = []
        for l in c["levels"]:
            if "." in str(l["level"]):
                continue
            ref = by_wwn.get(l["wwn"]) or {}
            lv.append({"level": l["level"], "shelf": ref.get("shelf") or ids.get(l["serial"]) or "", "serial": l["serial"], "product": l["product"], "slot": l["slot"], "wwn": l["wwn"]})
        # the cable between level k and k+1: a connected, external port of level k whose remote WWN is the module at level k+1
        for i, l in enumerate(lv):
            nxt = lv[i + 1] if i + 1 < len(lv) else None
            l["next"] = None
            if nxt:
                for p in ports:
                    if not p["internal"] and p["wwn"] == l["wwn"] and p["remote"] == nxt["wwn"]:
                        l["next"] = {"conn": p["conn"], "tech": p["tech"], "len": p["len"], "err": p["err"]}
                        break
        ad = adapters.get(c["channel"]) or {}
        chains.append({"channel": c["channel"], "state": ad.get("state") or "", "levels": lv,
                       "phy": [p for p in (ad.get("phys") or [])]})
    if chains:
        out["chains"] = chains
    if ports:
        out["shelfPorts"] = [p for p in ports if not p["internal"]]
    sasp = []
    for r in _rows(raw["sasport"]):
        sasp.append({"n": r.get("port-name"), "slot": r.get("slot-number"), "st": r.get("port-state"), "fw": r.get("firmware-rev"), "qsfp": r.get("qsfp-type") or "",
                     "vendor": r.get("qsfp-vendor") or "", "devices": len(r.get("device-list") or []), "phys": len(r.get("phy-state") or [])})
    if sasp:
        out["sasPorts"] = sasp
    nb = []
    for r in _rows(raw["disc"]):
        if r.get("port") and r.get("discovered-device"):
            nb.append({"node": r.get("node"), "port": r.get("port"), "proto": r.get("protocol"), "device": r.get("discovered-device"), "remote": r.get("interface"),
                       "ip": (r.get("device-ip") or [""])[0] if isinstance(r.get("device-ip"), list) else r.get("device-ip"), "platform": r.get("platform"),
                       "caps": r.get("capabilities") if isinstance(r.get("capabilities"), list) else []})
    if nb:
        out["neighbors"] = nb
    return out if len(out) > 1 else None
