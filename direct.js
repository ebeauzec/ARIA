/* AutoTAM direct collection: the Settings page for reading Pure Storage arrays and NetApp systems through their own APIs.
 *
 * Self-contained and additive: it adds one Settings pane ("Direct collection") and talks only to /api/direct/*. It changes nothing else in the page, and it
 * does nothing until the pane is opened. Administrators only (the server refuses everyone else). Secrets go in through the credential form and are never
 * shown again: the server returns only the names of credentials.
 */
(function () {
  'use strict';
  const API = '/api/direct';
  const VENDORS = { auto: 'Detect automatically (only the address is needed)', pure: 'Pure Storage (FlashArray / FlashBlade)', pure1: 'Pure1 (Pure Storage cloud, all arrays of the account)', ontap: 'NetApp ONTAP', santricity: 'NetApp E-Series (SANtricity)', storagegrid: 'NetApp StorageGRID' };
  const ERR_TEXT = {
    dns: 'The name does not resolve', refused: 'Connection refused', timeout: 'No answer in time', certificate: 'Certificate not trusted', tls: 'TLS failed', auth: 'Login refused',
    forbidden: 'Not allowed', 'api-too-old': 'API too old', 'not-supported': 'Not supported here', 'rate-limit': 'Slowed down', server: 'Array error', network: 'Network error',
    'bad-response': 'Unexpected answer', 'pin-mismatch': 'Certificate changed', 'unknown-array': 'Not the expected system', 'svm-scope': 'SVM address, use the cluster address', unsupported: 'No collector', internal: 'Collector error'
  };
  let state = { status: null, edit: null, open: null, poll: null, busy: false, vendor: '' };
  const FAMILY = { pure: 'pure', pure1: 'pure', ontap: 'netapp', santricity: 'netapp', storagegrid: 'netapp' };
  const FAMILY_NAME = { '': 'All systems', pure: 'Pure Storage', netapp: 'NetApp' };
  const inView = s => !state.vendor || FAMILY[s.vendor] === state.vendor;
  try { state.vendor = localStorage.getItem('aria_direct_vendor') || ''; } catch (e) { /* storage unavailable */ }

  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
  function el(tag, attrs, kids) {
    const e = document.createElement(tag);
    if (tag === 'select' || tag === 'textarea' || (tag === 'input' && !['checkbox', 'file', 'radio'].includes(attrs && attrs.type))) e.className = 'form-input';   // the same field style as the rest of Settings
    Object.entries(attrs || {}).forEach(([k, v]) => { if (k === 'text') e.textContent = v; else if (k === 'html') e.innerHTML = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (v !== false && v != null) e.setAttribute(k, v === true ? '' : v); });
    (kids || []).forEach(c => e.appendChild(typeof c === 'string' ? document.createTextNode(c) : c));
    return e;
  }
  async function call(method, path, body) {
    const r = await fetch(API + path, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body ? JSON.stringify(body) : undefined, cache: 'no-store' });
    const ct = r.headers.get('Content-Type') || '';
    const data = ct.includes('json') ? await r.json() : await r.text();
    if (r.status === 403) throw new Error('Administrators only');
    if (method !== 'GET' && r.ok && window.DirectFleet) DirectFleet.load(true);   // the Systems Direct page appears or disappears with the configured systems
    return { status: r.status, data };
  }
  const root = () => document.getElementById('directRoot');
  const when = iso => { if (!iso) return 'never'; const d = new Date(iso); const m = Math.round((Date.now() - d.getTime()) / 60000); return m < 1 ? 'just now' : m < 90 ? m + ' min ago' : m < 2880 ? Math.round(m / 60) + ' h ago' : Math.round(m / 1440) + ' days ago'; };
  const btn = (text, fn, cls, title, small) => el('button', { class: 'action-btn' + (cls ? ' ' + cls : ''), style: small ? 'font-size:0.72rem;padding:4px 10px;' : 'font-size:0.8rem;padding:7px 14px;', onclick: fn, title: title || false, type: 'button' }, [text]);
  const ICON = {clock: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="var(--text-secondary)" stroke-width="2"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>', key: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="var(--status-warning)" stroke-width="2"><path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.78 7.78 5.5 5.5 0 0 1 7.78-7.78zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4"/></svg>', doc: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="var(--text-secondary)" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>', book: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="var(--text-secondary)" stroke-width="2"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>'};
  // A section in the same card style as the other Settings pages.
  function card(icon, title, desc, kids) {
    return el('div', { class: 'card settings-card', style: 'margin-top:16px;' }, [el('div', { class: 'settings-card-header' }, [el('div', { class: 'settings-card-icon', html: icon }),
      el('div', {}, [el('div', { class: 'settings-card-title', text: title }), desc ? el('div', { class: 'settings-card-desc', text: desc }) : ''])])].concat(kids || []));
  }
  const lab = 'font-size:0.75rem;color:var(--text-secondary);font-weight:600;display:flex;flex-direction:column;gap:4px;';

  async function load() {
    try {
      const r = await call('GET', '/status');
      state.status = r.data;
      if (r.status !== 200) throw new Error((r.data && r.data.error) || 'Could not read the status');
      render();
      if (state.status.running && state.status.running.running) schedulePoll();
    } catch (e) {
      const r = root(); if (r) { r.textContent = ''; r.appendChild(el('div', { style: 'color:var(--text-muted);font-size:0.8rem;', text: e.message === 'Administrators only' ? 'Direct collection is managed by administrators.' : 'Direct collection is not available: ' + e.message })); }
    }
  }
  function schedulePoll() { clearTimeout(state.poll); state.poll = setTimeout(load, 2000); }

  function render() {
    const r = root(); if (!r) return;
    const s = state.status, run = s.running || {};
    const rows = (s.sources || []).filter(inView);
    const c = { sources: rows.length, reached: rows.filter(x => x.ok).length, failed: rows.filter(x => x.ok === 0).length, never: rows.filter(x => x.ok == null).length };
    r.textContent = '';
    r.appendChild(vendorTabs(s.sources || []));
    r.appendChild(el('div', { style: 'display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:12px;' }, [
      stat('Systems', c.sources), stat('Reached', c.reached, c.reached ? 'var(--status-normal)' : ''), stat('Failed', c.failed, c.failed ? 'var(--status-critical)' : ''), stat('Not collected yet', c.never),
      el('div', { style: 'flex:1' }),
      btn(run.running ? 'Collecting… ' + (run.done || 0) + ' of ' + (run.total || '?') : 'Collect now', () => collect(), run.running ? 'secondary' : '', 'Read every enabled system' + (state.vendor ? ' of ' + FAMILY_NAME[state.vendor] : '') + ' now'),
      btn('Add system', () => { state.edit = { vendor: 'auto', port: '', tls: 'verify', enabled: 1 }; render(); }),
      btn('Import CSV…', () => document.getElementById('directCsv').click(), 'secondary'), btn('Export CSV', exportCsv, 'secondary')
    ]));
    const inp = el('input', { type: 'file', id: 'directCsv', accept: '.csv,text/csv', style: 'display:none', onchange: ev => importCsv(ev.target) }); r.appendChild(inp);
    r.appendChild(darkBox(s.dark_site));
    r.appendChild(settingsBox(s.settings));
    if (state.edit) r.appendChild(sourceForm(state.edit));
    r.appendChild(sourcesTable(rows));
    r.appendChild(credentialsBox(s.credentials));
    r.appendChild(reportsBox(c));
    r.appendChild(libraryBox());
    r.appendChild(el('div', { style: 'font-size:0.7rem;color:var(--text-muted);margin-top:12px;line-height:1.5;', html:
      'Every call is read-only. Use an account that can only read: for Pure Storage an API token of a read-only user; for ONTAP a user with a read-only REST role; for StorageGRID a group with view permissions; for E-Series a monitor account. ' +
      'Secrets are kept on the AutoTAM server, never in the browser and never in git, and are not shown again after they are saved. Last runs: ' + ((s.runs || []).map(x => esc(x.started_at.slice(0, 16).replace('T', ' ')) + ' (' + x.reached + ' of ' + x.total + ')').join(', ') || 'none') + '.' }));
  }
  // The Pure reference library: CVEs from the public NVD feed, and release / lifecycle tables imported from a file (Pure's own release pages need a login).
  function libraryBox() {
    const box = card(ICON.book, 'Pure reference library', 'Vulnerabilities and release information for Purity, used to assess each array', []);
    const info = el('div', { style: 'margin:0 0 12px;color:var(--text-secondary);font-size:0.82rem;', text: 'Loading…' });
    const row = el('div', { style: 'display:flex;gap:10px;flex-wrap:wrap;align-items:center;' });
    const file = el('input', { type: 'file', accept: '.csv,.json,text/csv,application/json', style: 'display:none', onchange: async ev => {
      const f = ev.target.files && ev.target.files[0]; if (!f) return; const text = await f.text(); ev.target.value = '';
      const r = await call('POST', '/library/import', { text, source: f.name });
      alert('Added ' + (r.data.added || 0) + ', updated ' + (r.data.updated || 0) + (r.data.errors && r.data.errors.length ? ' Problems: ' + r.data.errors.slice(0, 8).join('; ') : '')); refresh(); } });
    row.appendChild(btn('Update vulnerabilities (NVD)', async () => { const r = await call('POST', '/library/sweep', {}); if (r.status === 409) alert('An update is already running.'); setTimeout(refresh, 1500); }, 'secondary', 'Read the public National Vulnerability Database for Pure Storage CVEs'));
    row.appendChild(btn('Import releases…', () => file.click(), 'secondary', 'JSON or CSV with product, version, date, type, end_of_life, source_url'));
    row.appendChild(file);
    box.appendChild(info); box.appendChild(row);
    box.appendChild(el('div', { style: 'margin-top:8px;font-size:0.68rem;color:var(--text-muted);line-height:1.5;', text: 'Vulnerabilities are read from the public NVD feed. Pure Storage restricts its release notes, end-of-life dates and security bulletins to customer accounts, so AutoTAM does not read them: export that table from your Pure account and import it here (columns: product FA or FB, version, date, type, end_of_life, source_url). Each system running Purity is checked against both and the findings show in its details and in the reports.' }));
    async function refresh() {
      try {
        const r = await call('GET', '/library'); const l = r.data.library || {};
        info.textContent = l.running ? 'Updating from the NVD…' : (l.advisories || 0) + ' vulnerabilities, ' + (l.releases || 0) + ' releases held. Last NVD update: ' + (l.last_sweep ? when(l.last_sweep) : 'never') + (l.last_import ? '; last import ' + when(l.last_import) : '') + (l.last_sweep_failed && (!l.last_sweep || l.last_sweep_failed > l.last_sweep) ? '; the last update failed' : '') + '.';
        if (l.running) setTimeout(refresh, 3000);
      } catch (e) { info.textContent = 'Not available.'; }
    }
    refresh();
    return box;
  }
  // Reports written from what was read (direct_docs.js): same Word pipeline as every other AutoTAM document, in each platform's own terms.
  function reportsBox(c) {
    const kinds = (window.DirectDocs && window.DirectDocs.kinds) || [];
    const box = card(ICON.doc, 'Reports from direct collection', 'Word documents written from what was read, for one customer or all, in each vendor' + String.fromCharCode(39) + 's own terms.', []);
    const row = el('div', { style: 'display:flex;gap:10px;flex-wrap:wrap;align-items:center;' });
    const cust = el('select', { id: 'directRepCust', style: 'min-width:200px;font-weight:600;' }, [el('option', { value: '', text: 'All customers' })]);
    ((state.status && state.status.sources) || []).filter(inView).map(x => x.customer).filter((v, i, a) => v && a.indexOf(v) === i).sort().forEach(v => cust.appendChild(el('option', { value: v, text: v })));
    row.appendChild(cust);
    kinds.forEach(k => row.appendChild(btn(k.title, () => report(k), 'secondary', 'Download as a document'), ));
    if (!c.reached) row.appendChild(el('span', { style: 'color:var(--text-muted);', text: 'Available once a system has been read.' }));
    box.appendChild(row);
    return box;
  }
  async function report(k) {
    try {
      const r = await call('GET', '/fleet');
      if (r.status !== 200) throw new Error((r.data && r.data.error) || 'Could not read the collected data');
      const cu = (document.getElementById('directRepCust') || {}).value || '';
      const systems = r.data.systems.filter(s => (!cu || s.source.customer === cu) && (!state.vendor || FAMILY[s.source.vendor] === state.vendor));
      if (!systems.length) { alert('No system has been read' + (cu ? ' for ' + cu : '') + ' yet.'); return; }
      const unreached = ((state.status && state.status.sources) || []).filter(s => (!cu || s.customer === cu) && inView(s) && s.enabled !== 0 && !systems.some(x => x.source.id === s.id && !x.source.via) && !systems.some(x => x.source.via === s.label)).length;
      const md = window.DirectDocs.build(k.key, systems, { scope: [cu || 'All customers', state.vendor ? FAMILY_NAME[state.vendor] : ''].filter(Boolean).join(', '), unreached, vendor: state.vendor });
      window.__dlScope = cu;
      triggerFileDownload(_dlFilename(k.title + (state.vendor ? ' - ' + FAMILY_NAME[state.vendor] : ''), cu, 'md'), md, { format: 'docx' });
    } catch (e) { alert('Could not build the report: ' + e.message); }
  }
  function vendorTabs(all) {
    const n = f => all.filter(x => !f || FAMILY[x.vendor] === f).length;
    return el('div', { style: 'display:flex;gap:6px;margin-bottom:12px;align-items:center;' }, [''].concat(['pure', 'netapp']).map(f => el('button', {
      type: 'button', class: 'action-btn' + (state.vendor === f ? '' : ' secondary'), style: 'font-size:0.8rem;padding:7px 16px;', title: f ? 'Show only ' + FAMILY_NAME[f] + ' systems, and build reports for them alone' : 'Show every system; reports have a part for each vendor',
      onclick: () => { state.vendor = f; state.open = null; try { localStorage.setItem('aria_direct_vendor', f); } catch (e) { /* storage unavailable */ } render(); } }, [FAMILY_NAME[f] + ' (' + n(f) + ')'])));
  }
  function stat(label, n, color) { return el('div', { class: 'card', style: 'padding:10px 20px;text-align:center;min-width:110px;' }, [el('div', { style: 'font-size:1.3rem;font-weight:700;' + (color ? 'color:' + color : ''), text: String(n == null ? 0 : n) }), el('div', { style: 'font-size:0.7rem;color:var(--text-muted);text-transform:uppercase;letter-spacing:0.5px;font-weight:700;', text: label })]); }

  // Dark site mode: no connection leaves the local network. Active IQ, Pure1 and every web feed stop; systems read directly (on the local network) carry the reports.
  function darkBox(d) {
    d = d || { enabled: false, allow: [] };
    const icon = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="var(--status-warning)" stroke-width="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>';
    const allow = el('textarea', { id: 'dcDarkAllow', rows: '2', placeholder: 'Addresses or names outside the local network that may still be reached, one per line (normally none)', style: 'width:100%;max-width:520px;font-size:0.78rem;' });
    allow.value = (d.allow || []).join('\n');
    return card(icon, 'Dark site mode', 'For sites with no internet. While on, AutoTAM makes no connection outside the local network: no Active IQ, no Pure1, no reference updates. Reports and screens are built from the systems read directly.', [
      el('div', { style: 'display:flex;gap:16px;flex-wrap:wrap;align-items:flex-start;' }, [
        el('div', { style: 'font-size:0.82rem;display:flex;gap:12px;align-items:center;font-weight:600;' }, [el('label', { class: 'switch' }, [el('input', { type: 'checkbox', id: 'dcDark', checked: !!d.enabled, onchange: () => saveDark(true) }), el('span', { class: 'slider' })]), el('span', { id: 'dcDarkLabel', text: d.enabled ? 'On' : 'Off' })]),
        allow, btn('Save', saveDark)]),
      d.enabled ? el('div', { style: 'margin-top:10px;font-size:0.76rem;color:var(--status-warning);', text: 'On: connections to addresses outside the local network are refused. Systems on public addresses must be listed above.' }) : '']);
  }
  async function saveDark(switched) {
    const on = document.getElementById('dcDark').checked, allow = document.getElementById('dcDarkAllow').value.split(/[\n,;]+/).map(x => x.trim()).filter(Boolean);
    const lab = document.getElementById('dcDarkLabel'); if (lab) lab.textContent = on ? 'On' : 'Off';
    const r = await call('POST', '/dark-site', { enabled: on, allow });
    if (r.status !== 200) { alert('Dark site mode could not be saved: ' + ((r.data && r.data.error) || r.status)); load(); return; }
    if (switched) { try { sessionStorage.setItem('autotam_return', 'direct'); } catch (e) { /* none */ } location.reload(); return; }   // the switch takes effect at once: the page restarts without Active IQ (or with it again)
    if (window.DirectFleet) DirectFleet.load(true);
    load();
  }
  // After the page restarts for the dark site switch, come back to this Settings pane instead of the start screen.
  (function () {
    let back = ''; try { back = sessionStorage.getItem('autotam_return') || ''; sessionStorage.removeItem('autotam_return'); } catch (e) { /* none */ }
    if (back !== 'direct') return;
    let tries = 0;
    const t = setInterval(() => {
      tries++;
      if (typeof window.switchTab === 'function' && typeof window.settingsShowPane === 'function' && document.getElementById('directRoot') !== undefined && window.state && window.state.systems !== undefined && document.querySelector('.nav-item')) {
        clearInterval(t);
        setTimeout(() => { try { window.switchTab('settings'); window.settingsShowPane('direct'); if (window.directUiOpen) window.directUiOpen(); } catch (e) { /* none */ } }, 1500);
      } else if (tries > 40) clearInterval(t);
    }, 250);
  })();
  function settingsBox(st) {
    const mk = (id, label, val, w) => el('label', { style: lab }, [label, el('input', { id, type: 'number', min: '1', value: val, style: 'width:' + (w || 70) + 'px;' })]);
    return card(ICON.clock, 'Schedule and limits', 'How often the systems are read automatically, and how many at a time', [
      el('div', { style: 'display:flex;gap:16px;flex-wrap:wrap;align-items:flex-end;' }, [
        el('label', { style: 'font-size:0.78rem;display:flex;gap:6px;align-items:center;' }, [el('input', { type: 'checkbox', id: 'dcEnabled', checked: st.enabled }), 'Collect automatically']),
        mk('dcInterval', 'Every (hours)', st.interval_hours), mk('dcWorkers', 'Systems at once', st.workers), mk('dcPerSite', 'Per site at once', st.per_site), mk('dcMinAge', 'Skip if read within (min)', st.min_age_minutes, 90),
        btn('Save', saveSettings)])]);
  }
  async function saveSettings() {
    const v = id => document.getElementById(id).value;
    await call('POST', '/settings', { enabled: document.getElementById('dcEnabled').checked, interval_hours: v('dcInterval'), workers: v('dcWorkers'), per_site: v('dcPerSite'), min_age_minutes: v('dcMinAge') });
    load();
  }

  function sourceForm(e) {
    const f = {}, nc = {}; const names = ((state.status && state.status.credentials) || []).map(c => c.name);
    const field = (key, label, node, hint, extra) => el('label', { style: lab + 'min-width:150px;flex:1;' + (extra || '') }, [label, node, hint ? el('span', { style: 'color:var(--text-muted);font-size:0.65rem;', text: hint }) : '']);
    const text = (key, ph) => (f[key] = el('input', { type: 'text', value: e[key] == null ? '' : e[key], placeholder: ph || '' }));
    const sel = (key, opts) => (f[key] = el('select', {}, opts.map(([v, t]) => el('option', { value: v, text: t, selected: String(e[key]) === String(v) }))));
    const form = el('div', { class: 'settings-meta-panel', style: 'margin-bottom:16px;' }, [
      el('div', { class: 'section-title', style: 'margin-bottom:14px;font-size:0.95rem;', text: e.id ? 'Edit system' : 'Add a system' }),
      el('div', { style: 'display:flex;gap:10px;flex-wrap:wrap;' }, [
        field('vendor', 'Type', sel('vendor', Object.entries(VENDORS)), '', 'min-width:300px;flex:2;'), field('host', 'Address (name or IP)', text('host', 'fa01.example.com')), field('port', 'Port', text('port', 'default (found by itself)')),
        field('label', 'Label', text('label', 'optional: the name the system reports is used')), field('customer', 'Customer', text('customer')), field('site', 'Site', text('site')),
        field('credential', 'Credential', sel('credential', [['', '(none yet)']].concat(names.map(n => [n, n])))), field('tls', 'Certificate', sel('tls', [['verify', 'Verify (trusted CA)'], ['pin', 'Pin its fingerprint'], ['insecure', 'Do not check (not recommended)']])),
        field('pin', 'Fingerprint (SHA-256)', text('pin', 'leave empty to learn on the first test'), 'Used when the certificate is pinned.'), field('ca_file', 'CA file on the server', text('ca_file'), 'For a private certificate authority.')]),
      el('div', { style: 'margin-top:10px;padding-top:8px;border-top:1px solid var(--wa-50);' }, [
        el('div', { style: 'font-size:0.72rem;color:var(--text-secondary);margin-bottom:6px;', text: e.id ? 'Sign-in: leave empty to keep the credential above, or enter a new one here.' : 'Sign-in for this system (or pick a saved credential above). It is stored on the AutoTAM server and is not shown again.' }),
        el('div', { style: 'display:flex;gap:10px;flex-wrap:wrap;' }, [
          (nc.fTok = field('', 'API token (Pure Storage)', (nc.tok = el('input', { type: 'password', autocomplete: 'off', placeholder: 'read-only user token' })))),
          (nc.fUsr = field('', 'User name (NetApp)', (nc.usr = el('input', { type: 'text', autocomplete: 'off', placeholder: 'read-only account' })))),
          (nc.fPw = field('', 'Password (NetApp)', (nc.pw = el('input', { type: 'password', autocomplete: 'new-password' })))),
          (nc.fApp = field('', 'Pure1 application id', (nc.app = el('input', { type: 'text', autocomplete: 'off', placeholder: 'pure1:apikey:...' })))),
          (nc.fKid = field('', 'Pure1 key id (optional)', (nc.kid = el('input', { type: 'text', autocomplete: 'off' })))),
          (nc.fPem = field('', 'Pure1 private key (PEM)', (nc.pem = el('textarea', { rows: '3', autocomplete: 'off', placeholder: 'paste the PEM private key here', style: 'font-family:monospace;font-size:0.65rem;' })), 'Unencrypted RSA key of a Pure1 API application. Leave the address empty to use the Pure1 service.'))])]),
      el('div', { style: 'display:flex;gap:8px;margin-top:10px;align-items:center;' }, [
        el('label', { style: 'font-size:0.75rem;display:flex;gap:6px;align-items:center;' }, [(f.enabled = el('input', { type: 'checkbox', checked: e.enabled !== 0 })), 'Enabled']),
        btn('Save', async () => {
          const body = {}; Object.keys(f).forEach(k => { body[k] = f[k].type === 'checkbox' ? (f[k].checked ? 1 : 0) : f[k].value.trim(); });
          if (!body.host && body.vendor !== 'pure1') { alert('Enter the address of the system.'); return; }
          const isPure1 = body.vendor === 'pure1', tok = nc.tok.value, usr = nc.usr.value.trim(), pw = nc.pw.value, isPure = body.vendor === 'pure' || (body.vendor === 'auto' && !!tok && !(usr || pw));
          if (isPure1 && (nc.app.value.trim() || nc.pem.value.trim())) {
            if (!(nc.app.value.trim() && nc.pem.value.trim())) { alert('Enter both the Pure1 application id and the private key.'); return; }
            const cname = body.credential || ((body.customer || 'pure1') + '-pure1').replace(/[^A-Za-z0-9._-]+/g, '-').slice(0, 60);
            const cr = await call('POST', '/credentials', { name: cname, app_id: nc.app.value.trim(), private_key: nc.pem.value.trim(), key_id: nc.kid.value.trim() });
            if (cr.status !== 200) { alert((cr.data && cr.data.error) || 'The sign-in was not saved'); return; }
            body.credential = cname; nc.app.value = nc.pem.value = nc.kid.value = '';
          } else if (!isPure1 && (isPure ? tok : (usr || pw))) {
            if (!isPure && !(usr && pw)) { alert('Enter both the user name and the password.'); return; }
            const cname = body.credential || ((body.customer || body.host) + (isPure ? '-token' : '-login')).replace(/[^A-Za-z0-9._-]+/g, '-').slice(0, 60);
            const cr = await call('POST', '/credentials', isPure ? { name: cname, api_token: tok } : { name: cname, username: usr, password: pw });
            if (cr.status !== 200) { alert((cr.data && cr.data.error) || 'The sign-in was not saved'); return; }
            body.credential = cname; nc.tok.value = nc.usr.value = nc.pw.value = '';
          }
          const r = await call('POST', '/sources', { source: body });
          if (r.data && r.data.errors && r.data.errors.length) { alert(r.data.errors.map(x => x.problem).join('\n')); return; }
          state.edit = null; await load();
          const added = ((state.status && state.status.sources) || []).find(x => (!body.host || x.host === body.host) && x.vendor === body.vendor && (!body.port || String(x.port) === String(body.port)));
          if (added && body.enabled) testOne(added.id);
        }), btn('Cancel', () => { state.edit = null; render(); }, 'secondary')])]);
    const syncSignin = () => {
      const v = f.vendor.value, show = (n, on) => { n.style.display = on ? 'flex' : 'none'; };
      show(nc.fTok, v === 'pure' || v === 'auto'); show(nc.fUsr, v === 'ontap' || v === 'santricity' || v === 'storagegrid' || v === 'auto'); show(nc.fPw, v === 'ontap' || v === 'santricity' || v === 'storagegrid' || v === 'auto');
      show(nc.fApp, v === 'pure1'); show(nc.fKid, v === 'pure1'); show(nc.fPem, v === 'pure1');
      f.host.parentNode.firstChild.textContent = v === 'pure1' ? 'Address (empty = Pure1 service)' : 'Address (name or IP)';
    };
    f.vendor.addEventListener('change', syncSignin); syncSignin();
    return form;
  }

  function sourcesTable(rows) {
    if (!rows.length) return el('div', { style: 'color:var(--text-muted);font-size:0.8rem;padding:14px;border:1px dashed var(--border-color);border-radius:8px;', text: 'No systems yet. Press Add system, enter its address and sign-in, and it is read straight away. (A CSV import is there for adding many at once.)' });
    const t = el('table', { style: 'width:100%;border-collapse:collapse;font-size:0.76rem;' });
    const th = x => el('th', { style: 'text-align:left;padding:6px 8px;border-bottom:2px solid var(--border-color);color:var(--accent-cyan);font-size:0.7rem;', text: x });
    t.appendChild(el('thead', {}, [el('tr', {}, ['System', 'Type', 'Customer / site', 'Last read', 'Result', ''].map(th))]));
    const tb = el('tbody'); t.appendChild(tb);
    rows.forEach(s => {
      const bad = s.ok === 0, never = s.ok == null;
      const res = s.duplicate_of ? el('span', { style: 'color:var(--text-muted);', text: 'Same system as ' + s.duplicate_of, title: 'Two addresses lead to the same system; it is counted once' }) : never ? el('span', { style: 'color:var(--text-muted);', text: 'Not read yet' }) : bad ? el('span', { style: 'color:var(--status-critical);font-weight:600;', text: ERR_TEXT[s.error_kind] || s.error_kind || 'Failed', title: s.error_detail || '' })
        : el('span', { style: 'color:' + (s.partial ? 'var(--status-warning)' : 'var(--status-normal)') + ';font-weight:600;', text: s.partial ? 'Read, some data missing' : 'Read', title: (s.api_version ? 'API ' + s.api_version : '') });
      const tr = el('tr', { style: 'border-bottom:1px solid var(--wa-50);' + (s.enabled ? '' : 'opacity:0.5;') }, [
        el('td', { style: 'padding:6px 8px;font-weight:600;cursor:pointer;', title: 'Show what was collected', onclick: () => toggleOpen(s.id) }, [s.label, el('div', { style: 'font-weight:400;color:var(--text-muted);font-size:0.68rem;', text: s.host + ':' + s.port + (s.tls === 'insecure' ? ' · certificate not checked' : s.tls === 'pin' ? ' · pinned' : '') })]),
        el('td', { style: 'padding:6px 8px;', text: s.vendor === 'auto' ? 'Detecting…' : ((s.resolved && s.resolved.product) || (VENDORS[s.vendor] ? VENDORS[s.vendor].split(' (')[0] : s.vendor)) }),
        el('td', { style: 'padding:6px 8px;', text: [s.customer, s.site].filter(Boolean).join(' / ') || '–' }),
        el('td', { style: 'padding:6px 8px;color:var(--text-secondary);', text: when(s.collected_at) }), el('td', { style: 'padding:6px 8px;' }, [res]),
        el('td', { style: 'padding:6px 8px;white-space:nowrap;text-align:right;' }, [btn('Test', () => testOne(s.id), 'secondary', null, true), ' ', btn('Edit', () => { state.edit = Object.assign({}, s); render(); }, 'secondary', null, true), ' ', btn('Delete', () => del(s), 'secondary', null, true)])]);
      tb.appendChild(tr);
      if (state.open === s.id) tb.appendChild(el('tr', {}, [el('td', { colspan: '6', id: 'directDetail', style: 'padding:8px 8px 14px;background:var(--wa-10);' }, ['Loading…'])]));
    });
    if (state.open != null) setTimeout(loadDetail, 0);
    return t;
  }
  function toggleOpen(id) { state.open = state.open === id ? null : id; render(); }
  async function loadDetail() {
    const box = document.getElementById('directDetail'); if (!box) return;
    const r = await call('GET', '/result?id=' + state.open);
    box.textContent = '';
    if (r.status !== 200 || !r.data.result) { box.textContent = 'Nothing collected yet.'; return; }
    const res = r.data.result, p = res.payload;
    if (!res.ok || !p) { box.appendChild(el('div', { style: 'color:var(--status-critical);', text: (ERR_TEXT[res.error_kind] || res.error_kind) + (res.error_detail ? ': ' + res.error_detail : '') })); return; }
    const sm = p.summary || {};
    const facts = Object.entries(sm).filter(([k, v]) => v != null).map(([k, v]) => k.replace(/_/g, ' ') + ': ' + v).join(' · ');
    box.appendChild(el('div', { style: 'color:var(--text-secondary);margin-bottom:6px;', text: facts }));
    const f = p.findings || [];
    box.appendChild(el('div', { style: 'font-weight:600;margin:6px 0 4px;', text: f.length ? f.length + ' finding(s) from what the system reports' : 'No finding from what the system reports.' }));
    f.slice(0, 60).forEach(x => box.appendChild(el('div', { style: 'padding:2px 0;' }, [el('span', { style: 'display:inline-block;min-width:62px;font-weight:700;color:' + ({ critical: 'var(--status-critical)', high: 'var(--status-critical)', warning: 'var(--status-warning)', medium: 'var(--status-warning)' }[x.severity] || 'var(--text-muted)'), text: String(x.severity || '').toUpperCase() }), x.title + (x.detail ? ' — ' + x.detail : '') + (x.command ? '  [' + x.command + ']' : '')])));
    const ee = p.endpoint_errors || {};
    if (Object.keys(ee).length) box.appendChild(el('div', { style: 'margin-top:8px;color:var(--status-warning);', text: 'Not available from this system: ' + Object.entries(ee).map(([k, v]) => k + ' (' + (ERR_TEXT[v.kind] || v.kind) + ')').join(', ') }));
  }

  function credentialsBox(creds) {
    const wrap = card(ICON.key, 'Credentials (' + creds.length + ')', 'Saved on the AutoTAM server. Never shown again and never sent to the browser.', []);
    const list = el('div', { style: 'margin:8px 0;' });
    creds.forEach(c => list.appendChild(el('div', { style: 'display:flex;gap:10px;align-items:center;padding:3px 0;' }, [el('b', { text: c.name }), el('span', { style: 'color:var(--text-muted);', text: (c.kind === 'token' ? 'API token' : c.kind === 'pure1' ? 'Pure1 application key' : 'user name and password') + ' · used by ' + c.used_by + ' system(s) · saved ' + when(c.updated) }),
      btn('Delete', async () => { if (confirm('Delete the credential "' + c.name + '"? Systems that use it will not be readable until another is set.')) { await call('POST', '/credentials/delete', { name: c.name }); load(); } }, 'secondary', null, true)])));
    wrap.appendChild(list);
    const f = {};
    const kind = el('select', {}, [el('option', { value: 'token', text: 'API token (Pure Storage)' }), el('option', { value: 'login', text: 'User name and password (NetApp)' })]);
    const name = el('input', { type: 'text', placeholder: 'name, for example customer-a-readonly' }), tok = el('input', { type: 'password', placeholder: 'API token', autocomplete: 'off' });
    const usr = el('input', { type: 'text', placeholder: 'user name', autocomplete: 'off', style: 'display:none' }), pw = el('input', { type: 'password', placeholder: 'password', autocomplete: 'new-password', style: 'display:none' });
    kind.addEventListener('change', () => { const t = kind.value === 'token'; tok.style.display = t ? '' : 'none'; usr.style.display = pw.style.display = t ? 'none' : ''; });
    wrap.appendChild(el('div', { style: 'display:flex;gap:8px;flex-wrap:wrap;align-items:center;' }, [kind, name, tok, usr, pw, btn('Save credential', async () => {
      const body = { name: name.value.trim() }; if (kind.value === 'token') body.api_token = tok.value; else { body.username = usr.value; body.password = pw.value; }
      const r = await call('POST', '/credentials', body); if (r.status !== 200) { alert((r.data && r.data.error) || 'Not saved'); return; }
      tok.value = pw.value = usr.value = name.value = ''; load();
    })]));
    return wrap;
  }

  async function collect() { state.busy = true; const ids = ((state.status && state.status.sources) || []).filter(inView).map(x => x.id); const r = await call('POST', '/collect', state.vendor ? { ids } : {}); if (r.status === 409) alert(r.data.message); load(); }
  async function testOne(id) { const r = await call('POST', '/test', { id, learn_pins: true }); load(); if (r.data && r.data.result && !r.data.result.ok) alert((ERR_TEXT[(r.data.result.error || {}).kind] || 'Failed') + ((r.data.result.error || {}).detail ? '\n' + r.data.result.error.detail : '')); }
  async function del(s) { if (confirm('Remove "' + s.label + '" and what was collected from it?')) { await call('POST', '/sources/delete', { id: s.id }); load(); } }
  async function exportCsv() { const r = await fetch(API + '/export', { cache: 'no-store' }); const b = await r.blob(); const a = document.createElement('a'); a.href = URL.createObjectURL(b); a.download = 'aria-direct-systems.csv'; document.body.appendChild(a); a.click(); a.remove(); }
  async function importCsv(input) {
    const file = input.files && input.files[0]; if (!file) return; const text = await file.text(); input.value = '';
    const dry = await call('POST', '/import', { csv: text, dry_run: true });
    const e = (dry.data.errors || []).map(x => 'line ' + x[0] + ': ' + x[1]);
    if (!confirm(dry.data.rows + ' row(s) read' + (e.length ? ', ' + e.length + ' with a problem:\n' + e.slice(0, 8).join('\n') + (e.length > 8 ? '\n…' : '') + '\n\nThe other rows will be applied.' : '.') + '\n\nImport now?')) return;
    const r = await call('POST', '/import', { csv: text }); alert('Added ' + r.data.added + ', updated ' + r.data.updated + (r.data.errors.length ? ', skipped ' + r.data.errors.length : '') + '.'); load();
  }

  window.directUiOpen = function () { load(); };
  // a reload restores the last Settings pane without a click: load when this one is already showing
  window.addEventListener('load', () => setTimeout(() => { const p = document.getElementById('settingsPane-direct'); if (p && p.classList.contains('active')) load(); }, 0));
  window.directUi = { load };
})();
