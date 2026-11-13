"""direct_cabling.py - shelf cabling read from a cluster's own REST API (used by direct_extra.normalise_ontap).

GET /api/storage/shelves lists, for every shelf, its ports: the port's own WWN, the connector state, the cable length and what sits at the other end of the cable
(remote.wwn, remote.phy, remote.port, remote.device). GET /api/storage/ports lists the controller's own SAS and FC ports with their WWN and state. Matching a shelf
port's remote WWN to a controller port's WWN gives the shelf cabled to that controller port; matching it to another shelf port's WWN gives the next shelf in the
daisy chain. Nothing is inferred: a port with no remote WWN ends its chain. Field names are from docs.netapp.com/us-en/ontap-restapi (storage/shelves, storage/ports);
not yet run against a real cluster.

The result per node is the same shape asup_cabling.parse returns ("source": "ontap"), so the Cabling section of the Action Planner (app.js _cabAnalyse) reads both.
"""
import re


def _wwn(v):
    return re.sub(r"[^0-9a-f]", "", str(v or "").lower())


def _g(d, path):
    for k in path.split("."):
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def _list(x):
    return [i for i in x if isinstance(i, dict)] if isinstance(x, list) else []


def build_mcc(links, groups):
    """MetroCluster interconnects (GET /api/cluster/metrocluster/interconnects) and DR groups -> {node: {"links": [...], "pairs": [...]}}.
    One link per interconnect adapter: its type, whom it reaches (ha, dr or aux partner), state, addresses and mirroring. Nothing about the inter-site
    switches or ISLs is reported by this API, so none is drawn."""
    out = {}
    for l in _list(links):
        n = _g(l, "node.name")
        if not n:
            continue
        addr = [str(i.get("address")) for i in _list(l.get("interfaces")) if i.get("address")]
        out.setdefault(n, {"links": [], "pairs": []})["links"].append({
            "adapter": str(l.get("adapter") or ""), "type": str(l.get("type") or ""), "partner": str(l.get("partner_type") or ""), "state": str(l.get("state") or ""),
            "addr": addr, "mirror": _g(l, "mirror.enabled"), "mirrorState": str(_g(l, "mirror.state") or ""), "multipath": str(l.get("multipath_policy") or ""), "vlan": l.get("vlan_id")})
    for gr in _list(groups):
        pc = _g(gr, "partner_cluster.name") or ""
        for pr in _list(gr.get("dr_pairs")):
            n, pn = _g(pr, "node.name"), _g(pr, "partner.name")
            if n and pn:
                out.setdefault(n, {"links": [], "pairs": []})["pairs"].append({"partner": pn, "cluster": pc, "group": gr.get("id")})
    return out


def build(shelves, ports, mcc_links=None, mcc_groups=None):
    """shelves: records of /api/storage/shelves with ports; ports: records of /api/storage/ports. Returns {node: cabling dict} or {}."""
    mcc = build_mcc(mcc_links, mcc_groups)
    out = _build(shelves, ports)
    for n, m in mcc.items():
        out.setdefault(n, {"source": "ontap"})["mcc"] = m
    return out


