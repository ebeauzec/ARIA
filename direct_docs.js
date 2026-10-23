/* ARIA reports from directly collected systems (Pure Storage, and NetApp systems read through their own APIs).
 *
 * Additive and DOM-free: `DirectDocs.build(kind, systems, opts)` returns Markdown that ARIA's existing Word converter turns into a document (the Settings
 * pane calls triggerFileDownload with it). Nothing in the existing deliverables is touched. The set follows what ARIA delivers for NetApp systems from
 * Active IQ (a summary, an as-built handover, a risk brief, capacity and efficiency, a security posture brief, data protection), in the terms of each
 * platform: for Pure Storage array, controller, blade, DirectFlash module, Purity//FA, pod, protection group, data reduction; for ONTAP cluster, node,
 * aggregate, SVM, SnapMirror.
 *
 * `systems` is the answer of GET /api/direct/fleet: [{source, collected_at, partial, api_version, facts}], optionally with `history` (daily summaries).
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

  const product = s => (s.facts.identity || {}).product || '';
  const UNIT = { FlashArray: 'array', FlashBlade: 'array', ONTAP: 'cluster', 'E-Series': 'array', StorageGRID: 'grid' };
  const unitWord = s => ({ FlashArray: 'array', FlashBlade: 'array', ONTAP: 'cluster', 'E-Series': 'array', StorageGRID: 'grid' }[product(s)] || 'system');
  const name = s => (s.facts.identity || {}).name || s.source.label;
  const osName = s => ({ FlashArray: 'Purity//FA', FlashBlade: 'Purity//FB', ONTAP: 'ONTAP', 'E-Series': 'SANtricity', StorageGRID: 'StorageGRID' }[product(s)] || 'Software');
  const cap = s => {
    const c = s.facts.capacity || {};
    return { total: c.capacity_tb != null ? c.capacity_tb : c.size_tb != null ? c.size_tb : c.total_tb, used: c.used_tb, pct: c.used_pct };
  };
  const findings = s => (s.facts.findings || []).map(f => Object.assign({ system: name(s), customer: s.source.customer, product: product(s) }, f));
  const allFindings = systems => [].concat(...systems.map(findings)).sort((a, b) => (SEV_RANK[a.severity] ?? 3) - (SEV_RANK[b.severity] ?? 3) || a.title.localeCompare(b.title));
  const header = (title, systems, opts) => {
    const cust = [...new Set(systems.map(s => s.source.customer).filter(Boolean))];
    const when = systems.map(s => s.collected_at).filter(Boolean).sort();
    return '# ' + title + '\n\n' + (opts.scope ? '**Scope:** ' + opts.scope + '\n\n' : '') +
      '**Basis:** read directly from ' + plural(systems.length, 'system') + (cust.length ? ' for ' + plural(cust.length, 'customer') : '') + ' through their own management APIs' +
      (when.length ? ', ' + day(when[0]) + (day(when[when.length - 1]) !== day(when[0]) ? ' to ' + day(when[when.length - 1]) : '') : '') + '. Read-only; nothing on the systems was changed.' +
      (opts.unreached ? ' ' + plural(opts.unreached, 'configured system was', 'configured systems were') + ' not reached and ' + (opts.unreached === 1 ? 'is' : 'are') + ' not included.' : '') + '\n\n';
  };
  const counts = systems => {
    const o = { critical: 0, high: 0, medium: 0, info: 0 };
    allFindings(systems).forEach(f => { const k = SEV_RANK[f.severity] === 0 ? 'high' : SEV_RANK[f.severity] === 1 ? 'medium' : 'info'; o[k]++; });
    return o;
  };

  // runway in days to 90% from the daily history of a system (needs at least a week of readings)
  function runway(s) {
    const h = (s.history || []).filter(d => d.used_tb != null && d.capacity_tb);
    if (h.length < 7) return null;
    const a = h[0], b = h[h.length - 1], days = (new Date(b.day) - new Date(a.day)) / 86400000;
    if (days < 6) return null;
    const rate = (b.used_tb - a.used_tb) / days;
    if (rate <= 0) return { perDay: rate, days: null };
    const left = b.capacity_tb * 0.9 - b.used_tb;
    return { perDay: rate, days: left <= 0 ? 0 : Math.round(left / rate) };
  }

  // ── the reports ──────────────────────────────────────────────────────────────────────────────────
  function summary(systems, opts) {
    const f = counts(systems), tot = systems.reduce((t, s) => t + (cap(s).total || 0), 0), used = systems.reduce((t, s) => t + (cap(s).used || 0), 0);
    const byProd = {}; systems.forEach(s => { byProd[product(s)] = (byProd[product(s)] || 0) + 1; });
    let o = header('Storage Estate Summary', systems, opts);
    o += '## Position\n\n';
    o += tbl(['Area', 'Where it stands'], [
      ['Estate', plural(systems.length, 'system') + ' (' + Object.entries(byProd).map(([k, v]) => v + ' ' + k).join(', ') + ')'],
      ['Capacity', nf(used) + ' TB used of ' + nf(tot) + ' TB' + (tot ? ' (' + nf(100 * used / tot) + '%)' : '') + '; ' + systems.filter(s => (cap(s).pct || 0) >= 80).length + ' at or above 80%'],
      ['Health', plural(f.high, 'high-severity finding') + ', ' + plural(f.medium, 'medium-severity finding') + ', ' + plural(f.info, 'item') + ' for information'],
      ['Alerts', plural(systems.reduce((t, s) => t + (((s.facts.alerts || {}).open) || ((s.facts.alerts || {}).active) || 0), 0), 'open alert')],
      ['Protection', plural(systems.reduce((t, s) => t + (((s.facts.protection || {}).replication_links || []).length + ((s.facts.protection || {}).relationships || []).length), 0), 'replication relationship')]]);
    const top = allFindings(systems).filter(x => SEV_RANK[x.severity] === 0).slice(0, 8);
    o += '## What needs attention\n\n' + (top.length ? top.map(x => '- **' + x.title + '** (' + x.system + (x.customer ? ', ' + x.customer : '') + ')' + (x.detail ? ': ' + x.detail : '')).join('\n') + '\n\n' : 'No high-severity finding was reported by the systems read.\n\n');
    o += '## By customer\n\n' + tbl(['Customer', 'Systems', 'Used (TB)', 'Capacity (TB)', 'High', 'Medium'], Object.entries(systems.reduce((m, s) => { const k = s.source.customer || '(none)'; (m[k] = m[k] || []).push(s); return m; }, {})).map(([k, v]) => [k, v.length, nf(v.reduce((t, s) => t + (cap(s).used || 0), 0)), nf(v.reduce((t, s) => t + (cap(s).total || 0), 0)), counts(v).high, counts(v).medium]));
    return o;
  }

  function handover(systems, opts) {
    let o = header('Account Handover and Transition Brief', systems, opts);
    o += '## Systems\n\n' + tbl(['System', 'Type', 'Model', 'Software', 'Customer', 'Site', 'Capacity (TB)', 'Used (TB)', 'Used %'], systems.map(s => {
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
      if (f.volumes && f.volumes.largest) o += '**Largest volumes**\n\n' + tbl(['Volume', 'SVM', 'Used (GB)', 'Size (GB)'], f.volumes.largest.map(v => [v.name, v.svm, nf(v.used_gb), nf(v.size_gb)]));
      if (f.inventory && f.inventory.volumes_largest) o += '**Largest volumes**\n\n' + tbl(['Volume', 'Physical (TB)', 'Provisioned (TB)', 'Reduction'], f.inventory.volumes_largest.map(v => [v.name, nf(v.physical_tb, 2), nf(v.provisioned_tb, 2), v.reduction]));
    });
    return o;
  }

  function risk(systems, opts) {
    const fs = allFindings(systems), groups = {};
    fs.forEach(x => { const k = x.severity + '|' + x.title; (groups[k] = groups[k] || { sev: x.severity, title: x.title, items: [] }).items.push(x); });
    let o = header('Risk and Remediation Brief', systems, opts);
    const c = counts(systems);
    o += plural(fs.length, 'finding') + ' across ' + plural(systems.length, 'system') + ' (' + c.high + ' high, ' + c.medium + ' medium, ' + c.info + ' for information). Each finding is what the system itself reports; the command that shows it is given where there is one.\n\n';
    o += '## Findings by issue\n\n';
    Object.values(groups).sort((a, b) => (SEV_RANK[a.sev] ?? 3) - (SEV_RANK[b.sev] ?? 3) || b.items.length - a.items.length).forEach((g, i) => {
      const cmds = [...new Set(g.items.map(x => x.command).filter(Boolean))];
      o += '### ' + (i + 1) + '. [' + (SEV_LABEL[g.sev] || g.sev).toUpperCase() + '] ' + g.title + '\n\n**Affected:** ' + plural(g.items.length, UNIT[g.items[0].product] || 'system') + ': ' + g.items.map(x => x.system + (x.detail ? ' (' + x.detail + ')' : '')).slice(0, 12).join('; ') + (g.items.length > 12 ? '; and ' + (g.items.length - 12) + ' more' : '') + '\n\n' + (cmds.length ? '**Check:** `' + cmds[0] + '`\n\n' : '');
    });
    o += '## By system\n\n' + tbl(['System', 'Customer', 'High', 'Medium', 'Information'], systems.map(s => { const k = counts([s]); return [name(s), s.source.customer, k.high, k.medium, k.info]; }));
    return o;
  }

  function capacity(systems, opts) {
    let o = header('Capacity and Efficiency Report', systems, opts);
    o += '## Capacity\n\n' + tbl(['System', 'Type', 'Capacity (TB)', 'Used (TB)', 'Used %', 'Data reduction', 'Growth (TB/day)', 'Days to 90%'], systems.map(s => {
      const c = cap(s), cp = s.facts.capacity || {}, r = runway(s);
      return [name(s), product(s), nf(c.total), nf(c.used), c.pct != null ? nf(c.pct) + '%' : '–', cp.data_reduction ? nf(cp.data_reduction, 1) + ':1' : '–', r ? nf(r.perDay, 3) : 'needs a week of readings', r ? (r.days == null ? 'not growing' : r.days) : '–'];
    }));
    o += 'Growth and days to 90% are worked out from the daily readings ARIA keeps for each system, so they appear after a week of collection.\n\n';
    const perf = systems.filter(s => s.facts.performance);
    if (perf.length) o += '## Performance at the last reading\n\n' + tbl(['System', 'Read IOPS', 'Write IOPS', 'Read latency (ms)', 'Write latency (ms)', 'IOPS', 'Latency (ms)'], perf.map(s => { const p = s.facts.performance; return [name(s), p.read_iops, p.write_iops, p.read_latency_ms, p.write_latency_ms, p.iops_total, p.latency_ms]; }));
    const hot = systems.filter(s => (cap(s).pct || 0) >= 80);
    o += '## Systems at or above 80% used\n\n' + (hot.length ? hot.map(s => '- ' + name(s) + ': ' + nf(cap(s).pct) + '% of ' + nf(cap(s).total) + ' TB').join('\n') + '\n\n' : 'None.\n\n');
    return o;
  }

  function security(systems, opts) {
    const ids = /certificate|admin|directory|audit|smb|nfs|anonymous|mav|ntp|dns|snmp|autosupport|token|license/i;
    const fs = allFindings(systems).filter(x => ids.test(x.id || '') || ids.test(x.title));
    let o = header('Security Posture Brief', systems, opts);
    o += 'Configuration read from the systems themselves: certificates, administrators, directory services, protocol security settings, audit and time. It covers what the APIs report; it is not a penetration test.\n\n';
    o += '## Findings\n\n' + (fs.length ? tbl(['Severity', 'System', 'Customer', 'Finding', 'Detail'], fs.map(x => [SEV_LABEL[x.severity] || x.severity, x.system, x.customer, x.title, x.detail])) : 'No security-configuration finding was reported by the systems read.\n\n');
    o += '## Certificates\n\n' + tbl(['System', 'Certificate', 'Days left'], [].concat(...systems.map(s => (((s.facts.security || {}).certificates) || []).map(c => [name(s), c.name + (c.svm ? ' (' + c.svm + ')' : ''), c.days_left]))).filter(r => r[2] != null).sort((a, b) => a[2] - b[2]).slice(0, 60));
    const svms = [].concat(...systems.map(s => (s.facts.svms || []).filter(v => v.cifs).map(v => [name(s), v.name, v.cifs.smb_signing, v.cifs.smb_encryption, v.cifs.smb1 ? 'enabled' : 'off', v.audit_enabled])));
    if (svms.length) o += '## CIFS settings by SVM\n\n' + tbl(['Cluster', 'SVM', 'Signing required', 'Encryption', 'SMB1', 'Audit'], svms);
    return o;
  }

  function protection(systems, opts) {
    let o = header('Data Protection Report', systems, opts);
    const rep = [].concat(...systems.map(s => (((s.facts.protection || {}).replication_links) || []).map(l => [name(s), l.remote, l.type, l.status])));
    const sm = [].concat(...systems.map(s => (((s.facts.protection || {}).relationships) || []).map(r => [name(s), r.source, r.destination, r.policy, r.state, r.healthy, r.lag_hours != null ? r.lag_hours + ' h' : '–'])));
    o += '## Replication connections\n\n' + (rep.length ? tbl(['System', 'Remote', 'Type', 'Status'], rep) : 'None reported.\n\n');
    if (sm.length) o += '## SnapMirror relationships\n\n' + tbl(['Cluster', 'Source', 'Destination', 'Policy', 'State', 'Healthy', 'Lag'], sm);
    const pods = [].concat(...systems.map(s => (((s.facts.protection || {}).pods) || []).map(p => [name(s), p.name, (p.status || []).join(' / '), p.mediator_status, p.promotion])));
    if (pods.length) o += '## Pods\n\n' + tbl(['Array', 'Pod', 'Member status', 'Mediator', 'Promotion'], pods);
    const pgs = [].concat(...systems.map(s => (((s.facts.protection || {}).protection_groups) || []).map(p => [name(s), p.name, p.targets, p.volumes])));
    if (pgs.length) o += '## Protection groups\n\n' + tbl(['Array', 'Protection group', 'Targets', 'Volumes'], pgs);
    const unprot = [].concat(...systems.map(s => (((s.facts.volumes || {}).no_snapshot_policy) || []).map(v => [name(s), v.svm, v.name])));
    if (unprot.length) o += '## Volumes with no snapshot policy\n\n' + tbl(['Cluster', 'SVM', 'Volume'], unprot.slice(0, 200));
    return o;
  }

  const KINDS = { summary: ['Storage Estate Summary', summary], handover: ['Account Handover and Transition Brief', handover], risk: ['Risk and Remediation Brief', risk], capacity: ['Capacity and Efficiency Report', capacity],
    security: ['Security Posture Brief', security], protection: ['Data Protection Report', protection] };
  root.DirectDocs = { kinds: Object.entries(KINDS).map(([k, v]) => ({ key: k, title: v[0] })), build(kind, systems, opts) { const k = KINDS[kind]; if (!k) throw new Error('no such report: ' + kind); return k[1](systems || [], opts || {}); }, runway };
  if (typeof module !== 'undefined' && module.exports) module.exports = root.DirectDocs;
})(typeof window !== 'undefined' ? window : globalThis);
