/* AutoTAM reports from directly collected systems (Pure Storage, and NetApp systems read through their own APIs).
 *
 * Additive and DOM-free: `DirectDocs.build(kind, systems, opts)` returns Markdown that AutoTAM's existing Word converter turns into a document (the Settings
 * pane calls triggerFileDownload with it). Nothing in the existing deliverables is touched. The set follows what AutoTAM delivers for NetApp systems from
 * Active IQ (a summary, an as-built handover, a risk brief, capacity and efficiency, a security posture brief, data protection).
 *
 * Vendors are kept apart. Each report is written for one vendor family at a time, in that family's own terms (Pure Storage: array, controller, blade,
 * DirectFlash module, Purity, pod, protection group; NetApp: cluster, node, aggregate, SVM, SnapMirror). Given one family the document is that family's
 * alone; given both it has a short common overview and then a part for each, so a Pure-only or NetApp-only document is the same document without the
 * other part. `opts.vendor` ('pure' | 'netapp' | '') limits the systems.
 *
 * `systems` is the answer of GET /api/direct/fleet: [{source, collected_at, partial, api_version, facts, history}].
 */
(function (root) {
  'use strict';
  const SEV_RANK = { critical: 0, high: 0, warning: 1, medium: 1, info: 2 };
  const SEV_LABEL = { critical: 'Critical', high: 'High', warning: 'Warning', medium: 'Medium', info: 'Information' };
  const nf = (n, d) => n == null || isNaN(n) ? '–' : Number(n).toLocaleString('en-US', { maximumFractionDigits: d == null ? 1 : d, minimumFractionDigits: 0 });
  const cell = x => String(x == null || x === '' ? '–' : x).replace(/\|/g, '/').replace(/\r?\n/g, ' ');
  const plural = (n, w, pl) => n + ' ' + (n === 1 ? w : (pl || w + 's'));
  const tbl = (head, rows) => rows.length ? '| ' + head.join(' | ') + ' |\n|' + head.map(() => '---').join('|') + '|\n' + rows.map(r => '| ' + r.map(cell).join(' | ') + ' |').join('\n') + '\n\n' : '';
  const day = iso => String(iso || '').slice(0, 10);

  // ── vendor families and their terms ───────────────────────────────────────────────────────────────
  const FAMILIES = ['pure', 'netapp'];
  const TERMS = {
    pure: {
      name: 'Pure Storage', sys: 'Array', systems: 'arrays', unit: 'array',
      guide: 'Terms used in this part: an array is a FlashArray (two controllers and DirectFlash modules) or a FlashBlade (blades in a chassis) running Purity. Capacity is physical space after data reduction (compression and deduplication), shown with the reduction ratio. Protection is by replication connections, pods (ActiveCluster stretched volumes with a mediator) and protection groups (snapshot and replication schedules).'
    },
    netapp: {
      name: 'NetApp', sys: 'System', systems: 'systems', unit: 'system',
      guide: 'Terms used in this part: an ONTAP cluster is made of nodes (in HA pairs) that hold aggregates, and serves data through storage virtual machines (SVMs) with their volumes and LIFs. Protection is by SnapMirror relationships. An E-Series array has controllers, drives, pools and volumes, and reports through Recovery Guru. A StorageGRID grid has nodes in sites and reports through alerts.'
    }
  };
  const family = s => {
    const p = (s.facts.identity || {}).product || '';
    if (p === 'FlashArray' || p === 'FlashBlade') return 'pure';
    if (p === 'ONTAP' || p === 'E-Series' || p === 'StorageGRID') return 'netapp';
    return /^pure/.test((s.source || {}).vendor || '') ? 'pure' : 'netapp';
  };
  const product = s => (s.facts.identity || {}).product || '';
  const UNIT = { FlashArray: 'array', FlashBlade: 'array', ONTAP: 'cluster', 'E-Series': 'array', StorageGRID: 'grid' };
  const name = s => (s.facts.identity || {}).name || s.source.label;
  const osName = s => ({ FlashArray: 'Purity//FA', FlashBlade: 'Purity//FB', ONTAP: 'ONTAP', 'E-Series': 'SANtricity', StorageGRID: 'StorageGRID' }[product(s)] || 'Software');
  const cap = s => {
    const c = s.facts.capacity || {};
    return { total: c.capacity_tb != null ? c.capacity_tb : c.size_tb != null ? c.size_tb : c.total_tb, used: c.used_tb, pct: c.used_pct };
  };
  // A finding's text is one line: a vendor text with a line break in it would split a paragraph in the documents (and the rest would be read as a heading).
  const oneLine = v => typeof v === 'string' ? v.replace(/\s+/g, ' ').trim() : v;
  const findings = s => (s.facts.findings || []).map(f => Object.assign({ system: name(s), customer: s.source.customer, product: product(s) }, f, { title: oneLine(f.title), detail: oneLine(f.detail) }));
  const allFindings = systems => [].concat(...systems.map(findings)).sort((a, b) => (SEV_RANK[a.severity] ?? 3) - (SEV_RANK[b.severity] ?? 3) || String(a.title).localeCompare(String(b.title)));
  const counts = systems => {
    const o = { high: 0, medium: 0, info: 0 };
    allFindings(systems).forEach(f => { const k = SEV_RANK[f.severity] === 0 ? 'high' : SEV_RANK[f.severity] === 1 ? 'medium' : 'info'; o[k]++; });
    return o;
  };
  const sums = systems => ({ total: systems.reduce((t, s) => t + (cap(s).total || 0), 0), used: systems.reduce((t, s) => t + (cap(s).used || 0), 0) });

  // runway in days to 90% from the daily history of a system (needs at least a week of readings)
  function runway(s) {
    const own = (s.history || []).filter(d => d.used_tb != null && d.capacity_tb);
    const alt = ((s.facts.extra || {}).space_history || []).filter(d => d.used_tb != null && d.capacity_tb);
    const h = own.length >= 7 ? own : alt;    // AutoTAM's own daily readings, else the array's own space history (Pure Storage)
    if (h.length < 7) return null;
    const a = h[0], b = h[h.length - 1], days = (new Date(b.day) - new Date(a.day)) / 86400000;
    if (days < 6) return null;
    const rate = (b.used_tb - a.used_tb) / days;
    if (rate <= 0) return { perDay: rate, days: null };
    const left = b.capacity_tb * 0.9 - b.used_tb;
    return { perDay: rate, days: left <= 0 ? 0 : Math.round(left / rate) };
  }

  // ── the report bodies: one vendor family each, headings at level 2 ───────────────────────────────
  // ── the further facts (tools/direct_extra.py): each block exists only when the system gave it ─────────────
  const ex = s => (s.facts && s.facts.extra) || {};
  const yn = v => v == null ? null : v ? 'yes' : 'no';
  const dur = sec => sec == null ? null : sec >= 86400 && sec % 86400 === 0 ? (sec / 86400) + ' d' : sec >= 3600 && sec % 3600 === 0 ? (sec / 3600) + ' h' : sec >= 60 ? Math.round(sec / 60) + ' min' : sec + ' s';
  const list = a => (a && a.length) ? a.join(', ') : 'none';
  function extraHandover(s) {
    const e = ex(s); let o = '';
    const rows = [];
    if (e.support) rows.push(['Phone home', yn(e.support.phone_home)], ['Remote Assist', e.support.remote_assist == null ? null : e.support.remote_assist ? 'open' : 'closed']);
    if (e.notify) rows.push(['Syslog servers', list(e.notify.syslog_servers)], ['Mail relays', list(e.notify.smtp_relays)], ['Alert recipients', list((e.notify.alert_watchers || []).map(w => w.name))], ['SNMP managers', list((e.notify.snmp_managers || []).map(m => m.host || m.name))]);
    if (e.key_management) rows.push(['Key management servers', e.key_management.servers]);
    if (e.autosupport_messages) rows.push(['AutoSupport delivery', e.autosupport_messages.recent + ' recent, ' + e.autosupport_messages.not_delivered + ' not delivered (last: ' + (e.autosupport_messages.last_state || '–') + ')']);
    if (e.identity_source) rows.push(['Identity source', [e.identity_source.type, e.identity_source.host].filter(Boolean).join(' ')]);
    if (e.ilm) rows.push(['ILM', plural((e.ilm.policies || []).length, 'policy', 'policies') + ', ' + plural(e.ilm.rules, 'rule') + (e.ilm.policies && e.ilm.policies[0] ? ' (' + e.ilm.policies.map(p => p.name + (p.state ? ': ' + p.state : '')).join('; ') + ')' : '')]);
    const sc = e.support_contract;
    if (sc) rows.push(['Support contract', (sc.description ? sc.description + ', ' : '') + 'ends ' + (sc.ends || '–') + (sc.days_left != null ? ' (' + sc.days_left + ' days)' : '')]);
    const r2 = rows.filter(r => r[1] != null && r[1] !== '');
    if (r2.length) o += '**Support and notification set-up**\n\n' + tbl(['Setting', 'Value'], r2);
    if (BRIEF) return o;
    if (e.upgrade_history) o += '**Software upgrade history**\n\n' + tbl(['From', 'To', 'State', 'Started', 'Finished'], e.upgrade_history.map(h => [h.from, h.to, h.state, h.start, h.end]));
    if (e.shelves) o += '**Shelves**\n\n' + tbl(['Shelf', 'Model', 'State', 'Modules', 'Modules not OK', 'Firmware'], e.shelves.map(h => [h.name, h.model, h.state, h.modules, h.modules_not_ok, (h.firmware || []).join(', ')]));
    if (e.switches) o += '**Cluster and storage switches**\n\n' + tbl(['Switch', 'Model', 'Software', 'Serial'], e.switches.map(h => [h.name, h.model, h.version, h.serial]));
    if (e.controllers) o += '**Controller firmware**\n\n' + tbl(['Controller', 'Model', 'Firmware', 'Boot', 'NVSRAM', 'Status'], e.controllers.map(h => [h.label, h.model, h.firmware, h.boot, h.nvsram, h.status]));
    if (e.drive_firmware) o += '**Drive firmware**\n\n' + tbl(['Drive product', 'Firmware', 'Drives'], e.drive_firmware.map(h => [h.product, h.firmware, h.count]));
    return o;
  }
  // growth worked out from the array's own space history when AutoTAM has not kept a week of daily readings yet
  const ownHistory = systems => systems.some(s => ex(s).space_history && ex(s).space_history.length >= 7);
  function extraSecurity(systems, T) {
    let o = '';
    const sup = systems.filter(s => ex(s).support || ex(s).notify);
    if (sup.length) o += '## Remote support and notification\n\n' + tbl([T.sys, 'Phone home', 'Remote Assist', 'Syslog servers', 'Alert recipients', 'SNMP managers'], sup.map(s => { const e = ex(s), n = e.notify || {}; return [name(s), e.support ? yn(e.support.phone_home) : null, e.support ? (e.support.remote_assist ? 'open' : 'closed') : null, n.syslog_servers ? n.syslog_servers.length : null, n.alert_watchers ? n.alert_watchers.length : null, n.snmp_managers ? n.snmp_managers.length : null]; }));
    const adm = systems.filter(s => ex(s).admin_settings || ex(s).key_management);
    if (adm.length) o += '## Administrator settings and key management\n\n' + tbl([T.sys, 'Minimum password length', 'Lockout (s)', 'Key management servers'], adm.map(s => { const e = ex(s); return [name(s), (e.admin_settings || {}).min_password_length, (e.admin_settings || {}).lockout_duration_s, (e.key_management || {}).servers]; }));
    const open = [].concat(...systems.map(s => ((ex(s).export_policies || {}).open_to_all || []).map(r => [name(s), r.svm, r.policy, r.rule])));
    if (open.length) o += '## NFS export rules open to every client\n\nThese rules allow read-write or root access from any address.\n\n' + tbl(['Cluster', 'SVM', 'Export policy', 'Rule'], open);
    const ssh = systems.filter(s => ex(s).ssh);
    if (ssh.length) o += '## SSH algorithms\n\n' + tbl(['Cluster', 'Ciphers', 'MACs', 'Older algorithms allowed'], ssh.map(s => [name(s), ex(s).ssh.ciphers.length, ex(s).ssh.mac_algorithms.length, list(ex(s).ssh.weak)]));
    const ids = systems.filter(s => ex(s).identity_source);
    if (ids.length) o += '## Administrator identity source\n\n' + tbl(['Grid', 'Type', 'Host'], ids.map(s => [name(s), ex(s).identity_source.type, ex(s).identity_source.host]));
    return o;
  }
  function extraProtection(systems, T) {
    let o = '';
    const links = [].concat(...systems.map(s => (ex(s).replica_links || []).map(l => [name(s), l.local, l.remote_array || l.remote, l.status, l.lag_seconds != null ? dur(Math.round(l.lag_seconds)) : null])));
    if (links.length) o += '## Replica links and lag\n\n' + tbl([T.sys, 'Local', 'Remote', 'Status', 'Lag'], links);
    const pol = [].concat(...systems.map(s => (ex(s).policies || []).map(p => [name(s), p.name, yn(p.enabled), p.rules, p.retention ? dur(p.retention.every_s) : null, p.retention ? dur(p.retention.keep_for_s) : null])));
    if (pol.length) o += '## Snapshot and replication policies\n\n' + tbl([T.sys, 'Policy', 'Enabled', 'Rules', 'Every', 'Keep for'], pol);
    return o;
  }

  // ── Pure Storage analysis (tools/direct_pure_analysis.py): each block exists only when the array gave the facts ───────────────────
  const an = s => (s.facts && s.facts.analysis) || {};
  const hrs = sec => sec == null ? null : sec < 3600 ? Math.round(sec / 60) + ' min' : sec < 172800 ? nf(sec / 3600, 1) + ' h' : nf(sec / 86400, 1) + ' d';
  const pureOnly = systems => systems.filter(s => Object.keys(an(s)).length && an(s).family !== 'ontap');
  const ontapOnly = systems => systems.filter(s => an(s).family === 'ontap');
  function pureSpace(systems) {
    const ps = pureOnly(systems); let o = '';
    const rows = ps.map(s => {
      const c = s.facts.capacity || {}, v = an(s).volumes || {}, ent = an(s).capacity_entitlement;
      return [name(s), c.data_reduction ? nf(c.data_reduction, 1) + ':1' : '–', c.total_reduction ? nf(c.total_reduction, 1) + ':1' : '–', c.snapshots_tb != null && c.used_tb ? nf(100 * c.snapshots_tb / c.used_tb, 0) + '%' : '–',
        v.not_connected != null ? v.not_connected + ' (' + nf(v.not_connected_physical_tb, 2) + ' TB)' : '–', v.destroyed ? v.destroyed + ' (' + nf(v.destroyed_physical_tb, 2) + ' TB)' : '0', ent && ent.locked_tb > 0 ? nf(ent.locked_tb, 1) + ' TB' : '–'];
    });
    if (rows.length) o += '## Space analysis\n\n' + tbl(['Array', 'Data reduction', 'Total reduction', 'Snapshots, share of used', 'Volumes connected to no host', 'Destroyed volumes holding space', 'Installed capacity not yet entitled'], rows) +
      'Volumes connected to no host still hold physical space. Destroyed volumes hold theirs until the array eradicates them. Total reduction includes thin provisioning.\n\n';
    const low = [].concat(...ps.map(s => ((an(s).volumes || {}).least_reduced || []).map(v => [name(s), v.name, nf(v.physical_tb, 2), nf(v.reduction, 1) + ':1'])));
    if (low.length) o += '## Larger volumes that reduce least\n\n' + tbl(['Array', 'Volume', 'Physical (TB)', 'Data reduction'], low) + 'Data that is already compressed or encrypted reduces little. This shows where the reduction ratio is lowest among the larger volumes.\n\n';
    const hv = [].concat(...ps.map(s => { const h = an(s).hot_volumes; return h ? h.busiest.slice(0, 5).map(v => [name(s), v.name, v.iops, v.mbps, v.read_ms, v.write_ms]) : []; })).slice(0, 40);
    if (hv.length) o += '## Busiest volumes at the last reading\n\n' + tbl(['Array', 'Volume', 'IOPS', 'MB/s', 'Read latency (ms)', 'Write latency (ms)'], hv);
    const slow = [].concat(...ps.map(s => { const h = an(s).hot_volumes; return h ? h.slowest.slice(0, 3).map(v => [name(s), v.name, v.read_ms, v.write_ms, v.iops]) : []; })).slice(0, 30);
    if (slow.length) o += '## Highest-latency volumes at the last reading\n\n' + tbl(['Array', 'Volume', 'Read latency (ms)', 'Write latency (ms)', 'IOPS'], slow);
    const pd = ps.filter(s => an(s).performance_detail);
    if (pd.length) o += '## Array performance detail\n\n' + tbl(['Array', 'Read cache hit', 'Queue depth', 'SAN read (us)', 'SAN write (us)', 'Queue read (us)', 'Queue write (us)', 'Average read (KB)', 'Average write (KB)'],
      pd.map(s => { const d = an(s).performance_detail; return [name(s), d.read_cache_hit_pct != null ? d.read_cache_hit_pct + '%' : '–', d.queue_depth, d.san_read_us, d.san_write_us, d.queue_read_us, d.queue_write_us, d.avg_read_kb, d.avg_write_kb]; }));
    return o;
  }
  function pureProtection(systems) {
    const ps = pureOnly(systems).filter(s => an(s).protection); let o = '';
    if (!ps.length) return o;
    o += '## SafeMode and snapshot protection\n\n' + tbl(['Array', 'Protection groups', 'Groups with retention lock (SafeMode)', 'Manual eradication', 'Volumes in no group or snapshot policy'],
      ps.map(s => { const p = an(s).protection; return [name(s), p.groups_total, p.retention_locked, p.manual_eradication || '–', p.volumes_unprotected != null ? p.volumes_unprotected : (p.unprotected_note ? 'not worked out' : '–')]; })) +
      'A group whose retention lock is set to ratcheted (SafeMode) cannot have its snapshots eradicated early, even by an administrator. It is the array\'s main defence against ransomware and a stolen administrator login.\n\n';
    const grp = [].concat(...ps.map(s => (an(s).protection.groups || []).map(g => [name(s), g.name, g.volumes != null ? g.volumes : (g.hosts ? g.hosts + ' hosts' : '–'), g.snapshots_enabled === false ? 'off' : g.snapshot_every_s ? hrs(g.snapshot_every_s) : '–',
      g.keep_days != null ? g.keep_days + ' d' : g.keep_all_s ? hrs(g.keep_all_s) : '–', g.targets || '0', g.retention_lock || '–', g.last_snapshot_age_s != null ? hrs(g.last_snapshot_age_s) + ' ago' : '–'])));
    if (grp.length) o += '## Protection groups in detail\n\n' + tbl(['Array', 'Group', 'Volumes', 'Snapshot every', 'Keep', 'Replication targets', 'Retention lock', 'Newest snapshot'], grp);
    const miss = [].concat(...ps.map(s => (an(s).protection.unprotected_examples || []).map(v => [name(s), v.name, nf(v.physical_tb, 2)])));
    if (miss.length) o += '## Largest volumes in no protection group or snapshot policy\n\n' + tbl(['Array', 'Volume', 'Physical (TB)'], miss);
    return o;
  }
  function pureHosts(systems) {
    const ps = pureOnly(systems).filter(s => an(s).host_connectivity); let o = '';
    if (!ps.length) return o;
    o += '## Host connectivity\n\n' + tbl(['Array', 'Hosts', 'Redundant', 'Not redundant', 'States the array reports'], ps.map(s => {
      const h = an(s).host_connectivity;
      return [name(s), h.total, (h.by_state.Redundant || 0) + (h.by_state['Redundant-Failover'] || 0), h.problems.length, Object.entries(h.by_state).map(([k, v]) => k + ': ' + v).join('; ')];
    })) + 'The array classifies each host by how it reaches the two controllers. A host seen by one controller only, or unevenly, loses access when that controller restarts during an upgrade.\n\n';
    const bad = [].concat(...ps.map(s => an(s).host_connectivity.problems.map(h => [name(s), h.name, h.state, h.health || '–', h.personality || '–', h.host_group || '–', h.volumes != null ? h.volumes : '–'])));
    if (bad.length) o += '## Hosts without redundant paths\n\n' + tbl(['Array', 'Host', 'Connectivity', 'Health', 'Type', 'Host group', 'Volumes'], bad);
    return o;
  }
  function pureSettings(systems) {
    const ps = pureOnly(systems).filter(s => an(s).settings); let o = '';
    if (!ps.length) return o;
    o += '## Array settings\n\n' + tbl(['Array', 'Time servers', 'Time zone', 'Idle timeout', 'Encryption at rest', 'Eradication delay', 'Manual eradication', 'Parity'], ps.map(s => {
      const a = an(s).settings;
      return [name(s), a.ntp_servers ? (a.ntp_servers.length ? a.ntp_servers.join(', ') : 'none') : '–', a.time_zone || '–', a.idle_timeout_min == null ? '–' : a.idle_timeout_min === 0 ? 'none' : a.idle_timeout_min + ' min',
        a.encryption_at_rest == null ? '–' : a.encryption_at_rest ? 'on' + (a.encryption_algorithm ? ' (' + a.encryption_algorithm + ')' : '') : 'off', a.eradication_delay_days != null ? a.eradication_delay_days + ' d' : '–', a.manual_eradication || '–',
        a.parity != null ? nf(100 * a.parity, 1) + '%' : '–'];
    }));
    const acc = ps.filter(s => an(s).tls || an(s).password_policy || an(s).api_clients);
    if (acc.length) o += '## Management access\n\n' + tbl(['Array', 'Minimum TLS version', 'Minimum password length', 'Lockout after', 'API clients (enabled)', 'API client roles'], acc.map(s => {
      const a = an(s);
      return [name(s), a.tls ? [...new Set(a.tls.filter(t => t.enabled !== false).map(t => t.min_tls_version).filter(Boolean))].join(', ') || '–' : '–', a.password_policy ? a.password_policy.min_password_length || '–' : '–',
        a.password_policy && a.password_policy.max_login_attempts ? a.password_policy.max_login_attempts + ' attempts' : '–', a.api_clients ? a.api_clients.count + ' (' + a.api_clients.enabled + ')' : '–', a.api_clients ? (a.api_clients.max_role || []).join(', ') || '–' : '–'];
    }));
    const sub = ps.filter(s => an(s).subscription);
    if (sub.length) o += '## Subscription\n\n' + tbl(['Array', 'Service', 'Subscriptions', 'Assets'], sub.map(s => { const u = an(s).subscription; return [name(s), (u.services || []).join(', ') || '–', u.subscriptions, u.assets]; }));
    return o;
  }
  function fbFiles(systems, part) {
    const ps = pureOnly(systems); let o = '';
    if (part === 'protection') {
      const sn = ps.filter(s => an(s).fs_snapshots);
      if (sn.length) {
        o += '## File-system snapshots\n\n' + tbl(['Array', 'File systems', 'Snapshots read', 'File systems with no snapshot'], sn.map(s => { const f = an(s).fs_snapshots; return [name(s), f.file_systems.length, f.total, (f.without_snapshots || []).length]; }));
        const rows = [].concat(...sn.map(s => an(s).fs_snapshots.file_systems.filter(f => f.newest_age_s != null).sort((a, b) => b.newest_age_s - a.newest_age_s).map(f => [name(s), f.name, f.snapshots, hrs(f.newest_age_s) + ' ago'])));
        if (rows.length) o += '## File systems with the oldest newest snapshot\n\n' + tbl(['Array', 'File system', 'Snapshots', 'Newest snapshot'], rows);
      }
    }
    if (part === 'capacity') {
      const q = ps.filter(s => an(s).quotas && an(s).quotas.total);
      if (q.length) {
        o += '## Quotas\n\n' + tbl(['Array', 'Quotas', 'At 90% or more'], q.map(s => [name(s), an(s).quotas.total, an(s).quotas.near_limit.length]));
        const rows = [].concat(...q.map(s => an(s).quotas.near_limit.map(x => [name(s), x.file_system, x.kind, x.name, x.used_pct + '%', nf(x.quota_gb, 0) + ' GB'])));
        if (rows.length) o += tbl(['Array', 'File system', 'Kind', 'Name', 'Used', 'Quota'], rows);
      }
    }
    if (part === 'security') {
      const k = ps.filter(s => an(s).access_keys);
      if (k.length) {
        o += '## Object store access keys\n\n' + tbl(['Array', 'Keys', 'Disabled', 'Older than a year'], k.map(s => [name(s), an(s).access_keys.total, an(s).access_keys.disabled, an(s).access_keys.older_than_year.length]));
        const rows = [].concat(...k.map(s => an(s).access_keys.older_than_year.map(x => [name(s), x.user || x.name, x.age_days + ' d'])));
        if (rows.length) o += tbl(['Array', 'Key owner', 'Age'], rows) + 'Rotate keys on a schedule: an old key that leaks stays valid until it is deleted.\n\n';
      }
    }
    return o;
  }
  function pureNetwork(systems) {
    const ps = pureOnly(systems).filter(s => an(s).network); if (!ps.length) return '';
    return '## Network interfaces\n\n' + tbl(['Array', 'Interface', 'Services', 'Enabled', 'Speed (Gb/s)', 'MTU', 'Address'], [].concat(...ps.map(s => an(s).network.interfaces.map(n => [name(s), n.name, n.services || '–', yn(n.enabled) || '–', n.speed_gbps || '–', n.mtu || '–', n.address || '–']))));
  }

  // ── ONTAP analysis (tools/direct_ontap_analysis.py) ──────────────────────────────────────────────
  function ontapLicences(systems) {
    const ps = ontapOnly(systems).filter(s => an(s).licences); if (!ps.length) return '';
    const rows = [].concat(...ps.map(s => an(s).licences.filter(l => l.days_left != null || /non/i.test(l.state || '')).map(l => [name(s), l.name, l.state || '–', l.days_left == null ? '–' : l.days_left < 0 ? 'expired ' + (-l.days_left) + ' d ago' : l.days_left + ' d'])));
    return '## Licences\n\n' + (rows.length ? tbl(['Cluster', 'Licence', 'State', 'Time left'], rows) : 'Every licence read is compliant and has no expiry date near.\n\n') + 'Time left is that of the licence that ends first. Renew a licence before its date.\n\n';
  }
  function ontapStorage(systems) {
    const ps = ontapOnly(systems); let o = '';
    const sp = [].concat(...ps.filter(s => an(s).spares).map(s => an(s).spares.map(r => [name(s), r.node, r.type || '–', r.aggregate, r.spare, r.shared, r.broken, r.unassigned])));
    if (sp.length) o += '## Spare drives by node\n\n' + tbl(['Cluster', 'Node', 'Drive type', 'In aggregates', 'Spare', 'Shared (partitioned)', 'Broken', 'Unassigned'], sp) + 'A node with drives in aggregates and no spare cannot rebuild after a drive failure. Partitioned drives hold their spare capacity inside the shared drive, so they are counted apart.\n\n';
    const fw = [].concat(...ps.filter(s => an(s).drive_firmware).map(s => an(s).drive_firmware.map(r => [name(s), r.model, r.firmware, r.drives])));
    if (fw.length) o += '## Drive firmware\n\n' + tbl(['Cluster', 'Drive model', 'Firmware', 'Drives'], fw);
    const mixed = ps.filter(s => (an(s).drive_firmware_mixed || []).length);
    if (mixed.length) o += 'Models with more than one firmware version: ' + mixed.map(s => name(s) + ' (' + an(s).drive_firmware_mixed.join(', ') + ')').join('; ') + '.\n\n';
    return o;
  }
  function ontapVolumes(systems) {
    const ps = ontapOnly(systems).filter(s => an(s).volume_analysis); let o = '';
    if (!ps.length) return o;
    o += '## Volume analysis\n\n' + tbl(['Cluster', 'Data volumes', 'Inodes at 80% or more', 'Snapshots above reserve', 'No compression or dedupe', 'With a QoS policy', 'Tiering policies', 'SnapLock'], ps.map(s => {
      const v = an(s).volume_analysis, kvs = x => x ? Object.entries(x).map(([k, n]) => k + ': ' + n).join('; ') : '–';
      return [name(s), v.data_volumes, (v.inodes_80 || []).length, (v.snapshots_over_reserve || []).length, v.no_efficiency_count || 0, v.with_qos_policy || 0, kvs(v.tiering_policy), kvs(v.snaplock)];
    }));
    const ino = [].concat(...ps.map(s => (an(s).volume_analysis.inodes_80 || []).map(v => [name(s), v.volume, v.used_pct + '%', v.files_used, v.files_max])));
    if (ino.length) o += '## Volumes running out of inodes\n\nA volume that runs out of inodes refuses new files even when it has free space. Raise the limit with `volume modify -files`.\n\n' + tbl(['Cluster', 'Volume', 'Used', 'Files used', 'Files allowed'], ino);
    const sn = [].concat(...ps.map(s => (an(s).volume_analysis.snapshots_over_reserve || []).map(v => [name(s), v.volume, v.snapshot_gb, v.reserve_gb])));
    if (sn.length) o += '## Snapshots above their reserve\n\nSnapshot data beyond the reserve takes space from the active file system.\n\n' + tbl(['Cluster', 'Volume', 'Snapshot data (GB)', 'Reserve (GB)'], sn);
    return o;
  }
  function ontapSan(systems) {
    const ps = ontapOnly(systems); let o = '';
    const fc = [].concat(...ps.filter(s => an(s).fc_ports).map(s => an(s).fc_ports.map(p => [name(s), p.node, p.name, p.state || '–', p.enabled === false ? 'disabled' : 'enabled', p.speed || '–', p.wwpn || '–'])));
    if (fc.length) o += '## Fibre Channel ports\n\n' + tbl(['Cluster', 'Node', 'Port', 'State', 'Admin', 'Speed', 'WWPN'], fc);
    const q = [].concat(...ps.filter(s => an(s).qos_policies).map(s => an(s).qos_policies.map(p => [name(s), p.name, p.svm || '–', p.kind || '–', p.max_iops != null ? p.max_iops : p.peak_iops != null ? p.peak_iops : '–', p.max_mbps != null ? p.max_mbps : '–', p.objects != null ? p.objects : '–'])));
    if (q.length) o += '## QoS policies\n\n' + tbl(['Cluster', 'Policy', 'SVM', 'Kind', 'Limit (IOPS)', 'Limit (MB/s)', 'Objects'], q);
    const ems = [].concat(...ps.filter(s => an(s).ems_by_message).map(s => an(s).ems_by_message.map(e => [name(s), e.name, e.severity || '–', e.count, e.newest ? e.newest : '–', e.text])));
    if (ems.length) o += '## Recent error events by message\n\n' + tbl(['Cluster', 'Event', 'Severity', 'Count', 'Newest', 'Text'], ems);
    const mt = ps.filter(s => (an(s).ports || {}).mixed_mtu);
    if (mt.length) o += '## Ports with mixed MTU in one broadcast domain\n\n' + tbl(['Cluster', 'Broadcast domain', 'MTU sizes'], [].concat(...mt.map(s => Object.entries(an(s).ports.mixed_mtu).map(([d, m]) => [name(s), d, m.join(', ')]))));
    return o;
  }

  function summary(systems, T) {
    const f = counts(systems), t = sums(systems);
    const byProd = {}; systems.forEach(s => { byProd[product(s)] = (byProd[product(s)] || 0) + 1; });
    let o = '## Position\n\n';
    o += tbl(['Area', 'Where it stands'], [
      ['Estate', plural(systems.length, T.unit) + ' (' + Object.entries(byProd).map(([k, v]) => v + ' ' + k).join(', ') + ')'],
      ['Capacity', nf(t.used) + ' TB used of ' + nf(t.total) + ' TB' + (t.total ? ' (' + nf(100 * t.used / t.total) + '%)' : '') + '; ' + systems.filter(s => (cap(s).pct || 0) >= 80).length + ' at or above 80%'],
      ['Health', plural(f.high, 'high-severity finding') + ', ' + plural(f.medium, 'medium-severity finding') + ', ' + plural(f.info, 'item') + ' for information'],
      ['Alerts', plural(systems.reduce((t_, s) => t_ + (((s.facts.alerts || {}).open) || ((s.facts.alerts || {}).active) || 0), 0), 'open alert')],
      ['Protection', plural(systems.reduce((t_, s) => t_ + (((s.facts.protection || {}).replication_links || []).length + ((s.facts.protection || {}).relationships || []).length), 0), 'replication relationship')]]);
    const top = allFindings(systems).filter(x => SEV_RANK[x.severity] === 0).slice(0, 8);
    o += '## What needs attention\n\n' + (top.length ? top.map(x => '- **' + x.title + '** (' + x.system + (x.customer ? ', ' + x.customer : '') + ')' + (x.detail ? ': ' + x.detail : '')).join('\n') + '\n\n' : 'No high-severity finding was reported by the ' + T.systems + ' read.\n\n');
    o += '## By customer\n\n' + tbl(['Customer', T.sys + 's', 'Used (TB)', 'Capacity (TB)', 'High', 'Medium'], Object.entries(systems.reduce((m, s) => { const k = s.source.customer || '(none)'; (m[k] = m[k] || []).push(s); return m; }, {})).map(([k, v]) => [k, v.length, nf(sums(v).used), nf(sums(v).total), counts(v).high, counts(v).medium]));
    return o;
  }

  let BRIEF = false;   // the handover chapter is a brief: who and what each system is, how it is supported; the operational detail is in the documents made for it
  function handover(systems, T) {
    let o = '## ' + T.sys + 's\n\n' + tbl([T.sys, 'Type', 'Model', 'Software', 'Customer', 'Site', 'Capacity (TB)', 'Used (TB)', 'Used %'], systems.map(s => {
      const id = s.facts.identity || {}, c = cap(s);
      return [name(s), id.product, id.model || (id.models || []).join(', '), osName(s) + ' ' + (id.os_version || ''), s.source.customer, s.source.site, nf(c.total), nf(c.used), c.pct != null ? nf(c.pct) + '%' : '–'];
    }));
    systems.forEach(s => {
      const f = s.facts, id = f.identity || {};
      o += '## ' + name(s) + '\n\n';
      const rows = [['Product', id.product], ['Model', id.model || (id.models || []).join(', ')], [osName(s), id.os_version], ['Serial / id', id.id || id.uuid || id.serial || (id.serials || []).join(', ')], ['Location', id.location]];
      if (f.health && f.health.controllers) rows.push(['Controllers', Array.isArray(f.health.controllers) ? f.health.controllers.map(c => (c.name || '') + (c.mode ? ' (' + c.mode + ')' : '')).join(', ') : f.health.controllers]);
      if (f.nodes) rows.push(['Nodes', f.nodes.map(n => n.name + ' (' + (n.model || '') + ')').join(', ')]);
      if (f.inventory) Object.entries(f.inventory).filter(([k, v]) => typeof v === 'number').forEach(([k, v]) => rows.push([k.replace(/_/g, ' '), v]));
      if (f.security && f.security.network_interfaces != null) rows.push(['Network interfaces', f.security.network_interfaces]);
      o += tbl(['Item', 'Value'], rows.filter(r => r[1] != null && r[1] !== ''));
      if (!BRIEF && f.volumes && f.volumes.largest) o += '**Largest volumes**\n\n' + tbl(['Volume', 'SVM', 'Used (GB)', 'Size (GB)'], f.volumes.largest.map(v => [v.name, v.svm, nf(v.used_gb), nf(v.size_gb)]));
      if (!BRIEF && f.inventory && f.inventory.volumes_largest) o += '**Largest volumes**\n\n' + tbl(['Volume', 'Physical (TB)', 'Provisioned (TB)', 'Reduction'], f.inventory.volumes_largest.map(v => [v.name, nf(v.physical_tb, 2), nf(v.provisioned_tb, 2), v.reduction]));
      o += extraHandover(s);
    });
    if (BRIEF) return o + ontapLicences(systems);
    o += pureHosts(systems) + pureSettings(systems) + pureNetwork(systems) + ontapLicences(systems) + ontapStorage(systems) + ontapSan(systems);
    return o;
  }

  function risk(systems, T) {
    const fs = allFindings(systems), groups = {};
    fs.forEach(x => { const k = x.severity + '|' + x.title; (groups[k] = groups[k] || { sev: x.severity, title: x.title, items: [] }).items.push(x); });
    const c = counts(systems);
    let o = plural(fs.length, 'finding') + ' across ' + plural(systems.length, T.unit) + ' (' + c.high + ' high, ' + c.medium + ' medium, ' + c.info + ' for information). Each finding is what the system itself reports; the command that shows it is given where there is one.\n\n';
    o += '## Findings by issue\n\n';
    Object.values(groups).sort((a, b) => (SEV_RANK[a.sev] ?? 3) - (SEV_RANK[b.sev] ?? 3) || b.items.length - a.items.length).forEach((g, i) => {
      const cmds = [...new Set(g.items.map(x => x.command).filter(Boolean))];
      o += '**' + (i + 1) + '. [' + (SEV_LABEL[g.sev] || g.sev).toUpperCase() + '] ' + g.title + '**\n\nAffected: ' + plural(g.items.length, UNIT[g.items[0].product] || 'system') + ': ' + (() => { const sh = g.items.slice(0, 12), same = sh.every(x => x.detail === sh[0].detail); return same && sh[0].detail ? sh.map(x => x.system).join('; ') + ' (' + sh[0].detail + ')' : sh.map(x => x.system + (x.detail ? ' (' + String(x.detail).slice(0, 90) + (String(x.detail).length > 90 ? '...' : '') + ')' : '')).join('; '); })() + (g.items.length > 12 ? '; and ' + (g.items.length - 12) + ' more' : '') + '\n\n' + (cmds.length ? 'Check: `' + cmds[0] + '`\n\n' : '');
    });
    o += '## By ' + T.unit + '\n\n' + tbl([T.sys, 'Customer', 'High', 'Medium', 'Information'], systems.map(s => { const k = counts([s]); return [name(s), s.source.customer, k.high, k.medium, k.info]; }));
    o += pureHosts(systems) + ontapStorage(systems) + ontapSan(systems);
    return o;
  }

  function capacity(systems, T) {
    let o = '## Capacity\n\n' + tbl([T.sys, 'Type', 'Capacity (TB)', 'Used (TB)', 'Used %', 'Data reduction', 'Growth (TB/day)', 'Days to 90%'], systems.map(s => {
      const c = cap(s), cp = s.facts.capacity || {}, r = runway(s);
      return [name(s), product(s), nf(c.total), nf(c.used), c.pct != null ? nf(c.pct) + '%' : '–', cp.data_reduction ? nf(cp.data_reduction, 1) + ':1' : '–', r ? nf(r.perDay, 3) : 'needs a week of readings', r ? (r.days == null ? 'not growing' : r.days) : '–'];
    }));
    const _tiered = systems.filter(s => (s.facts.capacity || {}).cloud_tier_tb > 0);
    if (_tiered.length) o += '**FabricPool capacity tier.** The capacity above is local (performance tier) only. Data tiered to the object store, read from the aggregates: ' + _tiered.map(s => name(s) + ' ' + nf((s.facts.capacity || {}).cloud_tier_tb) + ' TB').join('; ') + '.\n\n';
    o += 'Growth and days to 90% are worked out from the daily readings AutoTAM keeps for each system, so they appear after a week of collection.' + (ownHistory(systems) ? ' Where an array reports its own space history (Pure Storage), growth is worked out from that history and appears from the first reading.' : '') + '\n\n';
    const perf = systems.filter(s => s.facts.performance);
    if (perf.length) o += '## Performance at the last reading\n\n' + tbl([T.sys, 'Read IOPS', 'Write IOPS', 'Read latency (ms)', 'Write latency (ms)', 'IOPS', 'Latency (ms)'], perf.map(s => { const p = s.facts.performance; return [name(s), p.read_iops, p.write_iops, p.read_latency_ms, p.write_latency_ms, p.iops_total, p.latency_ms]; }));
    const hot = systems.filter(s => (cap(s).pct || 0) >= 80);
    o += '## At or above 80% used\n\n' + (hot.length ? hot.map(s => '- ' + name(s) + ': ' + nf(cap(s).pct) + '% of ' + nf(cap(s).total) + ' TB').join('\n') + '\n\n' : 'None.\n\n');
    o += pureSpace(systems) + ontapVolumes(systems) + fbFiles(systems, 'capacity');
    return o;
  }

  function security(systems, T) {
    const ids = /certificate|admin|directory|audit|smb|nfs|anonymous|mav|ntp|dns|snmp|autosupport|token|license|tls|safemode|encrypt|phone-home|remote-assist|access-key/i;
    const fs = allFindings(systems).filter(x => ids.test(x.id || '') || ids.test(x.title));
    let o = 'Configuration read from the systems themselves: certificates, administrators, directory services, protocol security settings, audit and time. It covers what the APIs report; it is not a penetration test.\n\n';
    o += '## Findings\n\n' + (fs.length ? tbl(['Severity', T.sys, 'Customer', 'Finding', 'Detail'], fs.map(x => [SEV_LABEL[x.severity] || x.severity, x.system, x.customer, x.title, x.detail])) : 'No security-configuration finding was reported by the ' + T.systems + ' read.\n\n');
    o += '## Certificates\n\n' + tbl([T.sys, 'Certificate', 'Days left'], [].concat(...systems.map(s => (((s.facts.security || {}).certificates) || []).map(c => [name(s), c.name + (c.svm ? ' (' + c.svm + ')' : ''), c.days_left]))).filter(r => r[2] != null).sort((a, b) => a[2] - b[2]));
    const svms = [].concat(...systems.map(s => (s.facts.svms || []).filter(v => v.cifs).map(v => [name(s), v.name, v.cifs.smb_signing, v.cifs.smb_encryption, v.cifs.smb1 ? 'enabled' : 'off', v.audit_enabled])));
    if (svms.length) o += '## CIFS settings by SVM\n\n' + tbl(['Cluster', 'SVM', 'Signing required', 'Encryption', 'SMB1', 'Audit'], svms);
    o += extraSecurity(systems, T);
    o += pureSettings(systems) + ontapLicences(systems) + fbFiles(systems, 'security');
    return o;
  }

  function protection(systems, T) {
    const rep = [].concat(...systems.map(s => (((s.facts.protection || {}).replication_links) || []).map(l => [name(s), l.remote, l.type, l.status])));
    const sm = [].concat(...systems.map(s => (((s.facts.protection || {}).relationships) || []).map(r => [name(s), r.source, r.destination, r.policy, r.state, r.healthy, r.lag_hours != null ? r.lag_hours + ' h' : '–'])));
    let o = '## Replication connections\n\n' + (rep.length ? tbl([T.sys, 'Remote', 'Type', 'Status'], rep) : 'None reported.\n\n');
    if (sm.length) o += '## SnapMirror relationships\n\n' + tbl(['Cluster', 'Source', 'Destination', 'Policy', 'State', 'Healthy', 'Lag'], sm);
    const pods = [].concat(...systems.map(s => (((s.facts.protection || {}).pods) || []).map(p => [name(s), p.name, (p.status || []).join(' / '), p.mediator_status, p.promotion])));
    if (pods.length) o += '## Pods\n\n' + tbl(['Array', 'Pod', 'Member status', 'Mediator', 'Promotion'], pods);
    const pgs = [].concat(...systems.map(s => (((s.facts.protection || {}).protection_groups) || []).map(p => [name(s), p.name, p.targets, p.volumes])));
    if (pgs.length) o += '## Protection groups\n\n' + tbl(['Array', 'Protection group', 'Targets', 'Volumes'], pgs);
    const unprot = [].concat(...systems.map(s => (((s.facts.volumes || {}).no_snapshot_policy) || []).map(v => [name(s), v.svm, v.name])));
    if (unprot.length) o += '## Volumes with no snapshot policy\n\n' + tbl(['Cluster', 'SVM', 'Volume'], unprot);
    o += extraProtection(systems, T);
    o += pureProtection(systems) + fbFiles(systems, 'protection');
    const pf = allFindings(systems).filter(x => /snapshot|safemode|replica|replication|pod-|volumes-unprotected|offload|destroyed-volumes|snapshots-over|giveback|spares-none|fs-no-snapshot/i.test(x.id || ''));
    if (pf.length) o += '## Protection findings\n\n' + tbl(['Severity', T.sys, 'Customer', 'Finding', 'Detail'], pf.map(x => [SEV_LABEL[x.severity] || x.severity, x.system, x.customer, x.title, x.detail]));
    return o;
  }

  const KINDS = { summary: ['Storage Estate Summary', summary], handover: ['Account Handover and Transition Brief', handover], risk: ['Risk and Remediation Brief', risk], capacity: ['Capacity and Efficiency Report', capacity],
    security: ['Security Posture Brief', security], protection: ['Data Protection Report', protection] };

  // ── assembly ─────────────────────────────────────────────────────────────────────────────────────
  const demote = md => md.replace(/^## /gm, '### ');
  function header(title, systems, opts, scopeNote) {
    const cust = [...new Set(systems.map(s => s.source.customer).filter(Boolean))];
    const when = systems.map(s => s.collected_at).filter(Boolean).sort();
    return '# ' + title + '\n\n' + (opts.scope || scopeNote ? '**Scope:** ' + [opts.scope, scopeNote].filter(Boolean).join(', ') + '\n\n' : '') +
      '**Basis:** read directly from ' + plural(systems.length, 'system') + (cust.length ? ' for ' + plural(cust.length, 'customer') : '') + ' through their own management APIs' +
      (when.length ? ', ' + day(when[0]) + (day(when[when.length - 1]) !== day(when[0]) ? ' to ' + day(when[when.length - 1]) : '') : '') + '. Read-only; nothing on the systems was changed.' +
      (opts.unreached ? ' ' + plural(opts.unreached, 'configured system was', 'configured systems were') + ' not reached and ' + (opts.unreached === 1 ? 'is' : 'are') + ' not included.' : '') + '\n\n';
  }
  function estate(groups) {
    return '## Estate at a glance\n\n' + tbl(['Vendor', 'Systems', 'Customers', 'Capacity (TB)', 'Used (TB)', 'High', 'Medium'], groups.map(([fam, sy]) => {
      const t = sums(sy), c = counts(sy);
      return [TERMS[fam].name, sy.length, new Set(sy.map(s => s.source.customer).filter(Boolean)).size, nf(t.total), nf(t.used), c.high, c.medium];
    }));
  }

  // An array read directly and also listed in Pure1 is one system: keep the direct read (the fuller one) and note that Pure1 sees it too.
  function dedupe(list) {
    const seen = new Map(), out = [];
    list.forEach(s => {
      const nm = ((s.facts && s.facts.identity && s.facts.identity.name) || (s.source && s.source.label) || '').toLowerCase();
      const key = nm ? family(s) + '|' + nm : null;
      if (!key) { out.push(s); return; }
      const have = seen.get(key);
      if (!have) { seen.set(key, s); out.push(s); return; }
      const direct = !s.source.via ? s : have, cloud = direct === s ? have : s;
      if (direct !== have) out[out.indexOf(have)] = direct;
      seen.set(key, direct);
      direct.alsoVia = cloud.source.via || 'Pure1';
      // what only Pure1 knows (the support contract and its findings) is added to the direct read, once
      const ce = (cloud.facts && cloud.facts.extra) || {}, de = (direct.facts && direct.facts.extra) || {};
      if (ce.support_contract && !de.support_contract) {
        direct.facts = Object.assign({}, direct.facts, { extra: Object.assign({}, de, { support_contract: ce.support_contract }),
          findings: (direct.facts.findings || []).concat((cloud.facts.findings || []).filter(f => /^pure1-support-/.test(f.id || ''))) });
      }
    });
    return out;
  }

  function build(kind, systems, opts) {
    const k = KINDS[kind]; if (!k) throw new Error('no such report: ' + kind);
    opts = opts || {};
    let list = dedupe((systems || []).slice());
    if (opts.vendor && FAMILIES.includes(opts.vendor)) list = list.filter(s => family(s) === opts.vendor);
    const groups = FAMILIES.map(f => [f, list.filter(s => family(s) === f)]).filter(g => g[1].length);
    if (!groups.length) return header(k[0], list, opts) + 'No system has been read yet.\n';
    if (groups.length === 1) {
      const [fam, sy] = groups[0];
      return header(k[0] + ' (' + TERMS[fam].name + ')', sy, opts) + '*' + TERMS[fam].guide + '*\n\n' + k[1](sy, TERMS[fam]);
    }
    let o = header(k[0], list, opts, 'Pure Storage and NetApp') + '## How this document is organised\n\nPure Storage and NetApp systems are described separately, each in its own terms: Part A covers Pure Storage, Part B covers NetApp. The overview below is common to both.\n\n' + estate(groups);
    groups.forEach(([fam, sy], i) => {
      o += '## Part ' + 'AB'[i] + ': ' + TERMS[fam].name + '\n\n*' + TERMS[fam].guide + '*\n\n' + demote(k[1](sy, TERMS[fam]));
    });
    return o;
  }

  // One row of facts per system, for the on-screen estate view and anything else that needs the same numbers the reports use.
  function metrics(s) {
    const id = s.facts.identity || {}, c = cap(s), f = counts([s]), al = s.facts.alerts || {};
    return { name: name(s), product: product(s), family: family(s), model: id.model || (id.models || []).join(', '), release: String(id.os_version || '').replace(/^NetApp Release\s*/i, ''), os: osName(s), customer: s.source.customer || '', site: s.source.site || '',
      total: c.total, used: c.used, pct: c.pct, runway: runway(s), high: f.high, medium: f.medium, info: f.info, alerts: al.open != null ? al.open : al.active != null ? al.active : 0,
      via: s.source.via ? 'Pure1' : (s.alsoVia ? 'Direct and Pure1' : 'Direct'), partial: !!s.partial, collected_at: s.collected_at, findings: findings(s), extra: ex(s), analysis: an(s),
      series: (() => { const own = (s.history || []).filter(d => d.used_tb != null && d.capacity_tb); const alt = (ex(s).space_history || []).filter(d => d.used_tb != null && d.capacity_tb); return own.length >= 7 ? own : alt; })() };
  }

  // The report as a chapter of another document: the title line goes, every heading moves one level down, and one heading of its own opens it.
  function part(kind, systems, opts) {
    const k = KINDS[kind]; if (!k) return '';
    BRIEF = !!(opts && opts.brief);
    let md; try { md = build(kind, systems, Object.assign({}, opts || {})); } finally { BRIEF = false; }
    if (!systems.length) return '';
    const two = /^## Part A/m.test(md);
    // At most three heading levels reach the Word document: the chapter, one part per vendor, and bold labels below that.
    let body = md.replace(/^# .*\n+/, '').replace(/^\*\*Scope:\*\*.*\n+/m, '').replace(/^## How this document is organised\n+[^\n]*\n+/m, '').replace(/^## Estate at a glance[\s\S]*?(?=^## )/m, '');
    body = body.replace(/^(#{2,5}) (.*)$/gm, (m, h, t) => two ? (/^Part [AB]:/.test(t) ? '### ' + t : '**' + t + '**') : (h.length === 2 ? '### ' + t : '**' + t + '**'));
    return '## Direct collection: ' + k[0] + '\n\n' + body;
  }

  root.DirectDocs = { kinds: Object.entries(KINDS).map(([key, v]) => ({ key, title: v[0] })), build, part, metrics, dedupe, runway, family, TERMS };
  if (typeof module !== 'undefined' && module.exports) module.exports = root.DirectDocs;
})(typeof window !== 'undefined' ? window : globalThis);