def _build(shelves, ports):
    shelves, ports = _list(shelves), _list(ports)
    idx, flat = {}, []                     # port WWN -> shelf port; every external shelf port
    for s in shelves:
        for p in _list(s.get("ports")):
            e = {"shelf": str(s.get("name") or ""), "serial": str(s.get("serial_number") or ""), "model": str(s.get("model") or ""), "id": p.get("id"),
                 "mod": str(p.get("module_id") or ""), "internal": bool(p.get("internal")), "state": str(p.get("state") or "").lower(),
                 "wwn": _wwn(p.get("wwn")), "remote": _wwn(_g(p, "remote.wwn")), "rphy": _g(p, "remote.phy"), "len": str(_g(p, "cable.length") or ""),
                 "tech": str(_g(p, "cable.identifier") or "")}
            flat.append(e)
            if e["wwn"]:
                idx.setdefault(e["wwn"], e)
    ext = [e for e in flat if not e["internal"]]
    if not ext:
        return {}
    ctrl = {}
    for c in ports:
        w = _wwn(c.get("wwn"))
        if w and _g(c, "node.name"):
            ctrl[w] = {"node": _g(c, "node.name"), "name": str(c.get("name") or ""), "state": str(c.get("state") or "").lower()}
    shelf_ports = [{"shelf": e["shelf"], "id": e["id"], "mod": e["mod"], "internal": False, "conn": e["state"] == "connected", "err": e["state"] == "error",
                    "wwn": e["wwn"], "remote": e["remote"], "rphy": str(e["rphy"] if e["rphy"] is not None else ""), "tech": e["tech"], "len": e["len"], "vendor": "", "swaps": ""} for e in ext]
    out = {}
    for w, c in ctrl.items():
        tops = [e for e in ext if e["remote"] == w]
        for t, top in enumerate(tops):
            levels, seen, cur = [], set(), top
            while cur and (cur["shelf"], cur["mod"]) not in seen:
                seen.add((cur["shelf"], cur["mod"]))
                lv = {"level": len(levels) + 1, "shelf": cur["shelf"], "serial": cur["serial"], "product": cur["model"], "slot": cur["mod"], "wwn": cur["wwn"], "next": None}
                levels.append(lv)
                nxt = None
                for e in ext:
                    if e is cur or (e["shelf"], e["mod"]) != (cur["shelf"], cur["mod"]) or not e["remote"]:
                        continue
                    far = idx.get(e["remote"])
                    if far and not far["internal"] and (far["shelf"], far["mod"]) not in seen:
                        lv["next"] = {"conn": e["state"] == "connected", "tech": e["tech"], "len": e["len"], "err": e["state"] == "error"}
                        nxt = far
                        break
                cur = nxt
            st = {"online": "UP", "": ""}.get(c["state"], c["state"].upper())
            out.setdefault(c["node"], {"source": "ontap", "chains": [], "shelfPorts": shelf_ports})["chains"].append(
                {"channel": c["name"] + (("/" + str(t + 1)) if len(tops) > 1 else ""), "state": st, "levels": levels, "phy": []})
    has_internal = any(e["internal"] for e in flat)      # a platform with internal storage: NetApp's rules allow single-path cabling from port 0b
    for v in out.values():
        v["chains"].sort(key=lambda x: x["channel"])
        v["internalStorage"] = has_internal
    return out


