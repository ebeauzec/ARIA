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
      description: String(f.title || f.id || 'Finding').replace(/\s+/g, ' ') + (f.detail ? ': ' + String(f.detail).replace(/\s+/g, ' ') : ''),
      recommendation: f.command ? 'Check on the system with: ' + f.command : 'Review on the system.',
      riskDetail: f.detail || '', firstSeen: (entry.collected_at || '').slice(0, 10), lastSeen: (entry.collected_at || '').slice(0, 10)
    }));
  }
  function monthly(series) {
    const by = new Map();
    (series || []).forEach(d => { if (d.used_tb != null && d.capacity_tb && d.day) by.set(String(d.day).slice(0, 7), { month: String(d.day).slice(0, 7), usedTB: d.used_tb, rawTB: d.capacity_tb }); });
    return [...by.values()].sort((a, b) => a.month < b.month ? -1 : 1).slice(-12);
  }
  function statusOf(m) { return m.high ? 'critical' : m.medium ? 'warning' : 'normal'; }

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
        serialNumber: n.serial || (id.uuid || m.name) + '-' + i, systemName: n.name || m.name + '-' + (i + 1), clusterName: m.name, platformType: 'ONTAP',
        model: n.model || (id.models || [])[0] || '', platform: n.model || (id.models || [])[0] || 'ONTAP', ontapVersion: rel(n.version || id.os_version), haConfigured: nodes.length > 1,
        volumeCount: (f.volumes || []).length || undefined, nodeSvmCount: undefined, dataSvmCount: (f.svms || []).length || undefined,
        switches: switches, bridges: bridges,
        isMetroCluster: !!mcc, mcDrClusterName: mcc ? (mcc.remote_cluster || '') : '',
        drPartner: (n.name && drPairsByNode[n.name]) ? { hostName: drPairsByNode[n.name] } : null,
        isSyncMirror: !!prot.sync_mirror, _syncMirrorReported: true
      }));
    }
    if (product === 'E-Series') {
      return [Object.assign({}, common, { serialNumber: id.serial || m.name, systemName: m.name, clusterName: m.name, platformType: 'E-SERIES', model: id.model || '', platform: id.model || 'E-Series',
        ontapVersion: id.os_version || '', santricityVersion: id.os_version || '' })];
    }
    if (product === 'StorageGRID') {
      return [Object.assign({}, common, { serialNumber: 'SG-' + m.name, systemName: m.name, clusterName: m.name, platformType: 'STORAGEGRID', model: 'StorageGRID', platform: 'StorageGRID',
        ontapVersion: id.os_version || '', sgVersion: id.os_version || '' })];
    }
    // Pure Storage FlashArray and FlashBlade
    return [Object.assign({}, common, { serialNumber: id.id || m.name, systemName: m.name, clusterName: m.name, platformType: product.toUpperCase(), model: id.model || '', platform: id.model || product,
      ontapVersion: id.os_version || '', osVersion: id.os_version || '', directPorts: (f.analysis && f.analysis.hw_ports) || undefined })];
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

  // Adds the systems that were read directly and that Active IQ does not list. Active IQ's own record of a system is always kept: a direct record is dropped when
  // its serial number, or its cluster (same customer, same cluster name), is already in Active IQ's list. Returns true when the list changed.
  DA.merge = function () {
    if (typeof state === 'undefined' || !Array.isArray(state.systems) || typeof enrichSystemTelemetry !== 'function') return false;
    const dark = !!(window.DirectFleet && DirectFleet.dark);       // dark site mode: whatever Active IQ left in the cache is not shown
    const real = dark ? [] : state.systems.filter(s => !s._direct);
    const low = v => String(v || '').trim().toLowerCase();
    const serials = new Set(real.map(s => low(s.serialNumber))), clusters = new Set(real.map(s => low(s.customerName) + '|' + low(s.clusterName || s.systemName)));
    const recs = build().filter(r => !serials.has(low(r.serialNumber)) && !clusters.has(low(r.customerName) + '|' + low(r.clusterName || r.systemName)));
    const sig = recs.map(r => r.serialNumber + '@' + r.directRead).join('|');
    const cur = state.systems.filter(s => s._direct);
    if (sig === DA.lastSig && cur.length === recs.length && state.systems.length === real.length + recs.length) return false;
    DA.lastSig = sig;
    state.systems = real.concat(recs.map(r => enrichSystemTelemetry(r)));
    try { if (state.systems.length && !state.systems.includes(state.selectedSystem)) state.selectedSystem = state.systems[0]; } catch (e) { /* none */ }
    return true;
  };
  DA.active = () => typeof state !== 'undefined' && Array.isArray(state.systems) && state.systems.some(s => s._direct);
})();
