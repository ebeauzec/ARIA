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
    for v in out.values():
        v["chains"].sort(key=lambda x: x["channel"])
    return out
