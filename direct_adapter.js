/* AutoTAM direct-only mode: when Active IQ gives no systems (no connection, no account), the systems that were read directly are turned into the same kind of
 * record, so the overview, every tab, the documents and the decks run on direct data alone.
 *
 * Additive: Active IQ's records are never replaced; a direct record is added only for a system Active IQ does not list (nothing at all is dropped or added while no direct system is read).
 * The records are marked _direct and _source 'direct' (the Active IQ code treats those as real data and does not invent placeholder values), are never saved with the
 * Active IQ cache, and are rebuilt from the direct reads (window.DirectFleet) whenever those change. Figures a direct read cannot give (support contract of a NetApp
 * system, peer comparison, Active IQ's own risk catalogue) stay empty ("N/A"); nothing is estimated in their place.
 */
(function () {
  'use strict';
  const DA = window.DirectAdapter = { lastSig: '' };
  const rel = v => (String(v || '').match(/\d+(?:\.\d+)+(?:P\d+)?/) || [''])[0];
  const SEV = { critical: 'critical', high: 'high', medium: 'medium', warning: 'medium', low: 'low', info: 'low' };

  // Cluster switches and FC-to-SAS bridges read directly from the cluster's own REST API (tools/direct_extra.py) in the same shape
  // app.js's switch/bridge inventory (_dfSwitchInventory, _dfBridgeInventory) already expects from Active IQ's cluster.switches /
  // cluster.bridges -- mapped here rather than changing those readers, so one inventory UI serves both data sources.
  function mapDirectSwitches(list) {
    return (list || []).map(s => ({
      deviceName: s.name || '', model: s.model || '', type: s.network || s.role || '', firmware: s.version || '', rcfVersion: s.rcf_version || '',
      ipAddress: s.ip || '', isMonitored: !!s.monitored, isDiscovered: !!s.discovered, snmpVersion: s.snmp_version || '', serialNumber: s.serial || ''
    }));
  }
  function mapDirectBridges(list) {
    return (list || []).map(b => ({ name: b.name || '', vendor: b.vendor || '', model: b.model || '', serialNumber: b.serial || '', firmwareVersion: b.firmware || '', ipAddress: b.ip || '' }));
  }

  function category(f) {
    const t = String((f.id || '') + ' ' + (f.title || '')).toLowerCase();
    if (/snmp|ssh|admin|token|nfs|export|tls|cert|kmip|encrypt|cve|advisory|remote|password|ldap|smb/.test(t)) return 'Security';
    if (/capacity|space|full|runway|threshold/.test(t)) return 'Capacity';
    if (/disk|drive|controller|shelf|hardware|fan|psu|power|battery|node|failover|path/.test(t)) return 'Hardware';
    if (/release|eol|end-of|software|upgrade|firmware|version|behind/.test(t)) return 'Software';
    if (/replica|snapmirror|snapshot|protection|lag|backup/.test(t)) return 'Data protection';
    return 'Configuration';
  }
  function risksOf(m, entry) {
    return (m.findings || []).map((f, i) => ({
      id: 'direct-' + (f.id || i), severity: SEV[String(f.severity || 'info').toLowerCase()] || 'low', category: category(f),
      description: String(f.title || f.id || 'Finding').replace(/\s+/g, ' ') + (/^cab-/.test(String(f.id)) ? '' : (f.detail ? ': ' + String(f.detail).replace(/\s+/g, ' ') : '')),
      refs: (f.evidence && f.evidence.refs) || undefined,
      recommendation: f.command ? 'Check on the system with: ' + f.command : 'Review on the system.',
      riskDetail: f.detail || '', firstSeen: (entry.collected_at || '').slice(0, 10), lastSeen: (entry.collected_at || '').slice(0, 10)
    }));
  }
  function monthly(series) {
    const by = new Map();
    (series || []).forEach(d => { if (d.used_tb != null && d.capacity_tb && d.day) by.set(String(d.day).slice(0, 7), { month: String(d.day).slice(0, 7), usedTB: d.used_tb, rawTB: d.capacity_tb }); });
    return [...by.values()].sort((a, b) => a.month < b.month ? -1 : 1).slice(-12);
  }
  // Fields that Active IQ's record carries and that the system's own API can give: filled from the read, left out when the read did not have them.
  const KB_TB = 1024 * 1024 * 1024;
  const kb = tb => (typeof tb === 'number' ? Math.round(tb * KB_TB) : undefined);
  function weightedRatio(aggs) {
    let n = 0, d = 0;
    (aggs || []).forEach(a => { if (a.efficiency_ratio > 0 && a.used_tb > 0) { n += a.efficiency_ratio * a.used_tb; d += a.used_tb; } });
    return d ? Math.round(n / d * 100) / 100 : undefined;
  }
  function stripUndef(o) { Object.keys(o).forEach(k => { if (o[k] === undefined) delete o[k]; }); return o; }
  // Reference data shipped with the tool (data/firmware_baselines.json, data/eoa_database.json): used where Active IQ would give the recommended release or the hardware dates.
  const fwBase = () => (typeof state !== 'undefined' && state.firmwareBaselines) || {};
  const keyed = (model, table) => {
    const m = String(model || '').toUpperCase(), esc = x => x.replace(/[^A-Z0-9]/g, c => '\\' + c);
    return Object.keys(table || {}).filter(k => !k.startsWith('_') && new RegExp('(^|[^A-Z0-9])' + esc(k.toUpperCase()) + '([^0-9]|$)').test(m)).sort((a, b) => b.length - a.length)[0];
  };
  function spRecommended(model) { const t = (fwBase().spBmc || {}).byModel || {}, k = keyed(model, t); return k ? t[k] : ''; }
  function eolDates(model) {
    let t = {};
    try { t = (typeof _getEoaDates === 'function') ? _getEoaDates() : {}; } catch (e) { t = {}; }
    const k = keyed(model, t); if (!k) return undefined;
    const eom = ym => { const full = String(ym || '').match(/^\d{4}-\d{2}-\d{2}/); if (full) return full[0]; const m = String(ym || '').match(/^(\d{4})-(\d{2})$/); return m ? new Date(Date.UTC(+m[1], +m[2], 0)).toISOString().slice(0, 10) : ''; };
    return { eoa: eom(t[k].eoaDate), eos: eom(t[k].eosDate), replacement: t[k].replacement || '', source: t[k].learned ? 'dates reported by Active IQ for this model' : 'reference table' };
  }
  // BIOS: no ONTAP API reports it. It is flashed from the system firmware bundled in the ONTAP image during an upgrade, so it is taken to match the installed release
  // (an assumption, stated on the record): it is current when the release is the newest on its line, behind when a newer release of that line exists.
  // Release lifecycle from NetApp's published reference (the same table the support-boundary rule in app.js uses): the end of limited support of the release line, and the newest
  // release on the system's own line (never another line). Active IQ's own values stay when it lists the system (see FILL).
  function limitedEndOf(version) {
    const m = String(version || '').match(/(?:^|\s)9\.(\d+)/); if (!m || typeof ONTAP_LIMITED_END === 'undefined') return undefined;
    return ONTAP_LIMITED_END[+m[1]] || undefined;
  }
  function lineLatestOf(version) {
    const cur = rel(version), line = (cur.match(/^\d+\.\d+/) || [''])[0] + '.1';
    return cur ? (((fwBase().ontap || {}).latestByBranch || {})[line] || undefined) : undefined;
  }
  function biosOf(version) {
    const cur = rel(version);
    if (!cur) return undefined;
    const ob = fwBase().ontap || {}, line = (cur.match(/^\d+\.\d+/) || [''])[0] + '.1';
    const rec = (ob.latestByBranch || {})[line] || ob.latestGA || '';
    const tag = ' (bundled with ONTAP)';
    return { type: 'BIOS', basis: 'ONTAP image', currentVersion: cur + tag, recommendedVersion: rec ? rel(rec) + tag : '' };
  }
  // shelf model dates Active IQ reported at an earlier harvest on this machine (data/model_lifecycle.json through /api/eoa-database)
  function shelfDatesOf(model) {
    const t = (typeof state !== 'undefined' && state.eoa_database && state.eoa_database.shelfDates) || {}, d = t[String(model || '').toUpperCase()];
    return d ? { endOfAvailability: d.eoa || undefined, endOfHwSupport: d.eos || undefined } : {};
  }
  function shelvesOf(list, drives) {
    return (list || []).map(sh => ({ name: sh.name, hardwareModel: Object.assign({ name: sh.model || '' }, shelfDatesOf(sh.model)), moduleHardwareModel: { name: String(sh.module_type || '').toUpperCase() },
      drives: { drives: [].concat.apply([], (drives || []).filter(d => d.shelf === sh.name).map(d => Array.from({ length: d.drives }, () => ({ hardwareModel: { name: d.model }, firmwareRevision: d.firmware })))) } }));
  }
  // Adapters per node from the FC ports the cluster lists (name "1a" = slot 1, port a): slot, type, port count and port state. Part number, serial and firmware are not in the REST port list, so they stay empty.
  function adaptersOf(rows, node) {
    const by = {};
    (rows || []).filter(r => r && r.node === node && r.name).forEach(r => { const slot = String(r.name).replace(/[a-z]+$/i, '') || String(r.name); const a = by[slot] = by[slot] || { slot: slot, name: r.description || 'Fibre Channel adapter', type: 'FC', pn: null, serial: null, fw: null, ports: 0, fc: [] }; a.ports++; a.fc.push({ state: upper(r.state) }); });
    const out = Object.keys(by).sort().map(k => by[k]);
    return out.length ? out : undefined;
  }
  // Automatic update settings in the shape Active IQ gives them (storageFirmware, spbmc, systemFile), from the cluster's own configuration rows. The category text is matched by its public meaning
  // (storage firmware = disk and shelf, SP/BMC firmware, system files); the action is passed through as the cluster states it. A category that matches none of these is not reported.
  function autoUpdateOf(au) {
    if (!au || !Array.isArray(au.categories)) return undefined;
    const out = {};
    au.categories.forEach(c => { const k = String(c.category || '').toLowerCase(), v = c.action == null ? undefined : String(c.action).toLowerCase(); if (v === undefined) return;
      if (/disk|shelf|storage|^fw|firmware/.test(k) && !/sp|bmc/.test(k)) out.storageFirmware = v; else if (/sp|bmc/.test(k)) out.spbmc = v; else if (/sys|file|dqp|qual/.test(k)) out.systemFile = v; });
    return Object.keys(out).length ? out : undefined;
  }
  function shelfSummary(list) {
    const by = {};
    (list || []).forEach(sh => { const k = String(sh.module_type || '').toUpperCase(); if (!k) return; const g = by[k] = by[k] || { shelfModuleName: k, shelfModuleCount: 0, fws: {} }; g.shelfModuleCount += sh.modules || 1; (sh.firmware || []).forEach(v => { g.fws[v] = (g.fws[v] || 0) + 1; }); });
    return Object.values(by).map(g => { const v = Object.entries(g.fws).sort((a, b) => b[1] - a[1])[0]; return { shelfModuleName: g.shelfModuleName, shelfModuleCount: g.shelfModuleCount, firmware: { currentVersion: v ? v[0] : '', recommendedVersion: '' } }; });
  }
  function driveBaselines(rows) {
    const t = (fwBase().diskFirmware || {}).byModel || {}, out = {};
    (rows || []).forEach(r => { if (t[r.model]) out[r.model] = t[r.model]; });
    return Object.keys(out).length ? out : undefined;
  }
  // ── Inventory the cluster reports about itself (tools/direct_ontap_inventory.py), in the shapes Active IQ gives the same things, so the network, SVM,
  // licence, aggregate and system-type views and every report that reads them serve both sources. Values are what the cluster says; the few mappings
  // (system type from the product name, port role from the interfaces configured on the port) are named where they are made.
  const upper = v => String(v == null ? '' : v).toUpperCase();
  // The system type Active IQ prints, from the product family in NetApp's model name (AFF, ASA, AFX are named so; FAS is a "Filer"); a cloud model is Cloud ONTAP.
  function systemTypeOf(model, id) {
    const m = upper(model);
    if ((id && id.disaggregated) || /^AFX/.test(m)) return 'AFX';
    if (/^ASA/.test(m) || (id && id.san_optimized)) return 'ASA';
    if (/^AFF/.test(m) || /^C\d{2,3}/.test(m)) return 'AFF';
    if (/CLOUD|ONTAP-SELECT|SELECT/.test(m)) return 'CloudONTAP';
    return /^FAS/.test(m) ? 'Filer' : '';
  }
  // The documented values of a node's storage_configuration (mixed_path, single_path, multi_path, tri_path, quad_path and the same with _ha, unknown, virtual).
  function storagePathOf(v) {
    const s = String(v || '').toLowerCase(); if (!s || s === 'unknown') return '';
    if (s === 'virtual') return 'Virtual';
    const m = s.match(/^(mixed|single|multi|tri|quad)_path(_ha)?$/); if (!m) return '';
    return m[1].charAt(0).toUpperCase() + m[1].slice(1) + '-Path' + (m[2] ? ' HA' : '');
  }
  const PORT_TYPE = { physical: 'PHYSICAL', vlan: 'VLAN', lag: 'IFGRP' };
  function networkPortsOf(inv, nodeName) {
    const ports = (inv.ports || []).filter(p => p.node === nodeName);
    if (!ports.length) return undefined;
    const lifs = (inv.lifs || []).filter(l => l.kind === 'ip' && (l.node === nodeName || l.home_node === nodeName));
    const pol = l => String(l.service_policy || '');
    const roleOf = p => {
      const on = lifs.filter(l => l.port === p.name || l.home_port === p.name);
      if (on.some(l => /cluster/.test(pol(l)) && !/intercluster/.test(pol(l))) || on.some(l => l.svm === 'Cluster')) return 'CLUSTER';
      if (on.some(l => /intercluster/.test(pol(l)))) return 'INTERCLUSTER';
      if (p.ipspace === 'Cluster') return 'CLUSTER';
      if (p.name === 'e0M') return 'NODE_MGMT';   // e0M is the node management port (docs.netapp.com, "Network port naming")
      const mg = on.filter(l => /management/.test(pol(l)));
      if (mg.length) return mg.some(l => String(l.name || '').indexOf(nodeName) !== 0) ? 'CLUSTER_MGMT' : 'NODE_MGMT';
      return on.length || p.broadcast_domain ? 'DATA' : '';
    };
    const owner = {};
    (inv.ports || []).filter(p => p.type === 'lag').forEach(g => (g.lag_members || []).forEach(m => { if (m[0] === nodeName) owner[m[1]] = g.name; }));
    return { totalCount: ports.length, networkPorts: ports.map(p => stripUndef({
      port: p.name, role: roleOf(p) || undefined, link: upper(p.state) === 'UP' ? 'UP' : (upper(p.state) || undefined), type: PORT_TYPE[String(p.type || '').toLowerCase()] || upper(p.type) || undefined,
      broadcastDomain: p.broadcast_domain || null, ipspaceName: p.ipspace || null, speedOperationalMbps: upper(p.state) === 'UP' && p.speed ? String(p.speed) : null,
      macAddress: p.mac || null, maxTransmissionUnitBytes: p.mtu != null ? p.mtu : null, interfaceGroupOwner: owner[p.name] || null })) };
  }
  function vserversOf(inv, nodes) {
    const svms = inv.svms || [], lifs = inv.lifs || [];
    if (!svms.length) return undefined;
    const serial = {}; (nodes || []).forEach(n => { serial[n.name] = n.serial || ''; });
    const ref = name => name ? { hostName: name, serialNumber: serial[name] || '' } : null;
    return svms.map(sv => ({ id: sv.id || '', name: sv.name, type: sv.type, subType: sv.subtype || 'default',
      logicalInterfaces: lifs.filter(l => l.svm === sv.name).map(l => ({
        name: l.name, ipAddress: l.address || null, worldWidePortName: l.wwpn || null,
        status: { administrative: l.enabled === false ? 'DOWN' : 'UP', operation: upper(l.state) === 'DOWN' ? 'DOWN' : 'UP' },
        serviceConfiguration: { servicePolicy: l.service_policy || null, dataProtocols: l.protocols || [] },
        failoverConfiguration: { homeNode: ref(l.home_node), homePort: l.home_port || '', currentNode: ref(l.node), currentPort: l.port || '', failoverPolicy: upper(l.failover) } })) }));
  }
  const LICENSE_NAMES = { nfs: 'NFS', cifs: 'CIFS', iscsi: 'iSCSI', fcp: 'FCP', snapmirror: 'SnapMirror', snaprestore: 'SnapRestore', flexclone: 'FlexClone', snaplock: 'SnapLock', ve: 'VE', tpm: 'TPM' };
  function licensesOf(inv, nodeName) {
    const rows = (inv.licenses || []).filter(l => l.package && (!l.owner || l.owner === nodeName || String(l.scope || '').toLowerCase() !== 'node'));
    if (!rows.length) return undefined;
    return rows.map(l => { const pk = LICENSE_NAMES[String(l.package).toLowerCase()] || l.package; return { licenseSerialNumber: l.serial || '', package: pk, type: l.evaluation ? 'demo' : 'license', description: pk + ' License', name: 'Key' }; });
  }
  function aggregateDetailOf(inv, aggs, nodeName) {
    const mine = (aggs || []).filter(a => a.node === nodeName), d = inv.aggregate_detail || {}, tiered = d.tiered || [];
    if (!mine.length) return undefined;
    const known = !!d.fabricpool_known, n = mine.filter(a => !tiered.includes(a.name)).length;
    const ratios = mine.map(a => (d.ratios || {})[a.name]).filter(r => r > 0);
    const off = Array.isArray(inv.efficiency_off) ? mine.filter(a => inv.efficiency_off.includes(a.name)).length : undefined;   // aggregates holding a data volume whose efficiency is disabled
    return stripUndef({ aggregateCount: mine.length, aggregatesWithoutFabricPool: known ? n : undefined, aggregatesWithSisDisabledVolumes: off,
      avgEfficiencyRatioWithoutSnapshot: ratios.length ? Math.round(ratios.reduce((x, y) => x + y, 0) / ratios.length * 100) / 100 : undefined });
  }
  // Storage efficiency as the cluster reports it per aggregate (bytes), in the fields Active IQ's record carries: logical and physical used space without snapshot savings (TiB),
  // the data reduction ratio without snapshots, and the space deduplication and compaction saved (KiB). The physical figure is the logical used space divided by the ratio the
  // cluster gives (the documented definition of that ratio); an aggregate that gives no ratio adds nothing to it.
  const TIB = 1024 ** 4;
  function efficiencyOf(inv) {
    const rows = (inv.efficiency || []).filter(r => r && typeof r === 'object');
    if (!rows.length) return {};
    const pos = v => (+v > 0 ? +v : 0), r2 = x => Math.round(x * 100) / 100;
    const both = rows.filter(r => pos(r.logical_nosnap) && pos(r.ratio_nosnap));
    const logNo = both.reduce((a, r) => a + pos(r.logical_nosnap), 0), physNo = both.reduce((a, r) => a + pos(r.logical_nosnap) / pos(r.ratio_nosnap), 0);
    const dedup = rows.reduce((a, r) => a + pos(r.dedup_saved), 0), comp = rows.reduce((a, r) => a + pos(r.compaction_saved), 0);
    return { logicalUsedNoSnapsTB: logNo ? r2(logNo / TIB) : undefined, physicalUsedNoSnapsTB: physNo ? r2(physNo / TIB) : undefined, dataReductionRatioSys: logNo && physNo ? r2(logNo / physNo) : undefined,
      dataReductionRatio: logNo && physNo ? r2(logNo / physNo) : undefined,
      dedupSavedKiB: dedup ? Math.round(dedup / 1024) : undefined, compactionSavedKiB: comp ? Math.round(comp / 1024) : undefined };
  }
  // Drives the cluster lists, one row per model and firmware revision, as Active IQ lists them. The recommended firmware is the shipped baseline for the model (a reference table),
  // left out for a model the table does not know, so a drive is never called behind without a published baseline.
  const DRIVE_KIND = t => /^ssd/i.test(t) ? 'Solid State Drive' : /^(vmdisk|lun)$/i.test(t) ? 'Virtual Disk' : t ? 'Hard Disk Drive' : '';
  function drivesOf(inv) {
    const base = (fwBase().diskFirmware || {}).byModel || {};
    const rows = (inv.drives || []).map(d => stripUndef({ model: d.model, type: DRIVE_KIND(d.type) || undefined, count: d.count, capGB: d.usable_bytes ? Math.round(d.usable_bytes / 1e9) : undefined,
      rpm: d.rpm || null, eos: null, fwCur: d.firmware || undefined, fwRec: base[d.model] || undefined }));
    return rows.length ? rows : undefined;
  }
  // Successful software upgrades from the cluster's own history.
  function upgradeHistoryOf(ex) {
    const rows = ((ex || {}).upgrade_history || []).filter(h => h && h.to && !/fail|cancel|abort/i.test(String(h.state || '')))
      .map(h => ({ from: rel(h.from) || h.from || '', to: rel(h.to) || h.to, date: String(h.end || h.start || '').slice(0, 10) }));
    return rows.length ? rows : undefined;
  }
  function platformExtrasOf(f, n) {
    const px = stripUndef({ drives: drivesOf(f.inventory || {}), upgradeHistory: upgradeHistoryOf(f.extra), adapters: n ? adaptersOf((f.analysis || {}).fc_ports, n.name) : undefined });
    return Object.keys(px).length ? px : undefined;
  }
  function inventoryExtras(f, n) {
    const inv = f.inventory || {}, id = f.identity || {}, hw = (inv.node_hw || {})[n.name] || {}, aggs = (f.capacity || {}).aggregates, d = inv.aggregate_detail || {};
    const mineTiered = d.fabricpool_known ? (aggs || []).filter(a => a.node === n.name && (d.tiered || []).includes(a.name)).length > 0 : undefined;
    const model = n.model || (id.models || [])[0];
    const st = systemTypeOf(model, id);
    return stripUndef({
      productType: 'FILER', operatingMode: 'Cluster-Mode', systemType: st || undefined,
      isAllFlashOptimized: st ? /^(AFF|ASA|AFX)$/.test(st) : undefined,
      storageConfiguration: storagePathOf(hw.storage_configuration) || undefined,
      networkPorts: networkPortsOf(inv, n.name), vservers: vserversOf(inv, f.nodes), licenses: licensesOf(inv, n.name),
      aggregateDetail: aggregateDetailOf(inv, aggs, n.name), isFabricPool: mineTiered });
  }
  // Each shelf summary carries the uid its drives report; the shelf list gives that shelf's serial number (the key Active IQ uses) and whether it is internal.
  function driveDetailOf(dd, shelves) {
    const byUid = {}; (shelves || []).forEach(s => { if (s && s.uid) byUid[String(s.uid)] = s; });
    return { shelves: (dd.shelves || []).map(x => { const sh = byUid[String(x.uid)] || {}; const o = Object.assign({}, x, { serial: sh.serial || sh.name || x.uid || undefined, internal: sh.internal == null ? undefined : !!sh.internal }); delete o.uid; return o; }) };
  }
  function ontapExtras(f, collected, n, first, nodeCount) {
    const h = f.health || {}, sm = f.summary || {}, prot = f.protection || {}, ex = f.extra || {}, cap = f.capacity || {};
    const read = Date.parse(collected || '') || Date.now();
    const asup = ex.autosupport_messages || {};
    const lc = eolDates(n.model);
    return stripUndef(Object.assign(inventoryExtras(f, n), efficiencyOf(f.inventory || {}), {
      osVersion: n.version || (f.identity || {}).os_version || undefined, softwareVersionFull: n.version || undefined,
      clusterCapacityUtilPct: cap.used_pct != null ? cap.used_pct : undefined, platformExtras: platformExtrasOf(f, n),
      clusterPerfTierUsedTB: first && cap.used_tb != null ? cap.used_tb : undefined, clusterOutsidePerfTierTB: first && cap.cloud_tier_tb ? cap.cloud_tier_tb : undefined,   // block_storage.used is the local (performance) tier; cloud_storage.used sits outside it: the same basis as Active IQ's usedPerformanceTierKiB
      lastRebootTime: n.uptime_days != null ? new Date(read - n.uptime_days * 86400000).toISOString() : undefined,
      isARPEnabled: sm.arp_enabled != null ? !!sm.arp_enabled : undefined,
      isHAConfigured: nodeCount > 1, nodeCount: nodeCount,
      snapMirrorCount: (prot.relationships || []).length,
      efficiencyRatio: weightedRatio(cap.aggregates), withSnapshotRatio: weightedRatio(cap.aggregates),
      asupStatus: h.autosupport_enabled == null ? undefined : (h.autosupport_enabled ? 'enabled' : 'disabled'), asupTransport: h.autosupport_transport || undefined,
      latestAsupDate: asup.last_sent || undefined,
      serviceProcessorIP: n.sp_ip || undefined,
      systemFirmware: n.sp_firmware ? { type: n.sp_type || 'SP', currentVersion: n.sp_firmware, recommendedVersion: spRecommended(n.model) || '', state: n.sp_state || '' } : undefined,
      motherboardFirmware: biosOf(n.version || (f.identity || {}).os_version),
      hwEndOfAvailability: lc ? lc.eoa || undefined : undefined, hwEndOfSupport: lc ? lc.eos || undefined : undefined, eosEarliest: lc ? lc.eos || undefined : undefined,
      swEndOfLimitedSupport: limitedEndOf(n.version || (f.identity || {}).os_version), recommendedOSVersion: lineLatestOf(n.version || (f.identity || {}).os_version),
      hwDatesSource: lc ? lc.source : undefined, hwReplacement: lc ? lc.replacement || undefined : undefined,
      autoUpdateEnabled: ex.auto_update ? ex.auto_update.enabled : undefined,
      autoUpdateSettings: autoUpdateOf(ex.auto_update),
      systemState: n.state ? String(n.state).toUpperCase() : undefined,
      shelves: first ? shelvesOf(ex.shelves, (f.analysis || {}).drive_by_shelf) : undefined,
      shelvesSummary: first ? shelfSummary(ex.shelves) : undefined,
      driveDetail: first && h.drive_detail ? driveDetailOf(h.drive_detail, ex.shelves) : undefined,
      cabling: ex.cabling && ex.cabling.byNode ? ex.cabling.byNode[n.name] : undefined,
      recommendedDriveFirmwares: first ? driveBaselines((f.analysis || {}).drive_firmware) : undefined,
      capacityUsedKB: first ? kb(cap.used_tb) : undefined, capacityAllocatedKB: first ? kb(cap.size_tb) : undefined,
      capacityAvailableKB: first && cap.size_tb != null && cap.used_tb != null ? kb(cap.size_tb - cap.used_tb) : undefined,
      directDetails: first ? { sp: n.sp_firmware ? { firmware: n.sp_firmware, state: n.sp_state } : null, autoUpdate: ex.auto_update || null, snmp: ex.snmp || null,
        securityConfig: ex.security_config || null, loginBanner: ex.login_banner || null, shelves: ex.shelves || [], ssh: ex.ssh || null, exportPolicies: ex.export_policies || null } : undefined
    }));
  }
  function statusOf(m) { return m.high ? 'critical' : m.medium ? 'warning' : 'normal'; }

  // An E-Series array as Active IQ files it (product type Filer, system type EFILER), with the capacity the array reports for its disk pools and the firmware it lists. Allocated is the space
  // the pools hold data in, free the rest of the pool, total the pool capacity: drives outside any pool are not read, so no unconfigured figure is given.
  // Controllers and drive trays from the array's own hardware inventory (SANtricity Web Services: controllers, batteries, drives), in the shape the hardware view reads.
  function eseriesHardwareOf(hw) {
    if (!hw || !(hw.controllers || []).length) return undefined;
    const gb = v => v == null ? undefined : v;
    return { controllers: hw.controllers.map(c => ({ name: c.name, status: c.status || 'Unknown', batteryStatus: c.battery || 'Unknown', cacheGB: gb(c.cache_gb), nvsram: c.nvsram || '' })),
      shelves: (hw.trays || []).map((t, i) => ({ id: i, name: 'Tray ' + t.id, model: '', disks: (t.drives || []).map(d => ({ bay: d.bay, type: d.type || '', size: d.size_bytes ? Math.round(d.size_bytes / 1e10) / 100 + 'TB' : '', status: d.status || 'Unknown' })) })) };
  }
  function eseriesExtras(f, collected) {
    const id = f.identity || {}, cap = f.capacity || {}, ex = f.extra || {}, ctrls = ex.controllers || [];
    const pools = (cap.pools || []).filter(x => x && +x.total_tb > 0), r2 = x => Math.round(x * 100) / 100;
    const total = pools.reduce((a, x) => a + (+x.total_tb || 0), 0), used = pools.reduce((a, x) => a + (+x.used_tb || 0), 0);
    const drives = (ex.drive_firmware || []).filter(x => x && x.firmware).map(x => ({ model: x.product, count: x.count, fwCur: x.firmware }));
    const px = stripUndef({ drives: drives.length ? drives : undefined, nvsram: ctrls[0] && ctrls[0].nvsram ? { cur: ctrls[0].nvsram } : undefined });
    return stripUndef({
      productType: 'FILER', systemType: 'EFILER', softwareVersionFull: id.os_version || undefined, systemState: id.status ? String(id.status).toUpperCase() : undefined,
      haConfigured: ctrls.length ? ctrls.length > 1 : undefined, isHAConfigured: ctrls.length ? ctrls.length > 1 : undefined,
      clusterCapacityUtilPct: cap.used_pct != null ? cap.used_pct : undefined,
      asupStatus: f.asup && f.asup.enabled != null ? (f.asup.enabled ? 'enabled' : 'disabled') : undefined,
      lastRebootTime: id.boot_time ? new Date(id.boot_time).toISOString() : undefined,
      eseriesHardware: eseriesHardwareOf(f.hardware),
      eseriesCapacity: total ? { totalTB: r2(total), allocatedTB: r2(used), freeTB: r2(Math.max(0, total - used)), unconfiguredTB: cap.unconfigured_tb != null ? cap.unconfigured_tb : null, usableTB: r2(total), updatedOn: collected || undefined } : undefined,
      platformExtras: Object.keys(px).length ? px : undefined
    });
  }
  // A StorageGRID grid as Active IQ files it (product type SWApp), with the capacity the grid reports and the nodes it lists.
  function storagegridExtras(f, collected) {
    const id = f.identity || {}, cap = f.capacity || {}, nodes = f.nodes || [], r2 = x => Math.round(x * 100) / 100;
    const admin = nodes.find(n => /admin/i.test(String(n.type || '')));
    const total = +cap.total_tb > 0 ? +cap.total_tb : undefined, used = cap.used_tb != null ? +cap.used_tb : undefined;
    return stripUndef({
      productType: 'SWApp', systemType: 'UNKNOWN', softwareVersionFull: id.os_version || undefined,
      haConfigured: nodes.length ? nodes.filter(n => /admin/i.test(String(n.type || ''))).length > 1 : undefined,
      clusterCapacityUtilPct: cap.used_pct != null ? cap.used_pct : undefined,
      storagegridCapacity: total ? { gridName: id.grid_name || id.name || undefined, installedNodeCount: id.nodes || nodes.length || undefined, totalTB: r2(total), usedDataTB: used != null ? r2(used) : undefined,
        remainingTB: used != null ? r2(Math.max(0, total - used)) : undefined, usedPct: cap.used_pct != null ? cap.used_pct : undefined, reportedOn: collected || undefined } : undefined,
      storagegridTopology: stripUndef({ gridName: id.grid_name || id.name || undefined, installedNodeCount: id.nodes || nodes.length || undefined, primaryAdminNodeName: admin ? admin.name : undefined })
    });
  }

  // One record per node for an ONTAP cluster, one per array or grid otherwise.
  function recordsFor(entry, m) {
    const f = entry.facts || {}, id = f.identity || {}, product = id.product || '';
    const cap = m.total, used = m.used;
    const common = {
      customerName: m.customer || 'Direct systems', siteName: m.site || '', status: statusOf(m), risks: risksOf(m, entry),
      clusterRawCapacityTB: cap, clusterUsableCapacityTB: cap, clusterPhysicalUsedTB: used, clusterMonthlyCapacity: monthly(m.series),
      _source: 'direct', _direct: true, directProduct: product, directKey: (m.customer || '') + '|' + m.name, directVia: m.via, directRead: entry.collected_at
    };
    if (product === 'ONTAP') {
      const nodes = (f.nodes && f.nodes.length) ? f.nodes : [{ name: m.name, serial: (id.serials || [])[0], model: (id.models || [])[0], version: id.os_version }];
      // Switches, bridges, MetroCluster and SyncMirror state are read directly from the cluster itself (tools/direct_ontap.py,
      // tools/direct_extra.py) and are genuinely richer than anything Active IQ reports for these -- but were never carried onto
      // the per-node record before 2026-11-09, so a direct-only customer got no switch inventory, no MetroCluster card and no
      // SyncMirror signal at all despite the collector already having the data.
      const prot = f.protection || {}, mcc = prot.metrocluster || null;
      const switches = mapDirectSwitches((f.extra || {}).switches);
      const bridges = mapDirectBridges((f.extra || {}).bridges);
      const drPairsByNode = {};
      (prot.dr_groups || []).forEach(grp => (grp.pairs || []).forEach(p => { if (p.node) drPairsByNode[p.node] = p.partner; }));
      return nodes.map((n, i) => Object.assign({}, common, {
        serialNumber: n.serial || (id.uuid || m.name) + '-' + i, systemName: n.name || m.name + '-' + (i + 1), clusterName: m.name, platformType: 'ONTAP', haPartner: (n.partners && n.partners[0]) ? { hostName: n.partners[0] } : null,
        model: n.model || (id.models || [])[0] || '', platform: n.model || (id.models || [])[0] || 'ONTAP', ontapVersion: rel(n.version || id.os_version), haConfigured: nodes.length > 1,
        volumeCount: (f.volumes || []).length || undefined, nodeSvmCount: undefined, dataSvmCount: (f.svms || []).length || undefined,
        switches: switches, bridges: bridges,
        isMetroCluster: !!mcc, mcDrClusterName: mcc ? (mcc.remote_cluster || '') : '',
        drPartner: (n.name && drPairsByNode[n.name]) ? { hostName: drPairsByNode[n.name] } : null,
        isSyncMirror: !!prot.sync_mirror, _syncMirrorReported: true
      }, ontapExtras(f, entry.collected_at, n, i === 0, nodes.length)));
    }
    if (product === 'E-Series') {
      return [Object.assign({}, common, { serialNumber: id.serial || m.name, systemName: m.name, clusterName: m.name, platformType: 'E-SERIES', model: id.model || '', platform: id.model || 'E-Series',
        ontapVersion: id.os_version || '', santricityVersion: id.os_version || '' }, eseriesExtras(f, entry.collected_at))];
    }
    if (product === 'StorageGRID') {
      return [Object.assign({}, common, { serialNumber: 'SG-' + m.name, systemName: m.name, clusterName: m.name, platformType: 'STORAGEGRID', model: 'StorageGRID', platform: 'StorageGRID',
        ontapVersion: id.os_version || '', sgVersion: id.os_version || '' }, storagegridExtras(f, entry.collected_at))];
    }
    // Pure Storage FlashArray and FlashBlade
    const sc = (f.extra || {}).support_contract;   // Pure1 support contract of the array (end date and days left), when the read returned one
    return [Object.assign({}, common, { serialNumber: id.id || m.name, systemName: m.name, clusterName: m.name, platformType: product.toUpperCase(), model: id.model || '', platform: id.model || product,
      contractEndDate: sc && sc.ends ? sc.ends : undefined, contractActive: sc && sc.days_left != null ? sc.days_left >= 0 : undefined,
      ontapVersion: id.os_version || '', osVersion: id.os_version || '', efficiencyRatio: (f.capacity || {}).data_reduction > 0 ? Math.round((f.capacity || {}).data_reduction * 100) / 100 : undefined,
      capacityUsedKB: kb(used), capacityAllocatedKB: kb(cap), directDetails: { support: (f.extra || {}).support || null, notify: (f.extra || {}).notify || null, keyManagement: (f.extra || {}).key_management || null, adminSettings: (f.extra || {}).admin_settings || null }, directPorts: (f.analysis && f.analysis.hw_ports) || undefined })];
  }

  function build() {
    const DD = window.DirectDocs, DF = window.DirectFleet;
    if (!DD || !DF || !DF.loaded) return [];
    const out = [];
    DF.forCustomers().forEach(entry => {
      try {
        const m = DD.metrics(entry);
        if (m.total == null && m.used == null && !(entry.facts && entry.facts.identity)) return;
        out.push.apply(out, recordsFor(entry, m));
      } catch (e) { /* one unreadable system never stops the rest */ }
    });
    return out;
  }

  // A system Active IQ lists keeps Active IQ's record. A direct read of the same system (same serial, or same customer and cluster) adds only what Active IQ leaves empty,
  // never replaces a value Active IQ gives, and says so: `_directFilled` names each field taken from the direct read. Findings the system itself shows (direct- rules) are added
  // next to Active IQ's, marked source 'direct', unless Active IQ already raises the same thing.
  const FILL = ['osVersion', 'lastRebootTime', 'isARPEnabled', 'snapMirrorCount', 'serviceProcessorIP', 'systemFirmware', 'autoUpdateEnabled', 'systemState', 'shelves', 'shelvesSummary', 'driveDetail',
    'cabling', 'switches', 'bridges', 'recommendedDriveFirmwares', 'drPartner', 'mcDrClusterName', 'latestAsupDate', 'asupStatus', 'asupTransport', 'hwEndOfAvailability', 'hwEndOfSupport', 'swEndOfLimitedSupport', 'recommendedOSVersion'];
  const empty = v => v == null || v === '' || (Array.isArray(v) && !v.length) || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length);
  const words = t => new Set(String(t || '').toLowerCase().replace(/[^a-z0-9 ]/g, ' ').split(/\s+/).filter(w => w.length > 3));
  const same = (a, b) => { const x = words(a), y = words(b); if (!x.size || !y.size) return false; let n = 0; x.forEach(w => { if (y.has(w)) n++; }); return n / Math.min(x.size, y.size) >= 0.6; };
  function overlay(aiq, direct) {
    const e = enrichSystemTelemetry(direct), filled = {};
    FILL.forEach(k => { if (empty(aiq[k]) && !empty(e[k])) { aiq[k] = e[k]; filled[k] = e.directRead || 'direct'; } });
    if (e.directDetails && empty(aiq.directDetails)) { aiq.directDetails = e.directDetails; filled.directDetails = e.directRead || 'direct'; }
    const add = (e.risks || []).filter(r => !(aiq.risks || []).some(q => same(q.description, r.description)));
    if (add.length) { aiq.risks = (aiq.risks || []).concat(add.map(r => Object.assign({}, r, { source: 'direct' }))); filled.risks = e.directRead || 'direct'; }
    if (Object.keys(filled).length) { aiq._directFilled = Object.assign(aiq._directFilled || {}, filled); aiq._directMatched = true; return true; }
    return false;
  }
  DA.merge = function () {
    if (typeof state === 'undefined' || !Array.isArray(state.systems) || typeof enrichSystemTelemetry !== 'function') return false;
    const dark = !!(window.DirectFleet && DirectFleet.dark);       // dark site mode: whatever Active IQ left in the cache is not shown
    const real = dark ? [] : state.systems.filter(s => !s._direct);
    const low = v => String(v || '').trim().toLowerCase();
    const bySerial = new Map(real.map(s => [low(s.serialNumber), s])), byCluster = new Map(real.map(s => [low(s.customerName) + '|' + low(s.clusterName || s.systemName), s]));
    const all = build(), recs = [], matched = [];
    all.forEach(r => {
      const hit = bySerial.get(low(r.serialNumber)) || byCluster.get(low(r.customerName) + '|' + low(r.clusterName || r.systemName));
      if (hit) matched.push([hit, r]); else recs.push(r);
    });
    const sig = recs.map(r => r.serialNumber + '@' + r.directRead).join('|') + '#' + matched.map(m => m[1].serialNumber + '@' + m[1].directRead).join('|');
    const cur = state.systems.filter(s => s._direct);
    if (sig === DA.lastSig && cur.length === recs.length && state.systems.length === real.length + recs.length) return false;
    DA.lastSig = sig;
    matched.forEach(([hit, r]) => { try { overlay(hit, r); } catch (e) { /* one system never stops the rest */ } });
    state.systems = real.concat(recs.map(r => enrichSystemTelemetry(r)));
    try { if (state.systems.length && !state.systems.includes(state.selectedSystem)) state.selectedSystem = state.systems[0]; } catch (e) { /* none */ }
    return true;
  };
  DA.active = () => typeof state !== 'undefined' && Array.isArray(state.systems) && state.systems.some(s => s._direct);
})();
