/* AutoTAM "Systems Direct" view: the estate that was read directly (Pure Storage arrays, Pure1, and NetApp systems read through their own APIs), shown next to
 * what Active IQ reports for the same customers.
 *
 * Additive: it adds one navigation page and a cache of the collected data (window.DirectFleet) that the deliverables use for their appendix. It reads
 * /api/direct/fleet and /api/direct/status (in demo mode the demo shim answers those) and changes nothing in the existing views or in state.systems.
 * Depends on direct_docs.js (the same numbers and the same vendor terms as the reports).
 */
(function () {
  'use strict';
  const FLEET = { systems: [], sources: [], loaded: false, mode: null, at: 0, promise: null };
  const V = { vendor: '', customer: '', open: null, sort: null, dir: 1 };
  const DD = () => window.DirectDocs;
  const nf = (n, d) => n == null || isNaN(n) ? '–' : Number(n).toLocaleString('en-US', { maximumFractionDigits: d == null ? 1 : d });
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  function el(tag, attrs, kids) {
    const e = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => { if (v === false || v == null) return; if (k === 'text') e.textContent = v; else if (k === 'html') e.innerHTML = v; else if (k.startsWith('on')) e[k] = v; else e.setAttribute(k, v); });
    (kids || []).forEach(c => e.appendChild(typeof c === 'string' ? document.createTextNode(c) : c));
    return e;
  }
  const isMock = () => { try { return !!(window.state && state.mockMode); } catch (e) { return false; } };

  // ── the data ──────────────────────────────────────────────────────────────────────────────────────────────
  async function fetchJson(path) {
    const r = await fetch(path, { cache: 'no-store' });
    if (!r.ok) return null;
    try { return await r.json(); } catch (e) { return null; }
  }
  function load(force) {
    if (FLEET.promise && !force && FLEET.mode === isMock()) return FLEET.promise;
    FLEET.mode = isMock();
    FLEET.promise = (async () => {
      try {
        const [f, s] = await Promise.all([fetchJson('/api/direct/fleet'), fetchJson('/api/direct/status')]);
        FLEET.systems = f && Array.isArray(f.systems) ? f.systems : [];
        FLEET.sources = s && Array.isArray(s.sources) ? s.sources : [];
        FLEET.dark = !!(s && s.dark_site && s.dark_site.enabled);   // dark site mode: the direct reads stand in for Active IQ
        try { if (typeof state !== 'undefined') state.darkSite = FLEET.dark; if (typeof _darkGreyPlanTabs === 'function') _darkGreyPlanTabs(); } catch (e) { /* cosmetic */ }
      } catch (e) { FLEET.systems = []; FLEET.sources = []; }
      FLEET.loaded = true; FLEET.at = Date.now();
      try { if (window.DirectAdapter && DirectAdapter.merge() && typeof refreshUIState === 'function') refreshUIState(); } catch (e) { /* direct-only mode is optional */ }   // no Active IQ system: the direct reads stand in for them
      const nav = document.getElementById('navDirect');   // the page exists only once something has been configured or read
      if (nav) { const any = FLEET.systems.length || FLEET.sources.length; nav.style.display = any ? '' : 'none'; if (!any && nav.classList.contains('active') && window.switchTab) switchTab('overview'); }
      return FLEET;
    })();
    return FLEET.promise;
  }
  // Called often and cheaply: reloads when the mode changed or the copy is older than a minute.
  function ensure() { if (!FLEET.promise || FLEET.mode !== isMock() || Date.now() - FLEET.at > 60000) load(true); return FLEET.promise; }
  // The directly collected systems for a set of customer names (or all), one entry per system.
  function forCustomers(names) {
    const set = names && names.length ? new Set(names) : null;
    return DD() ? DD().dedupe(FLEET.systems.filter(s => !set || set.has(s.source.customer))) : [];
  }

  // ── Pure Storage arrays inside the Technical Audit, Support & Ops and Value & ROI tabs ─────────────────────────
  // One card at the end of each tab, in orange (NetApp stays blue). It exists only when the customers in view have a Pure array read directly; otherwise nothing is added.
  const PURE_ORANGE = '#f97316';
  function pureRows(customers) {
    return forCustomers(customers).filter(s => /^Flash(Array|Blade)$/.test(((s.facts || {}).identity || {}).product || '')).map(s => ({ s, m: DD().metrics(s) }));
  }
  const cust = r => esc(r.m.customer || '') + '<div class="dv-sub">' + esc(r.m.site || '') + '</div>';
  const PURE_COLS = {
    tam: [['Array', r => '<b>' + esc(r.m.name) + '</b>'], ['Customer / site', cust], ['Model', r => esc((r.m.product || '') + ' ' + (r.m.model || ''))],
      ['Purity release', r => esc(r.m.release || '–')], ['Findings (high / medium)', r => r.m.high + ' / ' + r.m.medium], ['Alerts', r => nf(r.m.alerts, 0)],
      ['Read', r => esc(String(r.m.collected_at || '').slice(0, 16).replace('T', ' ')) + (r.m.partial ? ' (partial)' : '')]],
    sam: [['Array', r => '<b>' + esc(r.m.name) + '</b>'], ['Customer / site', cust],
      ['Support contract', r => { const c = (r.m.extra || {}).support_contract; return c ? esc((c.description || 'Contract') + ', ends ' + (c.ends || '–') + (c.days_left != null ? ' (' + c.days_left + ' d)' : '')) : '–'; }],
      ['Phone home', r => { const e = r.m.extra || {}; return e.support ? (e.support.phone_home ? 'on' : '<span style="color:var(--status-warning);">off</span>') + (e.support.remote_assist ? ', Remote Assist open' : '') : '–'; }],
      ['Open alerts', r => nf(r.m.alerts, 0)], ['Findings (high / medium)', r => r.m.high + ' / ' + r.m.medium]],
    csm: [['Array', r => '<b>' + esc(r.m.name) + '</b>'], ['Customer / site', cust],
      ['Capacity used', r => r.m.pct == null ? '–' : nf(r.m.pct, 0) + '% of ' + nf(r.m.total, 0) + ' TB'],
      ['Data reduction', r => { const c = (r.s.facts || {}).capacity || {}; return c.data_reduction ? nf(c.data_reduction, 1) + ' : 1' : '–'; }],
      ['Runway', r => r.m.runway && r.m.runway.days === 0 ? 'at the limit' : r.m.runway && r.m.runway.days != null ? r.m.runway.days + ' d' : r.m.runway ? 'not growing' : '–'],
      ['Replica links', r => { const l = (r.m.extra || {}).replica_links; return l ? l.length + (l.some(x => x.lag_seconds != null) ? ', worst lag ' + nf(Math.max.apply(null, l.map(x => x.lag_seconds || 0)), 0) + ' s' : '') : '–'; }],
      ['Snapshot policies', r => { const p = (r.m.extra || {}).policies; return p ? p.length + ' (' + p.filter(x => x.enabled !== false).length + ' enabled)' : '–'; }]]
  };
  const PURE_TITLE = { tam: 'Pure Storage arrays (read directly)', sam: 'Pure Storage support and alerts (read directly)', csm: 'Pure Storage capacity, efficiency and protection (read directly)' };
  function mountCard(tabId, kind, customers) {
    const tab = document.getElementById(tabId); if (!tab) return;
    const old = document.getElementById('dvPure_' + kind); if (old) old.remove();
    let rows = []; try { rows = pureRows(customers); } catch (e) { rows = []; }
    if (!rows.length) return;
    const cols = PURE_COLS[kind], id = '#dvPure_' + kind;
    const css = '<style>' + id + ' .dv-sub{color:var(--text-muted);font-size:0.68rem;}' + id + ' td,' + id + ' th{padding:7px 10px;text-align:left;}</style>';
    const head = cols.map(c => '<th style="font-weight:600;color:var(--text-secondary);">' + esc(c[0]) + '</th>').join('');
    const body = rows.map(r => '<tr style="border-bottom:1px solid var(--wa-50);cursor:pointer;" data-n="' + encodeURIComponent(r.m.name) + '" data-c="' + encodeURIComponent(r.m.customer || '') + '" onclick="DirectFleet.openSystem(decodeURIComponent(this.dataset.n), decodeURIComponent(this.dataset.c))" title="Open on the Systems Direct page">' + cols.map(c => '<td>' + c[1](r) + '</td>').join('') + '</tr>').join('');
    tab.appendChild(el('div', { id: 'dvPure_' + kind, class: 'card', style: 'margin-top:24px;padding:20px;border:2px solid rgba(249,115,22,0.6);background:rgba(249,115,22,0.04);',
      html: css + '<div style="font-weight:700;color:' + PURE_ORANGE + ';margin-bottom:10px;">' + esc(PURE_TITLE[kind]) + ' <span style="font-weight:500;color:var(--text-muted);font-size:0.75rem;">(' + rows.length + ' array' + (rows.length !== 1 ? 's' : '') + ', not part of the Active IQ figures above)</span></div><div style="overflow-x:auto;"><table style="width:100%;border-collapse:collapse;font-size:0.78rem;"><thead><tr style="text-align:left;border-bottom:1px solid var(--border-color);">' + head + '</tr></thead><tbody>' + body + '</tbody></table></div>' }));
    sortable(document.querySelector('#dvPure_' + kind + ' table'));
  }
  // Opens the Systems Direct page with one system's detail showing (used by the Technical Audit node strip).
  function openSystem(name, customer) { V.vendor = ''; V.customer = ''; V.open = name + '|' + customer; if (window.switchTab) switchTab('direct'); }
  window.DirectFleet = { mountCard, openSystem, get systems() { return FLEET.systems; }, get sources() { return FLEET.sources; }, get loaded() { return FLEET.loaded; }, get dark() { return !!FLEET.dark; }, load, ensure, forCustomers };

  // ── the page ──────────────────────────────────────────────────────────────────────────────────────────────
  const rel = v => { const m = String(v || '').match(/9\.\d+(?:\.\d+)?(?:P\d+)?/); return m ? m[0] : String(v || ''); };
  function chip(text, color) { return el('span', { style: 'display:inline-block;padding:1px 8px;border-radius:10px;font-size:0.68rem;font-weight:700;color:#0b1220;background:' + color + ';', text }); }
  const SEV = { critical: 'var(--status-critical)', high: 'var(--status-critical)', warning: 'var(--status-warning)', medium: 'var(--status-warning)', info: 'var(--accent-cyan)' };
  function kpi(label, value, sub, color) {
    return el('div', { class: 'card', style: 'padding:14px 18px;min-width:130px;flex:1;' }, [el('div', { style: 'font-size:0.7rem;text-transform:uppercase;letter-spacing:0.5px;color:var(--text-muted);font-weight:700;', text: label }),
      el('div', { style: 'font-size:1.6rem;font-weight:700;' + (color ? 'color:' + color + ';' : ''), text: String(value) }), el('div', { style: 'font-size:0.72rem;color:var(--text-muted);', text: sub || '' })]);
  }
  function bar(pct) {
    const p = Math.max(0, Math.min(100, pct || 0)), c = p >= 90 ? 'var(--status-critical)' : p >= 80 ? 'var(--status-warning)' : 'var(--status-normal)';
    return el('div', { style: 'display:flex;align-items:center;gap:6px;min-width:120px;' }, [el('div', { style: 'flex:1;height:8px;border-radius:4px;background:var(--wa-30);overflow:hidden;' }, [el('div', { style: 'height:100%;width:' + p + '%;background:' + c + ';' })]),
      el('span', { style: 'font-size:0.72rem;width:38px;text-align:right;', text: pct == null ? '–' : nf(pct, 0) + '%' })]);
  }
  const th = x => el('th', { style: 'text-align:left;padding:6px 8px;border-bottom:2px solid var(--border-color);color:var(--accent-cyan);font-size:0.7rem;white-space:nowrap;', text: x });
  // Makes any plain table sortable: a click on a heading sorts by that column (numbers as numbers), a second click reverses. Used on every table of this page and its cards.
  function sortable(t) {
    const head = t.querySelector('thead tr'), body = t.querySelector('tbody');
    if (!head || !body) return t;
    const val = c => { const x = (c ? c.textContent : '').trim(), n = parseFloat(x.replace(/,/g, '')); return x !== '' && !isNaN(n) && /^[-+]?[0-9][0-9,]*(\.[0-9]+)?/.test(x) ? n : x.toLowerCase(); };
    [].forEach.call(head.children, (h, i) => {
      const base = h.textContent; h.style.cursor = 'pointer'; h.style.userSelect = 'none'; h.title = 'Sort by ' + base.toLowerCase();
      h.onclick = () => {
        const dir = h.dataset.dir === '1' ? -1 : 1;
        [].forEach.call(head.children, o => { o.dataset.dir = ''; o.textContent = o.dataset.base || o.textContent.replace(/ [\u25B2\u25BC]$/, ''); });
        h.dataset.dir = String(dir); h.textContent = base + (dir > 0 ? ' \u25B2' : ' \u25BC');
        const rows = [].slice.call(body.children).filter(r => r.children.length === head.children.length);
        const blank = c => { const x = (c ? c.textContent : '').trim(); return x === '' || x === '–'; };
        rows.sort((a, b) => { const x = val(a.children[i]), y = val(b.children[i]); if (blank(a.children[i]) !== blank(b.children[i])) return blank(a.children[i]) ? 1 : -1; return (typeof x === typeof y ? (x < y ? -1 : x > y ? 1 : 0) : typeof x === 'number' ? -1 : 1) * dir; });
        rows.forEach(r => body.appendChild(r));
      };
      h.dataset.base = base;
    });
    return t;
  }
  const td = (kids, style) => el('td', { style: 'padding:6px 8px;' + (style || '') }, [].concat(kids));

  function spark(series) {
    const pts = (series || []).map(d => 100 * d.used_tb / d.capacity_tb).filter(v => isFinite(v));
    if (pts.length < 3) return el('span', { style: 'color:var(--text-muted);', text: '–' });
    const lo = Math.min.apply(null, pts), hi = Math.max.apply(null, pts), w = 84, h = 22, span = Math.max(hi - lo, 1);
    const d = pts.map((v, i) => (i * w / (pts.length - 1)).toFixed(1) + ',' + (h - 2 - (v - lo) * (h - 4) / span).toFixed(1)).join(' ');
    return el('span', { title: nf(pts[0], 0) + '% to ' + nf(pts[pts.length - 1], 0) + '% over ' + pts.length + ' days', html: '<svg width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '"><polyline fill="none" stroke="var(--accent-cyan)" stroke-width="1.5" points="' + d + '"/></svg>' });
  }
  // What the systems reported beyond the core set, as small blocks in the detail of a system.
  function extraBlocks(m) {
    const e = m.extra || {}, out = [];
    const kv = (title, rows) => { rows = rows.filter(r => r[1] != null && r[1] !== ''); if (rows.length) out.push(el('div', { style: 'min-width:240px;flex:1;' }, [el('div', { style: 'font-weight:700;margin-bottom:4px;', text: title })].concat(rows.map(r => el('div', { style: 'font-size:0.76rem;padding:1px 0;' }, [el('span', { style: 'color:var(--text-muted);', text: r[0] + ': ' }), String(r[1])]))))); };
    const yn = v => v == null ? null : v ? 'yes' : 'no', list = a => a && a.length ? a.join(', ') : 'none';
    if (e.support_contract) kv('Support contract (Pure1)', [['Plan', e.support_contract.description], ['Ends', e.support_contract.ends], ['Days left', e.support_contract.days_left]]);
    if (e.support || e.notify) kv('Support and notification', [['Phone home', e.support && yn(e.support.phone_home)], ['Remote Assist', e.support && (e.support.remote_assist ? 'open' : 'closed')], ['Syslog', e.notify && list(e.notify.syslog_servers)], ['Alert recipients', e.notify && list((e.notify.alert_watchers || []).map(w => w.name))], ['SNMP', e.notify && list((e.notify.snmp_managers || []).map(w => w.host || w.name))]]);
    if (e.upgrade_history) kv('Software upgrade history', e.upgrade_history.slice(0, 4).map(h => [h.start || '', h.from + ' to ' + h.to + ' (' + h.state + ')']));
    if (e.shelves) kv('Shelves', [['Shelves', e.shelves.length], ['Not normal', e.shelves.filter(s => s.modules_not_ok).length]]);
    if (e.switches) kv('Switches', e.switches.map(s => [s.name, (s.model || '') + ' ' + (s.version || '')]));
    if (e.replica_links) kv('Replica links', e.replica_links.map(l => [(l.local || '') + ' to ' + (l.remote_array || l.remote || ''), (l.status || '') + (l.lag_seconds != null ? ', lag ' + nf(l.lag_seconds, 0) + ' s' : '')]));
    if (e.policies) kv('Snapshot policies', [['Policies', e.policies.length], ['Enabled', e.policies.filter(p => p.enabled !== false).length]]);
    if (e.export_policies) kv('NFS exports', [['Export policies', e.export_policies.policies], ['Open to every client', e.export_policies.open_to_all.length]]);
    if (e.ssh) kv('SSH', [['Older algorithms', list(e.ssh.weak)]]);
    if (e.autosupport_messages) kv('AutoSupport delivery', [['Recent', e.autosupport_messages.recent], ['Not delivered', e.autosupport_messages.not_delivered]]);
    if (e.controllers) kv('Controllers', e.controllers.map(c => [c.label, (c.firmware || '') + (c.nvsram ? ' / ' + c.nvsram : '')]));
    if (e.drive_firmware) kv('Drive firmware', e.drive_firmware.map(d => [d.product + ' ' + d.firmware, d.count + ' drives']));
    if (e.ilm) kv('ILM', [['Policies', (e.ilm.policies || []).map(p => p.name).join(', ')], ['Rules', e.ilm.rules]]);
    const a = m.analysis || {};
    if (a.host_connectivity) kv('Host paths', [['Hosts', a.host_connectivity.total], ['Not redundant', a.host_connectivity.problems.length ? a.host_connectivity.problems.slice(0, 4).map(h => h.name + ' (' + h.state + ')').join(', ') + (a.host_connectivity.problems.length > 4 ? ' and ' + (a.host_connectivity.problems.length - 4) + ' more' : '') : 'none']]);
    if (a.protection) kv('SafeMode and snapshots', [['SafeMode', a.protection.safemode == null ? null : a.protection.safemode ? 'on' : 'off'], ['Protection groups', a.protection.groups_total], ['Retention-locked groups', a.protection.retention_locked],
      ['Volumes in no group or policy', a.protection.volumes_unprotected], ['Newest snapshot', (a.protection.groups || []).filter(g => g.last_snapshot_age_s != null).map(g => g.name + ' ' + Math.round(g.last_snapshot_age_s / 3600 * 10) / 10 + ' h').slice(0, 3).join(', ')]]);
    if (a.volumes) kv('Space held', [['Volumes connected to no host', a.volumes.not_connected != null ? a.volumes.not_connected + ' (' + nf(a.volumes.not_connected_physical_tb, 2) + ' TB)' : null], ['Destroyed volumes', a.volumes.destroyed ? a.volumes.destroyed + ' (' + nf(a.volumes.destroyed_physical_tb, 2) + ' TB)' : null],
      ['Lowest reduction', (a.volumes.least_reduced || []).slice(0, 2).map(v => v.name + ' ' + nf(v.reduction, 1) + ':1').join(', ')]]);
    if (a.settings) kv('Array settings', [['Time servers', a.settings.ntp_servers ? (a.settings.ntp_servers.length ? a.settings.ntp_servers.join(', ') : 'none') : null], ['Encryption at rest', a.settings.encryption_at_rest == null ? null : a.settings.encryption_at_rest ? 'on' : 'off'],
      ['Eradication delay', a.settings.eradication_delay_days != null ? a.settings.eradication_delay_days + ' d' : null], ['Parity', a.settings.parity != null ? nf(100 * a.settings.parity, 1) + '%' : null]]);
    if (a.hot_volumes && a.hot_volumes.busiest.length) kv('Busiest volumes', a.hot_volumes.busiest.slice(0, 4).map(v => [v.name, nf(v.iops, 0) + ' IOPS, ' + v.read_ms + ' ms read']));
    if (a.fs_snapshots) kv('File-system snapshots', [['Snapshots read', a.fs_snapshots.total], ['File systems with none', (a.fs_snapshots.without_snapshots || []).length ? a.fs_snapshots.without_snapshots.slice(0, 3).join(', ') + ((a.fs_snapshots.without_snapshots || []).length > 3 ? ' and more' : '') : 'none']]);
    if (a.quotas) kv('Quotas', [['Quotas', a.quotas.total], ['At 90% or more', a.quotas.near_limit.length ? a.quotas.near_limit.slice(0, 3).map(q => q.name + ' (' + q.used_pct + '%)').join(', ') : 'none']]);
    if (a.access_keys) kv('Object access keys', [['Keys', a.access_keys.total], ['Older than a year', a.access_keys.older_than_year.length]]);
    if (a.subscription) kv('Subscription', [['Service', (a.subscription.services || []).join(', ')], ['Assets', a.subscription.assets]]);
    if (a.licences) { const soon = a.licences.filter(l => l.days_left != null && l.days_left <= 60); kv('Licences', [['Read', a.licences.length], ['Expired or ending within 60 days', soon.length ? soon.slice(0, 3).map(l => l.name + ' (' + l.days_left + ' d)').join(', ') : 'none']]); }
    if (a.spares) { const none = a.spares.filter(r => r.aggregate > 0 && !r.spare && !r.shared); kv('Spare drives', [['Node and type groups', a.spares.length], ['With no spare', none.length ? none.slice(0, 3).map(r => r.node + ' ' + r.type).join(', ') : 'none']]); }
    if (a.volume_analysis) { const v = a.volume_analysis; kv('Volume analysis', [['Data volumes', v.data_volumes], ['Inodes at 80% or more', (v.inodes_80 || []).length], ['Snapshots above reserve', (v.snapshots_over_reserve || []).length], ['No compression or dedupe', v.no_efficiency_count || 0], ['With a QoS policy', v.with_qos_policy || 0]]); }
    if (a.fc_ports) kv('Fibre Channel ports', [['Ports', a.fc_ports.length], ['Not online', a.fc_ports.filter(p => p.enabled !== false && String(p.state).toLowerCase() !== 'online').length]]);
    if (a.qos_policies) kv('QoS policies', a.qos_policies.slice(0, 4).map(p => [p.name, (p.kind || '') + ', ' + (p.objects != null ? p.objects : 0) + ' objects']));
    if (a.family === 'ontap' && a.drive_firmware) kv('Drive firmware (by model)', a.drive_firmware.slice(0, 4).map(d => [d.model + ' ' + d.firmware, d.drives + ' drives']));
    if (a.ems_by_message) kv('Recent error events', a.ems_by_message.slice(0, 4).map(e => [e.name, e.count + 'x']));
    if (e.identity_source) kv('Identity source', [['Type', e.identity_source.type], ['Host', e.identity_source.host]]);
    return out.length ? el('div', { style: 'display:flex;gap:18px;flex-wrap:wrap;margin-top:10px;padding-top:8px;border-top:1px solid var(--wa-50);' }, out) : null;
  }

  function customers() {
    const c = new Set(FLEET.systems.map(s => s.source.customer).filter(Boolean));
    try { (state.systems || []).forEach(s => s.customerName && c.add(s.customerName)); } catch (e) { /* none */ }
    return [...c].sort();
  }
  function inScope(s) {
    if (V.customer && s.source.customer !== V.customer) return false;
    if (V.vendor && DD().family(s) !== V.vendor) return false;
    if (V.scope) { const n = String(DD().name(s) || '').toLowerCase(), sn = String((s.identity && s.identity.serial) || s.serial || '').toLowerCase(); if (!V.scope.has(n) && !(sn && V.scope.has(sn))) return false; }   // a subgroup or watchlist is on: only its systems
    return true;
  }

  function header(root) {
    const names = { '': 'All systems', pure: 'Pure Storage', netapp: 'NetApp' };
    const tabs = el('div', { style: 'display:flex;gap:6px;' }, ['', 'pure', 'netapp'].map(f => el('button', { type: 'button', class: 'action-btn' + (V.vendor === f ? '' : ' secondary'), style: 'font-size:0.76rem;padding:6px 16px;', text: names[f],
      onclick: () => { V.vendor = f; V.open = null; render(); } })));
    const sel = el('select', { class: 'form-input', style: 'padding:8px 14px;border-radius:var(--radius-sm);font-weight:600;min-width:200px;background-color:var(--bg-card);', onchange: ev => { V.customer = ev.target.value; V.open = null; render(); } },
      [el('option', { value: '', text: 'All customers' })].concat(customers().map(c => el('option', Object.assign({ value: c, text: c }, V.customer === c ? { selected: 'selected' } : {})))));
    root.appendChild(el('div', { class: 'table-header-row', style: 'margin-bottom:16px;flex-wrap:wrap;gap:12px;' }, [el('div', {}, [el('h2', { style: 'font-weight:700;font-size:1.5rem;', text: 'Systems Direct' }),
      el('div', { style: 'font-size:0.8rem;color:var(--text-muted);margin-top:2px;', text: 'Systems read straight from their own management APIs and from Pure1, beside what Active IQ reports. Read-only.' + (isMock() ? ' Demo data.' : '') })]),
      el('div', { style: 'display:flex;gap:12px;align-items:center;flex-wrap:wrap;' }, [sel, tabs,
        el('button', { type: 'button', class: 'action-btn secondary', style: 'font-size:0.74rem;', text: 'Manage systems and reports', onclick: () => { switchTab('settings'); settingsShowPane('direct'); if (window.directUiOpen) directUiOpen(); } })])]));
  }

  function kpis(root, list, ms) {
    const total = ms.reduce((t, m) => t + (m.total || 0), 0), used = ms.reduce((t, m) => t + (m.used || 0), 0);
    const srcs = FLEET.sources.filter(x => (!V.customer || x.customer === V.customer) && (!V.vendor || ({ pure: 'pure', pure1: 'pure', ontap: 'netapp', santricity: 'netapp', storagegrid: 'netapp' }[x.vendor]) === V.vendor));
    const failed = srcs.filter(x => x.ok === 0).length, never = srcs.filter(x => x.ok == null).length;
    root.appendChild(el('div', { style: 'display:flex;gap:12px;flex-wrap:wrap;margin-bottom:16px;' }, [
      kpi('Systems read', ms.length, (n => n + (n === 1 ? ' customer' : ' customers'))(new Set(ms.map(m => m.customer)).size)),
      kpi('Capacity used', total ? nf(100 * used / total, 0) + '%' : '–', nf(used, 0) + ' of ' + nf(total, 0) + ' TB'),
      kpi('At or above 80%', ms.filter(m => (m.pct || 0) >= 80).length, 'systems', ms.some(m => (m.pct || 0) >= 90) ? 'var(--status-critical)' : ''),
      kpi('High findings', ms.reduce((t, m) => t + m.high, 0), ms.reduce((t, m) => t + m.medium, 0) + ' medium', ms.some(m => m.high) ? 'var(--status-critical)' : ''),
      kpi('Open alerts', ms.reduce((t, m) => t + (m.alerts || 0), 0), 'reported by the systems'),
      kpi('Not read', failed + never, failed + ' failed, ' + never + ' not read yet', failed ? 'var(--status-warning)' : '')]));
  }

  function estate(root, list, ms) {
    root.appendChild(el('h3', { style: 'font-size:1.05rem;margin:18px 0 8px;', text: 'Estate' }));
    if (!ms.length) { root.appendChild(el('div', { style: 'padding:16px;border:1px dashed var(--border-color);border-radius:8px;color:var(--text-muted);font-size:0.82rem;', text: FLEET.loaded ? 'Nothing has been read for this selection yet. Add systems under Settings > Direct collection.' : 'Loading…' })); return; }
    const t = el('table', { style: 'width:100%;border-collapse:collapse;font-size:0.78rem;' });
    // a click on a heading sorts by it, a second click reverses; the default order is the most findings, then the fullest
    const slope = m => { const p = (m.series || []).map(d => 100 * d.used_tb / d.capacity_tb).filter(v => isFinite(v)); return p.length > 2 ? p[p.length - 1] - p[0] : -Infinity; };
    const days = m => m.runway && m.runway.days != null ? m.runway.days : m.runway ? 1e9 : 2e9;
    const COLS = [['System', m => String(m.name || '').toLowerCase()], ['Customer / site', m => String((m.customer || '') + ' ' + (m.site || '')).toLowerCase()], ['Type and model', m => String((m.product || '') + ' ' + (m.model || '')).toLowerCase()],
      ['Software', m => String((m.os || '') + ' ' + (m.release || '')).toLowerCase()], ['Capacity used', m => m.pct == null ? -1 : m.pct], ['Trend', slope], ['Runway', days],
      ['Findings', m => m.high * 1000 + m.medium], ['Alerts', m => m.alerts || 0], ['Read by', m => String(m.via || '').toLowerCase()], ['Read', m => String(m.collected_at || '')]];
    const sth = (c, i) => { const on = V.sort === i, h = th(c[0] + (on ? (V.dir > 0 ? ' \u25B2' : ' \u25BC') : '')); h.style.cursor = 'pointer'; h.style.userSelect = 'none'; h.title = 'Sort by ' + c[0].toLowerCase(); h.onclick = () => { if (V.sort === i) V.dir = -V.dir; else { V.sort = i; V.dir = 1; } render(); }; return h; };
    t.appendChild(el('thead', {}, [el('tr', {}, COLS.map(sth))]));
    const tb = el('tbody'); t.appendChild(tb);
    if (V.sort == null) ms.sort((a, b) => b.high - a.high || (b.pct || 0) - (a.pct || 0));
    else { const f = COLS[V.sort][1]; ms.sort((a, b) => { const x = f(a), y = f(b); return (x < y ? -1 : x > y ? 1 : 0) * V.dir; }); }
    ms.forEach((m, i) => {
      const key = m.name + '|' + m.customer;
      const rw = m.runway && m.runway.days === 0 ? 'at the limit' : m.runway && m.runway.days != null ? m.runway.days + ' d' : m.runway ? 'not growing' : '–';
      const tr = el('tr', { style: 'border-bottom:1px solid var(--wa-50);cursor:pointer;', onclick: () => { V.open = V.open === key ? null : key; render(); } }, [
        td(el('b', { text: m.name })), td([m.customer || '–', el('div', { style: 'color:var(--text-muted);font-size:0.7rem;', text: m.site })]),
        td([m.product, el('div', { style: 'color:var(--text-muted);font-size:0.7rem;', text: m.model })]), td(m.os + ' ' + m.release), td(bar(m.pct), 'min-width:150px;'), td(spark(m.series)), td(rw),
        td([m.high ? chip(m.high + ' high', 'var(--status-critical)') : '', ' ', m.medium ? chip(m.medium + ' med', 'var(--status-warning)') : '', m.high || m.medium ? '' : el('span', { style: 'color:var(--text-muted);', text: 'none' })]),
        td(String(m.alerts || 0)), td(m.via), td(m.partial ? 'some data missing' : 'ok', m.partial ? 'color:var(--status-warning);' : 'color:var(--status-normal);')]);
      tb.appendChild(tr);
      if (V.open === key) {
        const box = el('td', { colspan: '11', style: 'padding:8px 12px 14px;background:var(--wa-10);' });
        const fs = m.findings.slice().sort((a, b) => (a.severity === 'info') - (b.severity === 'info'));
        box.appendChild(el('div', { style: 'font-weight:600;margin-bottom:6px;', text: fs.length ? fs.length + ' finding(s) from what the system reports' : 'No finding from what the system reports.' }));
        fs.slice(0, 60).forEach(f => box.appendChild(el('div', { style: 'padding:2px 0;' }, [chip(String(f.severity || 'info').toUpperCase(), SEV[f.severity] || 'var(--accent-cyan)'), ' ', el('b', { text: f.title || f.id }), f.detail ? el('span', { style: 'color:var(--text-secondary);', text: ' — ' + f.detail }) : ''])));
        const xb = extraBlocks(m); if (xb) box.appendChild(xb);
        tb.appendChild(el('tr', {}, [box]));
      }
    });
    root.appendChild(t);
  }

  // NetApp systems that Active IQ reports and that were also read directly: do the two agree?
  function coverage(root, list) {
    if (V.vendor === 'pure') return;
    const aiq = {};
    try { (state.systems || []).forEach(s => { if (V.customer && s.customerName !== V.customer) return; const k = (s.customerName + '|' + s.clusterName).toLowerCase(); (aiq[k] = aiq[k] || { customer: s.customerName, cluster: s.clusterName, platform: s.platform, version: s.ontapVersion, used: 0, usable: 0, nodes: 0 }); aiq[k].nodes++; aiq[k].usable = Math.max(aiq[k].usable, s.clusterUsableCapacityTB || 0); aiq[k].used = Math.max(aiq[k].used, s.clusterPhysicalUsedTB || 0); }); } catch (e) { /* none */ }
    const direct = list.filter(s => DD().family(s) === 'netapp');
    const rows = [], seen = new Set();
    Object.entries(aiq).forEach(([k, a]) => {
      const d = direct.find(s => (s.source.customer + '|' + DD().metrics(s).name).toLowerCase() === k);
      if (d) seen.add(d);
      const m = d ? DD().metrics(d) : null;
      const same = m && rel(m.release) === rel(a.version) || (m && !rel(a.version));
      rows.push({ customer: a.customer, name: a.cluster, aiqRel: a.version || '–', dRel: m ? rel(m.release) || '–' : '–', aiqUsed: a.used, dUsed: m ? m.used : null,
        status: !m ? 'Active IQ only' : same ? 'Both agree' : 'Releases differ', color: !m ? 'var(--text-muted)' : same ? 'var(--status-normal)' : 'var(--status-warning)' });
    });
    direct.filter(s => !seen.has(s)).forEach(s => { const m = DD().metrics(s); rows.push({ customer: m.customer, name: m.name, aiqRel: '–', dRel: rel(m.release) || m.release || '–', aiqUsed: null, dUsed: m.used, status: 'Direct only', color: 'var(--accent-cyan)' }); });
    if (!rows.length) return;
    rows.sort((a, b) => (a.status === 'Both agree') - (b.status === 'Both agree') || a.customer.localeCompare(b.customer) || a.name.localeCompare(b.name));
    const n = k => rows.filter(r => r.status === k).length;
    root.appendChild(el('h3', { style: 'font-size:1.05rem;margin:22px 0 4px;', text: 'NetApp: Active IQ and direct reads side by side' }));
    root.appendChild(el('div', { style: 'font-size:0.76rem;color:var(--text-muted);margin-bottom:8px;', text: n('Both agree') + ' agree, ' + n('Releases differ') + ' differ in release, ' + n('Active IQ only') + ' are not read directly yet, ' + n('Direct only') + ' are read directly but not in Active IQ.' }));
    const t = el('table', { style: 'width:100%;border-collapse:collapse;font-size:0.78rem;' });
    t.appendChild(el('thead', {}, [el('tr', {}, ['Cluster / system', 'Customer', 'Release (Active IQ)', 'Release (direct)', 'Used TB (Active IQ)', 'Used TB (direct)', 'State'].map(th))]));
    const tb = el('tbody'); t.appendChild(tb);
    rows.slice(0, 200).forEach(r => tb.appendChild(el('tr', { style: 'border-bottom:1px solid var(--wa-50);' }, [td(el('b', { text: r.name })), td(r.customer), td(r.aiqRel), td(r.dRel), td(nf(r.aiqUsed)), td(nf(r.dUsed)), td(el('span', { style: 'font-weight:600;color:' + r.color + ';', text: r.status }))])));
    sortable(t);
    root.appendChild(t);
  }

  function unread(root) {
    const bad = FLEET.sources.filter(x => (x.ok === 0 || x.ok == null) && (!V.customer || x.customer === V.customer) && (!V.vendor || ({ pure: 'pure', pure1: 'pure', ontap: 'netapp', santricity: 'netapp', storagegrid: 'netapp' }[x.vendor]) === V.vendor));
    if (!bad.length) return;
    root.appendChild(el('h3', { style: 'font-size:1.05rem;margin:22px 0 8px;', text: 'Configured but not read' }));
    const t = el('table', { style: 'width:100%;border-collapse:collapse;font-size:0.78rem;' });
    t.appendChild(el('thead', {}, [el('tr', {}, ['System', 'Customer / site', 'Type', 'Result'].map(th))]));
    const tb = el('tbody'); t.appendChild(tb);
    bad.forEach(x => tb.appendChild(el('tr', { style: 'border-bottom:1px solid var(--wa-50);' }, [td(el('b', { text: x.label })), td([x.customer, x.site].filter(Boolean).join(' / ')), td(x.vendor),
      td(el('span', { style: 'color:' + (x.ok === 0 ? 'var(--status-critical)' : 'var(--text-muted)') + ';font-weight:600;', text: x.ok === 0 ? (x.error_detail || x.error_kind || 'Failed') : 'Not read yet' }))])));
    sortable(t);
    root.appendChild(t);
  }

  function render() {
    const root = document.getElementById('directPageRoot'); if (!root) return;
    root.textContent = '';
    if (!DD()) { root.textContent = 'The reports module did not load.'; return; }
    header(root);
    const list = DD().dedupe(FLEET.systems.filter(inScope)), ms = list.map(DD().metrics);
    kpis(root, list, ms);
    estate(root, list, ms);
    coverage(root, list);
    unread(root);
  }
  window.renderDirectPage = function () {
    try { if (!V.customer && window.state && state.activeFilterType === 'CUSTOMER') V.customer = state.activeFilterValue || ''; } catch (e) { /* none */ }
    try { V.scope = null; if (window.state && (state.activeFilterType === 'GROUP' || state.activeFilterType === 'WATCHLIST')) { const g = (state.activeFilterType === 'GROUP' ? state.groups : state.watchlists).find(x => x.id === state.activeFilterValue); if (g) { const ser = new Set(g.systemSerials || []); V.scope = new Set(); (state.systems || []).forEach(x => { if (ser.has(x.serialNumber)) [x.serialNumber, x.systemName, x.clusterName, x.hostName].forEach(v => v && V.scope.add(String(v).toLowerCase())); }); } } } catch (e) { V.scope = null; }
    render();
    load(true).then(render);
  };
  window.addEventListener('load', () => { setTimeout(ensure, 2500); setInterval(ensure, 60000); });
})();