def findings(cab, nodes):
    """Cabling findings for a system read directly (no Active IQ), judged by NetApp's documented SAS cabling rules and across each HA pair, never one node alone.
    cab: {node: cabling dict from build()}; nodes: the node rows (name, partners). Returns finding dicts shaped like direct_ontap_analysis findings, plus evidence["refs"]
    (shelves) the views use to mark what is flagged. Rules (docs.netapp.com, "SAS cabling rules and concepts"): an HA pair is cabled multipath HA, each controller reaching a
    stack through both modules (IOM A and IOM B), so a shelf is a single path only when the PAIR together reaches it through one module; a platform with internal storage may be
    cabled single-path from port 0b, controller 1 to module A and controller 2 to module B. Without the partner's cabling nothing is asserted."""
    out = []
    if not isinstance(cab, dict) or not cab:
        return out
    partner = {n.get("name"): ((n.get("partners") or [None])[0]) for n in _list(nodes) if n.get("name")}
    reach = {}
    for node, c in cab.items():
        r = reach.setdefault(node, {})
        for ch in (c.get("chains") or []):
            for lv in (ch.get("levels") or []):
                r.setdefault(str(lv.get("shelf")), set()).add(str(lv.get("slot")).upper())

    def add(fid, sev, title, detail, cmd, refs, nodes_):
        out.append({"id": fid, "severity": sev, "title": title, "detail": detail, "command": cmd, "evidence": {"refs": {"shelves": sorted(set(refs))}, "nodes": sorted(set(x for x in nodes_ if x))}})

    single, nonmp, sn, nn, done = [], [], [], [], set()
    for node, shelves in sorted(reach.items()):
        p = partner.get(node)
        key = tuple(sorted([node, p or ""]))
        if key in done:
            continue
        done.add(key)
        pr = reach.get(p) if p else None
        internal = bool((cab.get(node) or {}).get("internalStorage"))
        if p and pr is None:
            continue                                   # the partner's cabling was not read: cannot be confirmed, nothing asserted
        for sh in sorted(set(shelves) | set((pr or {}).keys())):
            mn, mp = shelves.get(sh, set()), (pr or {}).get(sh, set())
            both = mn | mp
            if not both:
                continue
            if not p:
                # not clustered / no HA partner: a single controller is cabled multipath; the documented exception is a platform with internal storage (FAS2600 series)
                if len(mn) == 1 and not internal:
                    single.append("%s (module %s)" % (sh, sorted(mn)[0]))
                    sn.append(node)
            elif len(both) == 1:
                # an HA pair: on a platform with internal storage the two controllers must use DIFFERENT modules (controller 1 module A, controller 2 module B); the same one is a cross-connect
                single.append("%s (module %s)" % (sh, sorted(both)[0]))
                sn += [node, p]
            elif p and not internal and len(mn) == 1 and len(mp) == 1:
                nonmp.append(sh)
                nn += [node, p]
    if single:
        add("cab-single-path", "high", "Shelf is reached through one path only",
            "The shelf is reached through one module only by the controllers that serve it: %s. NetApp's SAS cabling rules require multipath HA, each controller reaching a stack through both modules (IOM A and IOM B)." % ", ".join(single[:8]),
            "storage shelf show; storage disk show -fields primary-port,secondary-port", [x.split(" ")[0] for x in single], sn)
    if nonmp:
        add("cab-not-multipath-ha", "low", "Shelf cabling is not multipath HA",
            "Each controller of the HA pair reaches shelf %s through one module only, the partner through the other (single-path HA), so the shelf is reachable but a module failure during a takeover would cut it off. NetApp's SAS cabling rules call for multipath HA." % ", ".join(sorted(set(nonmp))[:8]),
            "storage shelf show", nonmp, nn)
    bad, bn, badrefs = [], [], []
    for node, c in sorted(cab.items()):
        for ch in (c.get("chains") or []):
            if ch.get("state") and ch["state"] not in ("UP", "ONLINE"):
                bad.append("%s: storage port %s is %s" % (node, ch.get("channel"), str(ch["state"]).lower()))
                bn.append(node)
            lv = ch.get("levels") or []
            for i, l in enumerate(lv[:-1]):
                nx = l.get("next")
                if nx and (not nx.get("conn") or nx.get("err")):
                    bad.append("%s: the cable between shelf %s and shelf %s reports %s" % (node, l.get("shelf"), lv[i + 1].get("shelf"), "an error" if nx.get("err") else "disconnected"))
                    bn.append(node)
                    badrefs += [str(l.get("shelf")), str(lv[i + 1].get("shelf"))]
    if bad:
        add("cab-sas-cable", "high", "Incorrect SAS cabling", "; ".join(bad[:6]) + ".", "storage shelf port show", badrefs, bn)
    down, nomir, onel, dn, mn_ = [], [], [], [], []
    for node, c in sorted(cab.items()):
        links = ((c.get("mcc") or {}).get("links")) or []
        for l in links:
            if l.get("state") and not re.match(r"^(up|online|normal|ok|connected|true)$", str(l["state"]), re.I):
                down.append("%s %s (%s)" % (node, l.get("adapter") or "?", l["state"]))
                dn.append(node)
            if l.get("mirror") is False:
                nomir.append("%s %s" % (node, l.get("adapter") or "?"))
                mn_.append(node)
        by = {}
        for l in links:
            by.setdefault(str(l.get("partner") or "?"), []).append(l)
        for k, v in by.items():
            if len(v) == 1 and k.lower() != "ha":
                onel.append("%s to the %s partner" % (node, k))
                dn.append(node)
    if down:
        add("cab-mcc-link", "high", "MetroCluster interconnect link is not up", "Links not up: %s." % ", ".join(down[:6]), "metrocluster interconnect show", [], dn)
    if nomir:
        add("cab-mcc-mirror", "high", "MetroCluster NVRAM mirroring is not enabled on an interconnect link", "Links without mirroring: %s." % ", ".join(nomir[:6]), "metrocluster interconnect mirror show", [], mn_)
    if onel:
        add("cab-mcc-single", "medium", "MetroCluster interconnect has a single adapter to a partner", "Only one interconnect adapter reaches: %s, so that path has no redundancy." % ", ".join(onel[:6]), "metrocluster interconnect show", [], dn)
    return out
