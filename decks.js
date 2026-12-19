// ── Monthly cadence decks ───────────────────────────────────────────────────────────────────────────────
// PowerPoint decks for the monthly call, one per audience. Three layers, so a new deck is a new builder and nothing else:
//   1. builders   deckBuild_<kind>(systems, scopeTitle) -> spec: { kind, title, customer, date, slides: [ {type, title, ...} ] }
//                 They read the figures the documents already use (no second calculation) and leave a slide out when there is nothing to say.
//   2. lint       deckLint(spec) -> [message]: the rules a slide must meet before it is drawn (length, count, wording, notes, source).
//   3. renderer   deckRender(spec) -> PptxGenJS: a fixed set of slide types on one grid, one palette, native charts.
// Offline (pptxgen.bundle.js). The look is changed in DK below and nowhere else.
const DK = {
  W: 13.333, H: 7.5, M: 0.6,                        // slide size and side margin (inches)
  font: 'Calibri',
  c: { ink: '0F2236', navy: '10304E', deep: '0A1B2E', teal: '12A3A8', tealSoft: 'DDF3F4', bg: 'F4F6F9', card: 'FFFFFF', line: 'DDE3EA', text: '22364A', mute: '6A7B8D', good: '1F9D6B', goodSoft: 'DFF4EA', warn: 'E39B14', warnSoft: 'FCF0D6', bad: 'D14343', badSoft: 'FADDDD', info: '2F6FB5', infoSoft: 'DCE9F7' }
};
const _dkTone = { good: ['good', 'goodSoft'], warn: ['warn', 'warnSoft'], bad: ['bad', 'badSoft'], info: ['info', 'infoSoft'], mute: ['mute', 'bg'] };
const _dkCol = (tone, soft) => DK.c[(_dkTone[tone] || _dkTone.mute)[soft ? 1 : 0]];

// ── text helpers ─────────────────────────────────────────────────────────────────────────────────────────
function _dkTxt(s) {   // the same wording rules as the documents: nothing that names a tool, nothing non-public
  s = String(s == null ? '' : s).replace(/\s+/g, ' ').trim();
  try { if (typeof _dfCompliance === 'function') s = _dfCompliance(s); if (typeof _dfDetool === 'function') s = _dfDetool(s); } catch (e) {}
  return s;
}
// A bug number is not a finding title, and engineers' shorthand is spelled out.
const _dkTidyDesc = d => String(d || '').replace(/^\s*[A-Za-z]+-\d+\s*[-:\u2013]\s*/, '').replace(/\bDQP package downrev\b/gi, 'Disk qualification package is out of date').replace(/\bDQP\b/g, 'disk qualification package').replace(/\bdownrev\b/gi, 'out of date').replace(/\bCP\b/g, 'consistency point').replace(/\s+/g, ' ').trim();
// Two findings where one only adds a qualifier to the other are one row: the longer is folded into the shorter (same severity).
function _dkFold(list, text, sev, merge) {
  const out = list.slice().sort((x, y) => text(x).length - text(y).length);
  out.forEach(e => { const host = out.find(h => h !== e && !h._gone && sev(h) === sev(e) && text(h).length >= 40 && text(e).length > text(h).length && text(e).toLowerCase().startsWith(text(h).toLowerCase().replace(/[.\u2026]+$/, ''))); if (host) { merge(host, e); e._gone = true; } });
  return list.filter(e => !e._gone);
}
const _dkSentence = (s, n) => { s = _dkTxt(s); const m = s.match(/^(.{20,}?[.;])\s/); return _dkClip(m && m[1].length <= n ? m[1].replace(/[.;]$/, '') : s.replace(/\.$/, ''), n); };
// A long text is cut at the last clause break when one falls in the second half (no ellipsis), else at a word; it never ends on a word that needs one after it ("such as", "in", "the").
const _dkMs = n => /^Reach the target/i.test(n) ? 'Reach the target' : String(n).replace(/^(Reduce|Increase|Raise|Lower|Improve) ([A-Z])([a-z])/, (m, v, c, r) => v + ' ' + c.toLowerCase() + r);   // the target's value is in the plan's own table; a milestone title is only its name
const _dkClip = (s, n) => {
  s = _dkTxt(s); if (s.length <= n) return s;
  const head = s.slice(0, n - 1), cl = Math.max(head.lastIndexOf('; '), head.lastIndexOf(', '), head.lastIndexOf(': '), head.lastIndexOf(' — '));
  if (cl >= n * 0.5) return head.slice(0, cl).replace(/[\s,;:(-]+$/, '');
  let t = head.replace(/[\s,;:(-]+\S*$/, '');
  t = t.replace(/(?:\s+(?:a|an|the|of|to|in|on|for|and|or|with|by|as|at|from|such|than|is|are|be|that|which|if|not))+$/i, '');
  return t + '…';
};
// A system, cluster or aggregate name (no spaces) is shortened in the middle, so the end that tells names apart (-01, _aggr2) stays; _dkClip is for sentences.
const _dkClipName = (s, n) => {
  s = _dkTxt(s); if (s.length <= n || /\s/.test(s)) return _dkClip(s, n);
  const tail = Math.min(8, Math.floor(n / 3));
  return s.slice(0, n - 1 - tail) + '…' + s.slice(s.length - tail);
};
const _dkN = (n, one, many) => `${n} ${n === 1 ? one : (many || one + 's')}`;
const _dkDay = d => { const t = Date.parse(d); return isNaN(t) ? '' : new Date(t).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }); };
const _dkMonth = () => new Date().toLocaleDateString('en-GB', { month: 'long', year: 'numeric' });
let _dkOrigin = 'aiq';   // 'aiq', 'direct' or 'both': where the systems of the deck being built were read from
const _dkNoReport = () => _dkOrigin === 'direct' ? 'The direct collection does not report' : _dkOrigin === 'both' ? 'Neither Active IQ nor the direct collection reports' : 'Active IQ does not report';
const _dkSource = () => 'Source: ' + (_dkOrigin === 'direct' ? 'direct collection from the systems' : _dkOrigin === 'both' ? 'NetApp Active IQ and direct collection' : 'NetApp Active IQ data') + ' as of ' + _dkDay(new Date().toISOString());

// ── builders: shared facts ───────────────────────────────────────────────────────────────────────────────
// open critical/high/medium findings, once per cluster, grid or array
function _dkCounts(systems) {
  const n = { critical: 0, high: 0, medium: 0, low: 0 }, sysSet = { critical: new Set(), high: new Set() };
  getClusters(systems).forEach(c => c.risks.forEach(x => {
    const k = String(x.risk.severity || '').toLowerCase(); if (!(k in n)) return;
    n[k]++; if (sysSet[k]) sysSet[k].add(c.name || c.key || '');
  }));
  return { n, affected: new Set([...sysSet.critical, ...sysSet.high]).size };
}
function _dkCustomer(scopeTitle) {
  const c = _dfScopeName(scopeTitle);
  return /^all (systems|customers)$/i.test(c) ? 'All customers in scope' : c.replace(/^(customer|group|watchlist):?\s+/i, '');
}
// A trend slide from the on-site performance snapshot: one line per array (the worst four), latency or capacity used, drawn from _pfSeries. Nothing is added when no snapshot matches.
function _dkPerfSlide(spec, systems, what) {
  try {
    if (typeof getScopePerf !== 'function' || typeof _pfSeries !== 'function') return;
    const sc = getScopePerf(systems), lat = what === 'latency', cols = [DK.c.teal, DK.c.info, DK.c.warn, DK.c.bad];
    const rows = [];
    sc.entries.forEach(e => { const a = e.array, mid = lat ? (a.latency && a.latency.metric_id) : ((a.capacity || [])[0] && a.capacity[0].metric_id); const ser = mid ? _pfSeries(a, mid) : null; if (ser) rows.push({ a, ser }); });
    if (!rows.length) return;
    const top = rows.slice(0, 4), base = top[0].ser, unit = base.unit || (lat ? 'ms' : '%');
    const mx = r => Math.max(...r.ser.values.filter(v => v != null));
    const worst = top.slice().sort((x, y) => mx(y) - mx(x))[0], peak = mx(worst);
    const cap0 = r => (r.a.capacity || [])[0];
    const near = rows.filter(r => cap0(r) && isFinite(cap0(r).days_to_critical)).sort((x, y) => cap0(x).days_to_critical - cap0(y).days_to_critical)[0];
    const upstream = rows.some(r => r.a.upstream_suspected);
    _dkSlideBase(spec, { type: 'chart', kind: 'line', title: lat ? `Latency measured on site, ${unit}` : `Capacity used, measured on site, ${unit}`, labels: base.labels,
      series: top.map((r, i) => ({ name: _dkClipName(r.a.name, 24), color: cols[i % cols.length], values: r.ser.values.map(v => v == null ? 0 : v) })),
      points: lat ? [`Highest average in the period: ${Math.round(peak * 10) / 10} ${unit}, on ${_dkClipName(worst.a.name, 28)}.`,
          upstream ? 'On some arrays the array looks healthy while the host-facing path does not: check the network and hosts before changing the array.' : 'Latency is measured by the array itself, so it shows what the array delivers, not the path in front of it.',
          'Each point is the average of one part of the period.']
        : [`Highest use in the period: ${Math.round(peak * 10) / 10}${unit}, on ${_dkClipName(worst.a.name, 28)}.`,
          near ? `${_dkClipName(near.a.name, 28)} reaches ${cap0(near).critical}${cap0(near).unit || ''} in about ${Math.max(0, Math.round(cap0(near).days_to_critical))} days at the measured growth.` : 'No array has a measured date for reaching its capacity limit.',
          "Measured on the customer's site; Active IQ's figure is used for systems without on-site data."],
      notes: 'Source: on-site performance data (StoragePerf), averaged over equal parts of the period. Ask what changed where the line moves.' });
  } catch (e) { /* the performance slide is optional */ }
}
function _dkSlideBase(spec, s) { spec.slides.push(Object.assign({ notes: '', source: _dkSource() }, s)); return s; }

// "What changed in the last 30 days" from the daily snapshots, shared by every deck
// Time Machine: the scope now against 90 days ago, the measures that moved (worst first), and the new and gone systems.
function _dkTimeMachineSlide(spec, systems) {
  try {
    const res = _tmDeckData((systems || []).map(s => s.serialNumber).filter(Boolean), 90);
    if (!res || !res.available) return;
    const M = _tmModel(res), moved = M.measures.filter(m => m.verdict !== 'Unchanged');
    const rank = m => m.verdict === 'Worse' ? 0 : m.verdict === 'Better' ? 1 : 2;
    const pick = (moved.length ? moved : M.measures).slice().sort((p, q) => rank(p) - rank(q) || Math.abs(q.delta) - Math.abs(p.delta));
    if (!pick.length) return;
    const rows = pick.slice(0, 6).map(m => ({ cells: [_dkClip(m.label, 52), _tmNum(m.then, m.dec) + (m.ofThen != null ? ' of ' + m.ofThen : ''), _tmNum(m.now, m.dec) + (m.ofNow != null ? ' of ' + m.ofNow : '')],
      chip: { text: m.verdict, tone: m.verdict === 'Better' ? 'good' : m.verdict === 'Worse' ? 'bad' : 'info' } }));
    const life = [M.newSystems.length ? M.newSystems.length + ' new cluster' + (M.newSystems.length === 1 ? '' : 's') : '', M.goneSystems.length ? M.goneSystems.length + ' no longer reporting' : ''].filter(Boolean).join(', ');
    _dkSlideBase(spec, { type: 'grid', title: 'Compared with ' + res.fromDate, lead: `${M.tally.Better} better, ${M.tally.Worse} worse and ${M.tally.Unchanged} unchanged over the ${res.systemsCompared} system records present on both days.`,
      head: ['Measure', res.fromDate, res.toDate], widths: [4.9, 1.7, 1.7], rows, more: Math.max(0, pick.length - 6),
      callout: life ? 'Since then: ' + life + '. The Time Machine report lists them.' : '',
      notes: 'The same measures as the Time Machine report in the Action Planner, over the systems recorded on both days. Walk the worse rows first, then credit what improved.' });
  } catch (e) { console.warn('[deck time machine]', e); }
}

function _dkChangesSlide(spec, systems) {
  try {
    const sc = _dfScorecard(_dfTrendScope(systems));
    if (!sc || !sc.rows.length) return;
    const tone = v => v === 'Better' ? 'good' : v === 'Worse' ? 'bad' : 'mute';
    const partial = sc.wins.some(w => w.partial && !w.short), shortN = sc.wins.filter(w => w.short).map(w => w.n);
    _dkSlideBase(spec, { type: 'trend', title: 'Progress over 30, 60 and 90 days',
      lead: 'Each measure at the start and the end of three consecutive periods: better, unchanged or worse. A change counts in the period it happened.',
      windows: sc.wins.map((w, k) => ({ n: w.n, from: w.from, partial: w.partial, short: !!w.short, t: sc.tally[k] })),
      rows: sc.rows.map(r => ({ label: r.label, now: r.now, cells: r.cells.map(c => !c ? null : { verdict: c.verdict, then: c.then, now: c.now, tone: c.verdict === 'n/a' ? 'mute' : tone(c.verdict) }) })),
      footnote: 'Risks are counted per node record, so a risk on both nodes of a pair counts twice: read the direction. Ransomware protection and contracts are counted per cluster, grid or array.' + (partial ? ' * Less history than that is recorded, so the comparison uses the oldest snapshot on record.' : '') + (shortN.length ? (() => { const fd = (sc.wins.find(w => w.from) || {}).from; return (fd ? ' History is recorded only since ' + fd + ', so the ' : ' History is recorded for a shorter period than that, so the ') + shortN.join(' and ') + ' day comparisons will appear as it builds up.'; })() : ''),
      notes: `Compared with the daily Active IQ snapshots of ${[...new Set(sc.wins.map(w => w.from))].join(' and ')}. Read the tally under each column first, walk the worse rows, then credit what improved. A measure that is worse on every column is a trend; one that is worse on one column only may be noise.` });
  } catch (e) { console.warn('[deck trend]', e); }
}

// ── builder: Executive Review ────────────────────────────────────────────────────────────────────────────
function deckBuild_exec(systems, scopeTitle) {
  const cust = _dkCustomer(scopeTitle), spec = { kind: 'exec', title: 'Monthly Executive Review', customer: cust, date: _dkMonth(), slides: [] };
  const cnt = _dkCounts(systems), cost = computeCostOfInaction(systems);
  const out = (() => { try { return _dfOutlook(systems); } catch (e) { return null; } })();
  const cf = _dfContractFacts(systems), bySerial = new Map(systems.map(x => [x.serialNumber, x]));
  const units = recs => { const reps = _dfUnitReps(recs.map(r => bySerial.get(r.serialNumber)).filter(Boolean)); return reps.map(x => { const r = recs.find(q => q.serialNumber === x.serialNumber) || {}; return Object.assign({}, r, { systemName: x.clusterName || x.systemName || r.systemName }); }); };
  const _once = l => l.filter((r, k) => l.findIndex(q => (q.systemName || q.serialNumber) === (r.systemName || r.serialNumber) && q.endDate === r.endDate) === k);   // two entitlements of one system with the same end date are one line
  const lapsed = _once(units(cf.expired)), exp90 = _once(units(cf.expiring90));
  const eos = systems.filter(s => s.lifecycle && s.lifecycle.isNearEos);
  const eosUnits = new Map(); eos.forEach(s => { const k = _clusterKeyOf(s); if (!eosUnits.has(k)) eosUnits.set(k, s); });
  const rows = (() => { try { return _prPlanRows(systems); } catch (e) { return []; } })();
  const crit = cnt.n.critical, high = cnt.n.high, cleared = out ? out.fixed.critical + out.fixed.high : 0;
  const verdictTone = crit >= 10 ? 'bad' : (crit > 0 || high > 0 || lapsed.length > 0) ? 'warn' : 'good';
  const parts = [];
  if (crit + high) parts.push((crit ? `${_dkN(crit, 'critical finding')} and ${_dkN(high, 'high finding')}` : _dkN(high, 'high finding')) + (crit || high === 1 ? (crit + high === 1 ? ' is' : ' are') : ' are') + ' open' + (cnt.affected ? ' across ' + _dkN(cnt.affected, 'system') : '') + (crit ? '' : ', and no critical findings'));
  else parts.push('No critical or high findings are open');
  if (cleared) parts.push(`${cleared} of them ${cleared === 1 ? 'is' : 'are'} cleared by the recommended upgrades`);
  if (lapsed.length) parts.push(`${_dkN(lapsed.length, 'support contract')} ${lapsed.length === 1 ? 'has' : 'have'} lapsed`);
  const oldN = (() => { try { const w = _dfUpgradeWaves(systems); return w.wave1.concat(w.wave2).filter(c => c.oldLine).length; } catch (e) { return 0; } })();   // clusters on ONTAP 9.12.1 or older
  if (oldN) parts.push(`${_dkN(oldN, 'cluster')} ${oldN === 1 ? 'runs' : 'run'} an ONTAP release line that is out of support`);
  const verdict = parts.join('; ') + '.';

  // 1 headline
  const tiles = [
    ...(() => {   // the health tile shows Active IQ's own score (lowest node score of each cluster, grid or array, averaged), never a grade AutoTAM computes itself
      const hs = getClusters(systems).map(u => { const l = u.nodes.map(n => n.aiqHealthScore).filter(v => v != null && v !== '').map(Number); return l.length ? Math.min(...l) : null; }).filter(v => v != null);
      return hs.length ? [{ label: 'Active IQ health score', value: String(Math.round(hs.reduce((a, b) => a + b, 0) / hs.length)), unit: '/100', sub: `average; lowest ${Math.min(...hs)}`, tone: 'info' }] : [];
    })(),
    { label: 'Critical and high findings', value: String(crit + high), sub: cleared ? `${cleared} cleared by planned upgrades` : (crit + high ? 'open now' : 'none open'), tone: crit ? (crit >= 10 ? 'bad' : 'warn') : (high ? 'warn' : 'good') },
    { label: 'Support contracts', value: String(lapsed.length), sub: lapsed.length ? `lapsed; ${exp90.length} more end within 90 days` : (exp90.length ? `none lapsed; ${exp90.length} end within 90 days` : 'all current'), tone: lapsed.length ? 'bad' : (exp90.length ? 'warn' : 'good') },
    { label: 'Near end of support', value: String(eosUnits.size), sub: eosUnits.size ? (eosUnits.size === 1 ? 'system to plan for' : 'systems to plan for') : 'nothing approaching', tone: eosUnits.size ? 'warn' : 'good' }
  ];
  if (rows.length) {
    const base = rows.reduce((a, r) => a + r.baseN, 0), res = rows.reduce((a, r) => a + r.cnt('resolved'), 0);
    tiles.push({ label: 'Success plan progress', value: base ? Math.round(res / base * 100) + '%' : '0%', sub: `${res} of ${base} systems remediated`, tone: base && res / base >= 0.5 ? 'good' : 'info' });
  }
  _dkSlideBase(spec, { type: 'headline', title: 'Where we stand this month', verdict, verdictTone, tiles,
    notes: `Open with the verdict. Findings are counted once per cluster, grid or array. Ask whether anything in the business changed since last month (new projects, freezes, audits) that moves these priorities.` });

  // 2 what changed
  _dkChangesSlide(spec, systems);
  _dkTimeMachineSlide(spec, systems);

  // 3 top findings
  {
    const items = [];
    const sevRank = { critical: 0, high: 1 };
    const m = new Map();
    getClusters(systems).forEach(c => c.risks.forEach(x => {
      const sev = String(x.risk.severity || '').toLowerCase(); if (!(sev in sevRank)) return;
      const isCve = (typeof _spIsCve === 'function') && _spIsCve(x.risk);
      // one row per finding text: Active IQ rates the same finding differently on different systems (for example by how full an aggregate is), and the row carries the most serious rating
      const key = isCve ? 'CVE|' + sev : 'F|' + _dkSentence(_dkTidyDesc(String(x.risk.description || '')).replace(/^\s*[A-Za-z][A-Za-z0-9 _.-]{1,28}:\s+(?=[A-Z])/, ''), 110);   // the key is the text as shown: a count inside the text (shelves on this cluster) must not split one row into several
      let e = m.get(key); if (!e) { e = { sev, cve: isCve, desc: String(x.risk.description || ''), units: new Set(), n: 0 }; m.set(key, e); }
      if (sevRank[sev] < sevRank[e.sev]) e.sev = sev;
      e.units.add(c.name || c.key || ''); e.n++;
    }));
    { const _ents = _dkFold([...m.values()].filter(e => !e.cve).map(e => { e.desc = _dkTidyDesc(e.desc); return e; }), e => e.desc, e => e.sev, (h, e) => { e.units.forEach(u => h.units.add(u)); h.n += e.n; });
      for (const [k, e] of [...m.entries()]) if (!e.cve && !_ents.includes(e)) m.delete(k); }
    [...m.values()].sort((a, b) => sevRank[a.sev] - sevRank[b.sev] || b.units.size - a.units.size).forEach(e => items.push({
      sev: e.sev, tone: e.sev === 'critical' ? 'bad' : 'warn',
      text: e.cve ? `${_dkN(e.n, e.sev + '-severity known security vulnerability', e.sev + '-severity known security vulnerabilities')} in NetApp software` : _dkSentence(e.desc.replace(/^\s*[A-Za-z][A-Za-z0-9 _.-]{1,28}:\s+(?=[A-Z])/, ''), 110),
      systems: e.units.size
    }));
    if (items.length) _dkSlideBase(spec, { type: 'findings', title: 'What needs attention first', lead: 'The most serious open findings, grouped, with the number of systems each one affects.', items,
      notes: 'Frame each row as a business risk: availability, data exposure, supportability. The detailed list is in the Technical Risks report.' });
  }

  // 4 outlook chart
  if (out && (out.now.critical + out.now.high + out.now.medium) > 0 && (out.fixed.critical + out.fixed.high) > 0) {   // a chart whose critical and high bars do not move says nothing
    _dkSlideBase(spec, { type: 'chart', title: 'Open findings now, and after the recommended upgrades', kind: 'bar',
      labels: ['Critical', 'High', 'Medium'], series: [{ name: 'Open now', values: [out.now.critical, out.now.high, out.now.medium], color: DK.c.bad }, { name: 'After the recommended upgrades', values: [out.after.critical, out.after.high, out.after.medium], color: DK.c.teal }],
      points: [
        `${cleared} of ${out.now.critical + out.now.high} critical and high findings are cleared by upgrading to the release that fixes them.`,
        'A finding counts as cleared only where NetApp publishes a fixed release and the recommended upgrade reaches it.',
        'What remains needs a configuration change, a hardware action or has no published fix.'],
      notes: 'This is the case for the upgrade window. Ask for the decision on the slide that follows.' });
  }

  // 5 contracts and lifecycle
  if (lapsed.length || exp90.length || eosUnits.size) {
    const dl = r => ({ name: _dkClipName(r.systemName || r.serialNumber || '', 30), when: r.endDate ? _dkDay(r.endDate) : 'date not reported' });
    _dkSlideBase(spec, { type: 'twocol', title: 'Support and lifecycle',
      cols: [
        { head: 'Support contracts', tone: lapsed.length ? 'bad' : (exp90.length ? 'warn' : 'good'),
          big: String(lapsed.length + exp90.length), bigSub: lapsed.length ? `${lapsed.length} lapsed, ${exp90.length} ending within 90 days` : `ending within 90 days`,
          rows: lapsed.map(r => Object.assign(dl(r), { when: 'Ended ' + dl(r).when, tag: 'Lapsed', tone: 'bad' })).concat(exp90.map(r => Object.assign(dl(r), { when: 'Ends ' + dl(r).when, tag: (r.daysRemaining != null ? 'In ' + r.daysRemaining + ' days' : 'Soon'), tone: 'warn' }))),
          more: 0 },
        { head: 'Approaching end of support', tone: eosUnits.size ? 'warn' : 'good', big: String(eosUnits.size), bigSub: eosUnits.size === 1 ? 'system' : 'systems',
          rows: [...eosUnits.values()].map(s => ({ name: _dkClipName(s.clusterName || s.systemName || s.serialNumber, 30), when: _dkDay(s.lifecycle.eosDate) || 'date not reported', tag: 'End of support', tone: 'warn' })),
          more: 0 }
      ].filter(col => col.rows.length || col.big !== '0'),
      notes: 'A lapsed contract means no support entitlement, which matters for any incident or advisory. Ask for the renewal decision here. End-of-support platforms need a refresh plan, not a rush.' });
  }

  // 6 value delivered
  {
    let cap = null, up = null, arp = null;
    try { cap = computeFleetCapacitySummary(systems); up = computeFleetUptimeSummary(systems); arp = _dfArpFacts(systems); } catch (e) {}
    const vt = [];
    if (cap && cap.savedTB > 0) vt.push({ label: 'Capacity saved by data reduction', value: _fmtCap(cap.savedTB, 1), sub: 'reported by Active IQ', tone: 'good' });
    if (up) vt.push({ label: 'Unplanned downtime', value: up.systemsWithEvents ? up.totalOutageMinutes + ' min' : 'None', sub: up.systemsWithEvents ? `${_dkN(up.systemsWithEvents, 'system')} affected` : 'None listed by Active IQ (not proof of none)', tone: up.systemsWithEvents ? 'warn' : 'mute' });
    if (arp && arp.ontap) vt.push({ label: 'Ransomware protection on', value: Math.round(arp.enabled / arp.ontap * 100) + '%', sub: `${arp.enabled} of ${arp.ontap} ONTAP clusters`, tone: arp.enabled === arp.ontap ? 'good' : 'warn' });
    if (false && vt.length >= 2) _dkSlideBase(spec, { type: 'kpis', title: 'Value the environment is delivering', lead: 'Measured from the systems themselves.', tiles: vt,
      notes: 'Use this slide to balance the risk discussion: what the platform is already saving and protecting.' });
  }

  // 7 success plans
  if (rows.length > 1) {
    _dkSlideBase(spec, { type: 'plans', title: 'Success plan objectives', lead: 'Each objective is measured from Active IQ against the baseline recorded when it was agreed.',
      rows: rows.map(r => ({ name: _dkClip(r.name, 44), health: r.healthRaw, healthLabel: r.health, frac: Math.max(0, Math.min(1, r.frac || 0)), now: r.now, base: r.base, tgt: r.dir === 'down' ? (r.tgt === 0 ? 'none' : '≤ ' + r.tgt) : '≥ ' + r.tgt, end: _dkDay(r.end) })),
      more: 0, notes: 'The full detail, by system, is in the Success Plan Progress deck.' });
  }

  // 8 decisions
  {
    const d = [];
    if (lapsed.length) d.push({ what: `Renew, or confirm retirement of, ${_dkN(lapsed.length, 'system')} with a lapsed support contract`, who: 'Customer', when: 'Next call' });
    if (cleared) d.push({ what: `Agree a change window for the recommended upgrades, which clear ${cleared} critical and high findings`, who: 'Customer operations', when: 'Within 30 days' });
    if (exp90.length) d.push({ what: `Start renewal for ${_dkN(exp90.length, 'contract')} ending within 90 days`, who: 'Customer and NetApp', when: 'Within 30 days' });
    if (eosUnits.size) d.push({ what: `Decide the refresh approach for ${_dkN(eosUnits.size, 'system')} approaching end of support`, who: 'Customer and NetApp', when: 'Within 60 days' });
    try { const a = _dfArpFacts(systems); if (a.disabled) d.push({ what: `Turn on ransomware protection on ${_dkN(a.disabled, 'ONTAP cluster')} where it is off`, who: 'Customer storage team', when: 'Within 30 days' }); } catch (e) {}
    if (d.length) _dkSlideBase(spec, { type: 'decisions', title: 'What we need from you', lead: 'Decisions and actions for the coming month.', items: d, callout: 'Agree an owner and a date for each line before the call ends.',
      notes: 'Do not leave the call without an owner and a date against each line. Record the outcome; it opens the next call.' });
  }
  return spec;
}

// ── builder: Success Plan Progress ───────────────────────────────────────────────────────────────────────
function deckBuild_progress(systems, scopeTitle) {
  const cust = _dkCustomer(scopeTitle), spec = { kind: 'progress', title: 'Success Plan Progress', customer: cust, date: _dkMonth(), slides: [] };
  let rows = []; try { rows = _prPlanRows(systems); } catch (e) {}
  const today = _spDay(0), since = _spDay(-30), ahead = _spDay(30);
  if (!rows.length) {
    const objs = (() => { try { return _cspDraftObjectives(systems, scopeTitle); } catch (e) { return []; } })();
    if (objs.length) _dkSlideBase(spec, { type: 'plans', title: 'Objectives proposed for a success plan', lead: 'No plan has been adopted yet. These objectives follow from the current findings.',
      rows: objs.map(o => { const m = o.model.measures[0]; return { name: _dkClip(o.s.title, 44), health: '', healthLabel: 'Proposed', frac: 0, now: m.baseline, base: m.baseline, tgt: _dkClip(m.targetText, 14), end: m.due || '' }; }),
      more: 0, notes: 'Adopt the objectives the customer agrees to; tracking starts from the next Active IQ update.' });
    return spec;
  }
  const pct = (a, b) => b > 0 ? Math.round(a / b * 100) : 0;
  const sumBase = rows.reduce((n, r) => n + r.baseN, 0), sumRes = rows.reduce((n, r) => n + r.cnt('resolved'), 0);
  const msAll = rows.reduce((n, r) => n + r.ms.length, 0), msDone = rows.reduce((n, r) => n + r.ms.filter(m => m.status === 'COMPLETE').length, 0);
  const lateMs = rows.reduce((n, r) => n + r.ms.filter(m => m.late).length, 0), lateAc = rows.reduce((n, r) => n + r.acts.filter(a => a.late).length, 0);
  const atRisk = rows.filter(r => r.healthRaw === 'RED' || r.healthRaw === 'YELLOW').length;
  const tone = lateMs || lateAc || rows.some(r => r.healthRaw === 'RED') ? 'warn' : 'good';
  const verdict = `${pct(sumRes, sumBase)}% of covered systems are remediated; ${msDone} of ${msAll} milestones are complete${lateMs + lateAc ? `, and ${lateMs + lateAc} ${lateMs + lateAc === 1 ? 'item is' : 'items are'} past their date` : ', and nothing is past its date'}.`;
  _dkSlideBase(spec, { type: 'headline', title: 'Progress against the plan', verdict, verdictTone: tone, tiles: [
    { label: 'Plans tracked', value: String(rows.length), sub: atRisk ? `${atRisk} at risk or critical` : 'all on track', tone: atRisk ? 'warn' : 'good' },
    { label: 'Systems remediated', value: pct(sumRes, sumBase) + '%', sub: `${sumRes} of ${sumBase} covered systems`, tone: pct(sumRes, sumBase) >= 50 ? 'good' : 'info' },
    { label: 'Milestones complete', value: msDone + '/' + msAll, sub: lateMs ? `${lateMs} late` : 'none late', tone: lateMs ? 'warn' : 'good' },
    { label: 'Actions past their date', value: String(lateAc), sub: lateAc ? 'need an owner decision' : 'none overdue', tone: lateAc ? 'bad' : 'good' }],
    notes: 'This is the standing item of the monthly call. Start with the headline, then take the plans that are at risk.' });
  if (rows.length > 1) _dkSlideBase(spec, { type: 'plans', title: 'All objectives at a glance', lead: 'Measure now against the baseline and the target.',
    rows: rows.map(r => ({ name: _dkClip(r.name, 44), health: r.healthRaw, healthLabel: r.health, frac: Math.max(0, Math.min(1, r.frac || 0)), now: r.now, base: r.base, tgt: r.dir === 'down' ? (r.tgt === 0 ? 'none' : '≤ ' + r.tgt) : '≥ ' + r.tgt, end: _dkDay(r.end) })),
    more: 0, notes: 'Bars show how far each measure has moved from its baseline to the target.' });
  rows.slice(0, 8).forEach(r => {
    const h = r.hist || [], step = Math.max(1, Math.ceil(h.length / 10)), pick = h.filter((_, k) => k % step === 0 || k === h.length - 1);
    const lateM = r.ms.filter(m => m.late).length;
    _dkSlideBase(spec, { type: 'plan', title: _dkClip(r.name, 70), health: r.healthRaw, healthLabel: r.health, measure: r.label,
      base: r.base, now: r.now, tgt: r.dir === 'down' ? (r.tgt === 0 ? 'none' : r.tgt + ' or fewer') : r.tgt + ' or higher', end: _dkDay(r.end), frac: Math.max(0, Math.min(1, r.frac || 0)), elapsed: (r.elapsed != null && r.elapsed >= 0.01) ? r.elapsed : null,
      systems: [['Remediated', r.cnt('resolved'), 'good'], ['Still affected', r.cnt('open'), 'warn'], ['Newly affected', r.cnt('new'), 'bad']],
      trend: pick.length >= 2 ? { labels: pick.map(p => String(p.d).slice(5)), values: pick.map(p => Number(p.value)) } : null,
      ms: r.ms.slice(0, 5).map(m => ({ name: _dkClip(_dkMs(m.name), 58), due: _dkDay(m.due), status: m.late ? 'late' : (m.status === 'COMPLETE' ? 'done' : (m.status === 'IN_PROGRESS' ? 'doing' : 'todo')) })),
      notes: `${r.stage}. ${lateM ? lateM + ' milestone(s) late. ' : ''}Ask what is blocking the next milestone.` });
  });
  // what changed
  // tracked per node record; shown per cluster, grid or array, once each
  const done = [], back = [], fresh = [], _seen = { done: new Set(), back: new Set(), fresh: new Set() };
  const _put = (bucket, list, sn, t) => { const sys = (state.systems || []).find(x => x.serialNumber === sn), key = sys ? _clusterKeyOf(sys) : sn; if (_seen[bucket].has(key)) return; _seen[bucket].add(key); list.push(sys ? _unitOf(sys).name : t.name); };
  rows.forEach(r => Object.entries(r.tsys).forEach(([sn, t]) => {
    if (t.state === 'resolved' && t.resolvedAt && t.resolvedAt >= since) _put('done', done, sn, t);
    if (t.reopenedAt && t.reopenedAt >= since && t.state !== 'resolved') _put('back', back, sn, t);
    if (t.state === 'new' && t.firstSeen && t.firstSeen >= since) _put('fresh', fresh, sn, t);
  }));
  _dkSlideBase(spec, { type: 'kpis', title: 'What changed in the last 30 days', lead: 'Systems that moved under the plans since ' + _dkDay(since) + '.', tiles: [
    { label: 'Remediated', value: String(done.length), sub: done.length ? 'every system is listed on the next slide' : 'none recorded', tone: 'good' },
    { label: 'Affected again', value: String(back.length), sub: back.length ? 'every system is listed on the next slide' : 'none', tone: back.length ? 'bad' : 'good' },
    { label: 'Newly affected', value: String(fresh.length), sub: fresh.length ? 'every system is listed on the next slide' : 'none', tone: fresh.length ? 'warn' : 'good' }],
    notes: 'Systems that were fixed and have come back need a root cause, not another fix.', callout: back.length ? 'A system that was fixed and is affected again needs a root cause, not another fix.' : '' });
  { const _chg = [['Remediated', done, 'good'], ['Affected again', back, 'bad'], ['Newly affected', fresh, 'warn']].flatMap(([lab, list, tone]) => [...new Set(list)].map(nm => ({ cells: [_dkClip(nm, 60)], chip: { text: lab, tone } })));
    if (_chg.length) _dkSlideBase(spec, { type: 'grid', title: 'Systems that moved under the plans', lead: 'Every system that changed state since ' + _dkDay(since) + '.', head: ['System'], widths: [9.4], rows: _chg, more: 0,
      notes: 'These are the systems behind the three counts on the previous slide.' }); }
  _dkChangesSlide(spec, systems);
  _dkTimeMachineSlide(spec, systems);
  // overdue
  const late = []; rows.forEach(r => { r.ms.filter(m => m.late).forEach(m => late.push({ what: _dkClip(_dkMs(m.name), 70), who: _dkClip(r.name, 40), when: 'Was due ' + _dkDay(m.due), tone: 'bad' })); r.acts.filter(a => a.late).forEach(a => late.push({ what: _dkClip(a.name, 70), who: _dkClip(a.owner || 'Unassigned', 40), when: 'Was due ' + _dkDay(a.due), tone: 'warn' })); });
  if (late.length) _dkSlideBase(spec, { type: 'decisions', title: 'Overdue, and what is needed to unblock it', lead: _dkN(late.length, 'item') + ' past ' + (late.length === 1 ? 'its' : 'their') + ' date.', items: late, more: 0, headWho: 'Owner / plan', headWhen: 'Date', callout: 'For each item: is it blocked, no longer needed, or just late? Re-date or close it before the call ends.',
    notes: 'For each item: is it blocked, no longer needed or just late? Re-date or close it before leaving the call.' });
  // next 30 days
  const nxt = []; rows.forEach(r => { r.ms.filter(m => m.status !== 'COMPLETE' && m.due && m.due >= today && m.due <= ahead).forEach(m => nxt.push({ what: _dkClip(_dkMs(m.name), 70), who: _dkClip(r.name, 40), when: _dkDay(m.due) })); r.acts.filter(a => a.status !== 'COMPLETE' && a.due && a.due >= today && a.due <= ahead).forEach(a => nxt.push({ what: _dkClip(a.name, 70), who: _dkClip(a.owner || 'Unassigned', 40), when: _dkDay(a.due) })); });
  if (nxt.length) _dkSlideBase(spec, { type: 'decisions', title: 'Coming up in the next 30 days', lead: 'Milestones and actions due before the next call.', items: nxt, more: 0, headWho: 'Owner / plan', headWhen: 'Due', callout: 'Confirm an owner and a change window for each before the next call.', notes: 'Confirm owners and change windows for each.' });
  return spec;
}

// the capacity headline: the cluster figure, then the fullest node's, so a full node is not hidden by an average
function _dkCapTile(cap) { return (cap.clusterUtilPct != null ? cap.clusterUtilPct : cap.utilPct) + '%'; }
function _dkCapTileSub(cap) {   // tile text stays within 60 characters: the node name is in the headline, parts are dropped from the end
  const used = cap.totalAvailTB > 0 ? _fmtCap(cap.totalPhysTB, 1) + ' of ' + _fmtCap(cap.totalAvailTB, 1) : '';
  const over = cap.overTB > 0.05 ? _fmtCap(cap.overTB, 1) + ' above usable' : '';
  const full = cap.fullestPct != null ? cap.fullestPct + '% on fullest node' : '';
  const parts = [full, over, used].filter(Boolean);
  while (parts.join('; ').length > 60 && parts.length > 1) parts.splice(parts.length > 2 ? 1 : 0, 1);
  return parts.join('; ');
}
function _dkCapHeadline(cap) {
  const c = cap.clusterUtilPct != null ? cap.clusterUtilPct : cap.utilPct;
  return cap.fullestPct != null ? c + '% by cluster, and ' + cap.fullestPct + '% on the fullest node (' + cap.fullestName + ')' : c + '%';
}
// one record per cluster, grid or array for the capacity figures: the node record with the highest used share, the same choice the capacity deck makes, so every deck names the same systems and runways
function _dkCapReps(systems) {
  const seen = new Map();
  _dfCapacityUniqueSystems(systems).forEach(s => { const k = _unitOf(s).key, u = _capacityUsedPct(s), o = seen.get(k); if (!o || (u != null && (_capacityUsedPct(o) == null || u > _capacityUsedPct(o)))) seen.set(k, s); });
  return [...seen.values()];
}
// grids and arrays whose Active IQ upgrade target is above the release they run (the ONTAP upgrade waves cover ONTAP clusters only); the storage controller of a
// StorageGRID appliance moves with its grid and is not counted on its own
function _dkOtherBehind(systems) {
  const r = { grid: 0, array: 0 };
  try { getClusters(systems).forEach(u => { if (!u.nodes.some(x => x.upgrades && x.upgrades.targetVersion && x.upgrades.targetVersion !== 'Up to Date')) return; if (u.kind === 'grid') r.grid++; else if (u.kind === 'array' && !u.appliance) r.array++; }); } catch (e) {}
  return r;
}
// a hardware end-of-support date in words: ahead ("in 40 days"), today, or already passed ("6 days ago", never "in -6 days")
function _dkEosPhrase(r) {
  const d = Math.round(r.days);
  return d < 0 ? `${r.model} passed end of support ${_dkN(-d, 'day')} ago` : d === 0 ? `${r.model} reaches end of support today` : `${r.model} reaches end of support in ${_dkN(d, 'day')}`;
}
// ── builder: Operations & Lifecycle ──────────────────────────────────────────────────────────────────────
// a slide verdict is at most 230 characters: long clauses are put shorter first, then only the leading (most urgent) points are kept
function _dkFitVerdict(parts) {
  let v = parts.join('; ');
  if (v.length + 1 <= 230) return v;
  const sh = parts.map(x => x.replace(/ should move to the recommended (?:ONTAP |SANtricity )?release/, ' to upgrade').replace(/, (\d+) as a priority/, ', $1 urgent').replace(/ (?:is|are) on an unsupported ONTAP line/, ' on an unsupported ONTAP line').replace(/ reach(?:es)? end of support in 36 months/, ' near end of support'));
  const out = []; for (const x of sh) { if ([...out, x].join('; ').length + 1 > 230) break; out.push(x); }
  return (out.length ? out : [sh[0].slice(0, 225)]).join('; ');
}
function deckBuild_ops(systems, scopeTitle) {
  const cust = _dkCustomer(scopeTitle), spec = { kind: 'ops', title: 'Operations & Lifecycle Review', customer: cust, date: _dkMonth(), slides: [] };
  let waves = { wave1: [], wave2: [] }; try { waves = _dfUpgradeWaves(systems); } catch (e) {}
  const ups = waves.wave1.map(c => ({ c, pri: true })).concat(waves.wave2.map(c => ({ c, pri: false })));
  const reps = _dfUnitReps(systems);
  const runway = _dkCapReps(systems).filter(x => x.projections && x.projections.daysToLimit != null && x.projections.daysToLimit <= 365).map(x => ({ name: _unitOf(x).name, days: Math.max(0, Math.round(x.projections.daysToLimit)) })).sort((a, b) => a.days - b.days);
  const capSoon = runway.filter(r => r.days <= 180);
  let refresh = []; try { refresh = _dfRefreshPlan(systems); } catch (e) {}
  let nc = { list: [], total: 0 }; try { nc = _dfNonCveFindings(systems); } catch (e) {}
  let fw = null; try { fw = _dfCardFwSummary(systems); } catch (e) {}
  const fwHits = fw ? fw.reduce((n, o) => n + o.hits.length, 0) : 0;
  const refreshN = refresh.reduce((n, r) => n + r.n, 0);
  const pri = waves.wave1.length;
  const oldN = waves.wave1.concat(waves.wave2).filter(c => c.oldLine).length;   // clusters on ONTAP 9.12.1 or older

  const hasOntap = reps.some(s => _platformFamily(s) === 'ontap'), other = _dkOtherBehind(systems);   // statements about ONTAP are made only for a scope that has an ONTAP cluster
  const parts = [];
  if (ups.length) parts.push(`${_dkN(ups.length, 'cluster')} should move to the recommended ONTAP release${pri ? ', ' + pri + ' as a priority' : ''}`); else if (hasOntap) parts.push('Every ONTAP cluster is on the recommended release');
  { const o2 = [other.grid ? _dkN(other.grid, 'StorageGRID grid') : '', other.array ? _dkN(other.array, 'E-Series array') : ''].filter(Boolean); if (o2.length) parts.push(`${o2.join(' and ')} should move to the recommended release`); }
  if (oldN) parts.push(`${_dkN(oldN, 'cluster')} ${oldN === 1 ? 'is' : 'are'} on an unsupported ONTAP line`);
  if (capSoon.length) parts.push(`${_dkN(capSoon.length, 'system')} ${capSoon.length === 1 ? 'fills' : 'fill'} within 180 days`);
  if (refresh.length) parts.push(`${_dkN(refreshN, 'system')} ${refreshN === 1 ? 'reaches' : 'reach'} end of support in 36 months`);
  const tiles = [
    ...(hasOntap || ups.length ? [{ label: 'ONTAP upgrades due', value: String(ups.length), sub: ups.length ? (pri ? `${pri} as a priority` : 'planned, none urgent') : 'all on the recommended release', tone: pri ? 'bad' : (ups.length ? 'warn' : 'good') }] : []),
    { label: 'Capacity within 180 days', value: String(capSoon.length), sub: capSoon.length ? `nearest: ${capSoon[0].name}, ${capSoon[0].days} days` : (runway.length ? 'next runway is beyond 180 days' : 'no system near its limit'), tone: capSoon.length ? (capSoon[0].days <= 60 ? 'bad' : 'warn') : 'good' },
    { label: 'Hardware reaching end of support', value: String(refreshN), sub: refresh.length ? `earliest: ${refresh[0].model}, ${_dkDay(refresh[0].eos)}` : 'none within 36 months', tone: refresh.length ? (refresh[0].days <= 365 ? 'bad' : 'warn') : 'good' },
    { label: 'Configuration issues open', value: String(nc.list.length), sub: nc.list.length ? `${nc.total} ${nc.total === 1 ? 'finding' : 'findings'} across the systems` : 'none open', tone: nc.list.length ? 'info' : 'good' }
  ];
  if (fw) tiles.push({ label: 'Adapter firmware issues', value: String(fwHits), sub: fwHits ? 'cards on firmware with a known issue' : 'no card on affected firmware', tone: fwHits ? 'warn' : 'good' });
  _dkSlideBase(spec, { type: 'headline', title: 'Operations: what is due', verdict: (parts.length ? _dkFitVerdict(parts) : 'No system fills within 180 days and no hardware reaches end of support within 36 months') + '.', verdictTone: pri || (capSoon[0] && capSoon[0].days <= 60) ? 'bad' : (ups.length || other.grid || other.array || capSoon.length || refresh.length ? 'warn' : 'good'), tiles,
    notes: 'Open with what is due this month: upgrades, capacity and hardware. Ask which change windows are available.' });

  // the "what changed" slide is in the Executive Review and the Management Summary only: repeating it in every deck made five identical slides

  if (ups.length) {
    const ver = c => String([...c.vers][0] || '');
    const tgt = c => /^latest 9\.15\.1/i.test(c.target) ? 'Latest 9.15.1 patch' : (c.target || 'Latest on its line');
    // the running release is red when it is below the release it is to be upgraded to; no colour when the target is not a release number
    const _vn = v => { const m = String(v || '').match(/\d+(?:\.\d+)+(?:[Pp]\d+)?/); return m ? (m[0].replace(/[Pp]/, '.').match(/\d+/g) || []).map(Number) : null; };
    const _runTone = c => { const a = _vn(ver(c)), b = /^latest/i.test(c.target || '') ? null : _vn(c.target); if (!a || !b) return null; for (let i = 0; i < Math.max(a.length, b.length); i++) { const d = (a[i] || 0) - (b[i] || 0); if (d) return d < 0 ? 'bad' : 'good'; } return 'good'; };
    _dkSlideBase(spec, { type: 'grid', title: 'ONTAP upgrade plan', lead: 'Clusters first that carry the most serious findings or run software past support.',
      head: ['Cluster', 'Running', 'Target', 'Why and scope'], widths: [2.5, 1.3, 1.9, 4.5],
      rows: ups.map((u, i) => ({ tones: [null, _runTone(u.c)], cells: [(i + 1) + '. ' + _dkClipName(u.c.name, 24), ver(u.c), _dkClip(tgt(u.c), 22), _dkClip([].concat(u.c.reasons.length ? u.c.reasons : ['Behind the recommended release'], [_dkN(u.c.nodes.length, 'node') + (u.c.mc ? ', MetroCluster: upgrade one site at a time' : '')]).join('; '), 78)], chip: { text: u.pri ? 'Priority' : 'Planned', tone: u.pri ? 'bad' : 'info' } })),
      more: 0,
      notes: 'Upgrades stay on the release line the cluster runs wherever possible. Confirm the order, the change window and the pre-checks for each cluster. The upgrade tickets carry the steps.' });
  }

  if (runway.some(r => r.days > 0)) {
    const top = runway.slice(0, 8);
    _dkSlideBase(spec, { type: 'chart', title: 'Capacity runway, days left', kind: 'bar', horizontal: true, labels: top.map(r => _dkClipName(r.name, 28)).reverse(),
      series: [{ name: 'Days of capacity left', values: top.map(r => r.days).reverse(), colors: top.map(r => r.days <= 60 ? DK.c.bad : r.days <= 180 ? DK.c.warn : DK.c.teal).reverse() }],
      points: [`${_dkN(capSoon.length, 'system')} ${capSoon.length === 1 ? 'has' : 'have'} less than 180 days of capacity left${runway[0] ? ', the nearest in ' + runway[0].days + ' days' : ''}.`,
        'Runway is projected from the recent growth of each system.',
        'Options are to expand, tier cold data, reclaim space or move workloads; each needs lead time, so decide early.'],
      notes: 'Red is under 60 days, amber under 180. Ask whether growth has changed since the projection (new projects, migrations).' });
  }

  if (refresh.length) {
    _dkSlideBase(spec, { type: 'grid', title: 'Hardware reaching end of support', lead: 'Order and migrate in time: hardware support ends on the date shown.',
      head: ['Platform', 'Systems', 'End of support', 'Order by', 'Migrate by'], widths: [3.0, 1.2, 2.2, 2.0, 2.0],
      rows: refresh.map(r => ({ cells: [_dkClip(r.model, 28), String(r.n), _dkDay(r.eos), r.orderBy === 'now' ? 'Now' : _dkDay(r.orderBy), r.migrateBy === 'now' ? 'Now' : _dkDay(r.migrateBy)], chip: r.days <= 365 ? { text: 'Act now', tone: 'bad' } : { text: 'Plan', tone: 'warn' } })),
      more: 0,
      notes: 'Order lead time is about a year, migration 90 days before end of support. A purchase decision is needed for anything marked Act now.' });
  }

  if (nc.list.length) {
    const lab = { critical: 'Critical', high: 'High', medium: 'Medium', low: 'Low', best_practice: 'Best practice' }, tn = { critical: 'bad', high: 'warn', medium: 'info', low: 'mute', best_practice: 'mute' };
    const merged = new Map();
    nc.list.forEach(g => { const t = _dkSentence(_dkTidyDesc(g.desc).replace(/^\s*[A-Za-z][A-Za-z0-9 _.-]{1,28}:\s+(?=[A-Z])/, ''), 110), k = t; const e = merged.get(k) || { sev: g.sev, text: t, units: new Set() }; const _rk = { critical: 0, high: 1, medium: 2, low: 3, best_practice: 4 }; if ((_rk[g.sev] ?? 5) < (_rk[e.sev] ?? 5)) e.sev = g.sev; g.systems.forEach(x => e.units.add(x)); merged.set(k, e); });
    const mlist = _dkFold([...merged.values()], e => e.text, e => e.sev, (h, e) => e.units.forEach(u => h.units.add(u))).sort((a, b) => ({ critical: 0, high: 1, medium: 2, low: 3, best_practice: 4 }[a.sev] ?? 5) - ({ critical: 0, high: 1, medium: 2, low: 3, best_practice: 4 }[b.sev] ?? 5) || b.units.size - a.units.size);
    _dkSlideBase(spec, { type: 'findings', title: 'Configuration issues to work through', lead: 'Grouped, most serious and most widespread first. None of these is a published vulnerability.',
      items: mlist.map(g => ({ sev: g.sev, label: lab[g.sev] || 'Info', tone: tn[g.sev] || 'mute', text: g.text, systems: g.units.size })),
      notes: 'These are in the Technical Risks report with the systems and the procedure for each. Pick the ones to schedule this month.' });
  }

  _dkPerfSlide(spec, systems, 'latency');
  const d = [];
  if (pri) d.push({ what: `Schedule ONTAP upgrades for ${pri === 1 ? waves.wave1[0].name : 'the ' + pri + ' priority clusters in the upgrade plan'}`, who: 'Customer storage team', when: 'Within 30 days' });
  if (ups.length > pri) d.push({ what: `Plan the ${pri ? 'remaining ' : ''}${_dkN(ups.length - pri, 'cluster upgrade')} into the next change windows`, who: 'Customer storage team', when: 'Within 60 days' });
  if (capSoon.length) d.push({ what: `Decide how to add capacity for ${capSoon.length === 1 ? capSoon[0].name : 'the ' + capSoon.length + ' systems with the shortest capacity runway'}`, who: 'Customer and NetApp', when: capSoon[0].days <= 60 ? 'Within 14 days' : 'Within 30 days' });
  if (refresh.length) d.push({ what: `Raise the purchase for ${refresh[0].model} before ${refresh[0].orderBy === 'now' ? 'its end-of-support date' : _dkDay(refresh[0].orderBy)}`, who: 'Customer and NetApp account team', when: refresh[0].days <= 365 ? 'Within 30 days' : 'Within 90 days' });
  if (nc.list.length) d.push({ what: `Work the ${_dkN(nc.list.length, 'configuration issue')}, starting with the most widespread`, who: 'Customer storage team', when: 'Within 60 days' });
  if (d.length) _dkSlideBase(spec, { type: 'decisions', title: 'Actions for the next 30 to 90 days', lead: 'What the operations team needs to schedule.', items: d, callout: 'Agree an owner and a change window for each line before the call ends.',
    notes: 'Record owners and dates. The upgrade tickets and the CLI runbooks carry the detailed steps.' });
  return spec;
}

// ── builder: Security & Compliance ───────────────────────────────────────────────────────────────────────
function deckBuild_security(systems, scopeTitle) {
  const cust = _dkCustomer(scopeTitle), spec = { kind: 'security', title: 'Security & Compliance Review', customer: cust, date: _dkMonth(), slides: [] };
  const cost = computeCostOfInaction(systems), cnt = _dkCounts(systems);
  let kev = { rows: [], systems: 0 }; try { kev = _kevExposure(systems); } catch (e) {}
  let hard = { rows: [], evaluated: 0 }; try { hard = _dfHardeningRows(systems); } catch (e) {}
  const arp = _dfArpFacts(systems), out = (() => { try { return _dfOutlook(systems, { security: true }); } catch (e) { return null; } })();
  const cf = _dfContractFacts(systems), bySerial = new Map(systems.map(x => [x.serialNumber, x]));
  const lapsedN = _dfUnitReps(cf.expired.map(r => bySerial.get(r.serialNumber)).filter(Boolean)).length;
  const gaps = hard.rows.filter(r => r.gap.length), cleared = out ? out.fixed.critical + out.fixed.high : 0;
  const arpPct = arp.ontap ? Math.round(arp.enabled / arp.ontap * 100) : null;
  const kevN = kev.rows.length;

  const parts = [];
  parts.push(cost.cves ? `${_dkN(cost.cves, 'published vulnerability', 'published vulnerabilities')} apply across ${_dkN(cost.cveAffectedSystems, 'system')}` : 'No published vulnerability applies to the installed releases');
  parts.push(kevN ? `${kevN} ${kevN === 1 ? 'is' : 'are'} known to be exploited` : 'none is known to be exploited');
  if (gaps.length) parts.push(`${_dkN(gaps.length, 'hardening control')} ${gaps.length === 1 ? 'has' : 'have'} a gap`);
  const tiles = [
    { label: 'Security advisories', value: String(cost.cves), sub: cost.cves ? `affecting ${_dkN(cost.cveAffectedSystems, 'system')}` : 'none apply', tone: cnt.n.critical ? 'bad' : (cost.cves ? 'warn' : 'good') },
    { label: 'Known exploited', value: String(kevN), sub: kevN ? `on ${_dkN(kev.systems, 'system')}; CISA catalogue` : 'none confirmed on these systems', tone: kevN ? 'bad' : 'good' },
    ...(hard.rows.length ? [{ label: 'Hardening gaps', value: String(gaps.length), sub: `of ${hard.rows.length} controls that can be checked`, tone: gaps.length ? (gaps.length >= 4 ? 'bad' : 'warn') : 'good' }] : [])
  ];
  if (arpPct != null) tiles.push({ label: 'Ransomware protection on', value: arpPct + '%', sub: `${arp.enabled} of ${arp.ontap} ONTAP clusters${arp.unknown ? '; ' + arp.unknown + ' not reported' : ''}`, tone: arpPct === 100 ? 'good' : (arpPct >= 50 ? 'warn' : 'bad') });
  if (cleared) tiles.push({ label: 'Cleared by upgrades', value: String(cleared), sub: 'critical and high security findings', tone: 'info' });
  _dkSlideBase(spec, { type: 'headline', title: 'Security posture this month', verdict: parts.join('; ') + '.', verdictTone: (kevN || cnt.n.critical) ? 'bad' : (cost.cves || gaps.length ? 'warn' : 'good'), tiles: tiles.slice(0, 5),
    notes: 'Lead with exploited vulnerabilities, then the hardening gaps. Advisories are matched to the installed release of each system.' });

  // the "what changed" slide is in the Executive Review and the Management Summary only: repeating it in every deck made five identical slides

  if (kevN) {
    const now = Date.now();
    // the NetApp products and releases that carry each one (the CISA "product" is the component, such as a kernel or a web server)
    const famName = { ontap: 'ONTAP', storagegrid: 'StorageGRID', eseries: 'E-Series' }, bySer = new Map(systems.map(x => [x.serialNumber, x]));
    const products = r => {
      const g = new Map();
      r.systems.forEach(c => { const sys = bySer.get(c.serial), fam = famName[sys ? _platformFamily(sys) : ''] || 'NetApp'; const e = g.get(fam) || new Set(); String(c.release || '').split(' / ').filter(Boolean).forEach(v => e.add(v)); g.set(fam, e); });
      return [...g.entries()].map(([f, v]) => { const vs = [...v]; return f + (vs.length ? ' ' + vs.slice(0, 2).join(', ') + (vs.length > 2 ? ' +' + (vs.length - 2) : '') : ''); }).join(' · ');
    };
    // CISA's own name for the vulnerability when the catalogue has it, else the title of NetApp's advisory for the CVE (month and "in NetApp Products" removed), else the component
    const vname = r => {
      const e = (typeof _kevCves !== 'undefined' && _kevCves && _kevCves.get(r.id)) || {};
      if (e.vulnerabilityName) return String(e.vulnerabilityName).replace(/\s+Vulnerability$/i, '');
      const adv = (typeof ADVISORY_RES !== 'undefined' && r.ntap && ADVISORY_RES[r.ntap]) || null;
      const t = adv && adv.title ? String(adv.title).replace(/\s+in NetApp Products?\s*$/i, '').replace(/^\s*CVE-\d{4}-\d{4,}\s*[:\-]?\s*/i, '').replace(/^(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}\s+/i, '').trim() : '';
      return t || r.name || '';
    };
    _dkSlideBase(spec, { type: 'grid', title: 'Known exploited vulnerabilities', lead: 'Listed by CISA as exploited in the wild, and present on these NetApp systems.',
      head: ['Vulnerability', 'Name', 'Product and release', 'Systems', 'Federal due'], widths: [1.9, 3.5, 2.1, 0.9, 1.5],
      rows: kev.rows.map(r => { const due = Date.parse(r.due), late = !isNaN(due) && due < now; return { cells: [r.id, _dkClip(vname(r), 40), _dkClip(products(r), 26), String(r.systems.length), r.due ? _dkDay(r.due) : 'not set'], chip: /^known$/i.test(String(r.ransomware || '').trim()) ? { text: 'Ransomware use', tone: 'bad' } : (late ? { text: 'Past due', tone: 'bad' } : { text: 'Exploited', tone: 'warn' }) }; }),
      more: 0,
      notes: 'These come first. The fix is the lowest fixed release on the cluster\'s own line; the Security Advisories report lists the release for each system.' });
  }

  if (out && (out.now.critical + out.now.high + out.now.medium) > 0 && cleared > 0) {
    _dkSlideBase(spec, { type: 'chart', title: 'Security findings now, and after the recommended upgrades', kind: 'bar', labels: ['Critical', 'High', 'Medium'],
      series: [{ name: 'Open now', values: [out.now.critical, out.now.high, out.now.medium], color: DK.c.bad }, { name: 'After the recommended upgrades', values: [out.after.critical, out.after.high, out.after.medium], color: DK.c.teal }],
      points: [`${cleared} of ${out.now.critical + out.now.high} critical and high security findings are cleared by upgrading to the release that fixes them.`,
        'A finding counts as cleared only where NetApp publishes a fixed release and the recommended upgrade reaches it.',
        'What remains has no published fix, or needs a configuration change.'],
      notes: 'This is the security case for the upgrade window.' });
  }

  if (hard.rows.length) {
    const order = hard.rows.slice().sort((a, b) => (b.gap.length > 0) - (a.gap.length > 0) || b.gap.length - a.gap.length);
    const shown = order;
    _dkSlideBase(spec, { type: 'grid', title: 'Hardening scorecard', lead: `${gaps.length} of ${hard.rows.length} controls have a gap on at least one of the ${_dkN(hard.evaluated, 'ONTAP system')}.`,
      head: ['Area', 'Control'], widths: [2.5, 6.9],
      rows: shown.map(r => ({ cells: [_dkClip(r.area, 24), r.control], chip: r.gap.length ? { text: `Gap on ${r.gap.length} of ${r.evaluated}`, tone: 'bad' } : (r.hasConfirm && r.enabled.length ? { text: 'No gap', tone: 'good' } : { text: 'None raised', tone: 'mute' }) })),
      more: 0,
      notes: 'Each control is tied to the Active IQ check that evidences the gap. The Security Posture Brief lists the systems for each.' });
  }

  let unobs = []; try { unobs = (typeof HARDENING_UNOBSERVED !== 'undefined') ? HARDENING_UNOBSERVED : []; } catch (e) {}
  // only controls that apply to what is in scope: an ONTAP-only control is dropped for a scope without ONTAP, and the unowned-drive line only when a system in scope reports unowned drives
  try { const _hasOntap = systems.some(s => _platformFamily(s) === 'ontap'), _hasUn = _unownedDrives(systems).length > 0; unobs = _hasOntap ? unobs.filter(u => _hasUn || !/unowned/i.test(u.control)) : []; } catch (e) {}
  // (owner, 2026-11-18) a generic list of controls Active IQ cannot see is not a finding: no slide for it
  if (false && unobs.length) _dkSlideBase(spec, { type: 'decisions', title: 'Controls to confirm on the arrays', lead: `${_dkNoReport()} these, so they cannot be scored from here.`,
    items: unobs.map(u => ({ what: _dkClip(u.control, 115), who: 'Customer security team', when: 'Next call' })), callout: 'Bring the evidence to the next call; the Security Posture Brief has the commands.',
    notes: 'These are best-practice controls (NetApp TR-4569 and the ONTAP documentation). Ask for evidence rather than assurance.' });

  const d = [];
  if (kevN) d.push({ what: `Upgrade the ${_dkN(kev.systems, 'system')} exposed to known exploited vulnerabilities`, who: 'Customer storage team', when: 'Within 14 days', tone: 'bad' });
  if (arp.disabled) d.push({ what: `Turn on ransomware protection on ${_dkN(arp.disabled, 'ONTAP cluster')} where it is off`, who: 'Customer storage team', when: 'Within 30 days' });
  if (cleared) d.push({ what: `Agree the change window for the upgrades that clear ${cleared} critical and high security findings`, who: 'Customer operations', when: 'Within 30 days' });
  if (gaps.length) d.push({ what: (c => c.length <= 60 ? `Close the hardening gaps, starting with ${c.charAt(0).toLowerCase() + c.slice(1)}` : 'Close the hardening gaps, largest first')(_dkTxt(gaps.sort((a, b) => b.gap.length - a.gap.length)[0].control)), who: 'Customer security and storage', when: 'Within 60 days' });
  if (lapsedN) d.push({ what: `Renew support on ${_dkN(lapsedN, 'system')} with a lapsed contract: fixes and advisories need an entitlement`, who: 'Customer and NetApp', when: 'Next call' });
  if (d.length) _dkSlideBase(spec, { type: 'decisions', title: 'What we need from you', lead: 'Decisions and actions for the coming month.', items: d, callout: 'Agree an owner and a date for each line before the call ends.',
    notes: 'Record the outcome; it opens the next call.' });
  return spec;
}

// ── builder: Capacity & Efficiency ───────────────────────────────────────────────────────────────────────
function deckBuild_capacity(systems, scopeTitle) {
  const cust = _dkCustomer(scopeTitle), spec = { kind: 'capacity', title: 'Capacity & Efficiency Review', customer: cust, date: _dkMonth(), slides: [] };
  const cap = computeFleetCapacitySummary(systems), fc = computeFleetCapacityForecast(systems);
  const seen = new Map();
  _dfCapacityUniqueSystems(systems).forEach(s => { const k = _unitOf(s).key; const u = _capacityUsedPct(s); const o = seen.get(k); if (!o || (u != null && (_capacityUsedPct(o) == null || u > _capacityUsedPct(o)))) seen.set(k, s); });
  const rows = [...seen.values()].map(s => {
    const e = s.efficiency || {}, p = s.projections || {};
    return { name: _unitOf(s).name, used: _capacityUsedPct(s), days: p.daysToLimit != null ? Math.max(0, Math.round(p.daysToLimit)) : null,
      growth: p.growthRateGBPerDay > 0 ? p.growthRateGBPerDay * 30 / 1024 : null,
      ratio: _platformFamily(s) !== 'ontap' ? null : (e.physicalUsedTB > 0 && e.logicalUsedTB > 0 ? e.logicalUsedTB / e.physicalUsedTB : (e.dataReductionRatio > 0 ? e.dataReductionRatio : null)) };
  });
  const soon = rows.filter(r => r.days != null && r.days <= 180).sort((a, b) => a.days - b.days);
  const fleetRatio = cap.totalReportedPhysTB > 0 && cap.totalLogTB > 0 ? cap.totalLogTB / cap.totalReportedPhysTB : null;
  const aggs = []; systems.forEach(s => ((s.aggregateDetail || {}).forecasts || []).forEach(f => {
    const m90 = f.monthsTo90, m100 = f.monthsTo100;
    if ((m100 != null && m100 <= 12) || (m90 != null && m90 <= 12)) aggs.push({ sys: _unitOf(s).name, name: f.name, pct: f.currentPct, m90, m100 });
  }));
  aggs.sort((a, b) => (a.m90 == null ? 99 : a.m90) - (b.m90 == null ? 99 : b.m90));
  const usedTone = cap.utilPct >= 85 ? 'bad' : cap.utilPct >= 70 ? 'warn' : 'good';

  const tiles = [];
  if (cap.totalAvailTB > 0) tiles.push({ label: 'Capacity in use', value: _dkCapTile(cap), sub: _dkCapTileSub(cap), tone: usedTone });
  if (fc.totalGrowthTBMo > 0) tiles.push({ label: 'Growth per month', value: _fmtCap(fc.totalGrowthTBMo, 1), sub: fc.avgGrowthPctMo ? `${fc.avgGrowthPctMo}% of capacity a month` : 'from recent growth', tone: 'info' });
  tiles.push({ label: 'Runway under 180 days', value: String(soon.length), sub: soon.length ? `nearest: ${soon[0].name}, ${soon[0].days} days` : 'no system near its limit', tone: soon.length ? (soon[0].days <= 60 ? 'bad' : 'warn') : 'good' });
  if (fleetRatio) tiles.push({ label: 'Data reduction', value: fleetRatio.toFixed(1) + ':1', sub: cap.savedTB > 0 ? `${_fmtCap(cap.savedTB, 1)} saved` : 'logical to physical', tone: fleetRatio >= 2 ? 'good' : 'warn' });
  if (aggs.length) tiles.push({ label: 'Aggregates filling in 12 months', value: String(aggs.length), sub: aggs[0].m90 === 0 ? 'some are already above 90%' : 'forecast by Active IQ', tone: aggs[0].m90 === 0 ? 'bad' : 'warn' });
  if (tiles.length < 2) return spec;
  const parts = [];
  if (cap.totalAvailTB > 0) parts.push(`${cap.fullestPct != null ? 'Capacity in use is ' + (cap.clusterUtilPct != null ? cap.clusterUtilPct : cap.utilPct) + '% by cluster, and the fullest node, ' + cap.fullestName + ', is at ' + cap.fullestPct + '%' : (cap.clusterUtilPct != null ? cap.clusterUtilPct : cap.utilPct) + '% of capacity is in use'}${fc.totalGrowthTBMo > 0 ? ', growing by about ' + _fmtCap(fc.totalGrowthTBMo, 1) + ' a month' : ''}`);
  parts.push(soon.length ? `${_dkN(soon.length, 'system')} ${soon.length === 1 ? 'has' : 'have'} less than 180 days of capacity left` : 'no system is within 180 days of its limit');
  if (fleetRatio) parts.push(`data reduction is ${fleetRatio.toFixed(1)}:1`);
  _dkSlideBase(spec, { type: 'headline', title: 'Capacity and efficiency this month', verdict: parts.join('; ') + '.', verdictTone: (soon[0] && soon[0].days <= 60) || cap.utilPct >= 85 ? 'bad' : (soon.length || cap.utilPct >= 70 ? 'warn' : 'good'), tiles: tiles.slice(0, 5),
    notes: 'Open with the runway: how long the capacity lasts at the current growth rate. Then efficiency: what the platform is saving.' });

  // the "what changed" slide is in the Executive Review and the Management Summary only: repeating it in every deck made five identical slides

  const byUse = rows.filter(r => r.used != null).sort((a, b) => b.used - a.used);
  if (byUse.some(r => Math.round(r.used) > 0)) {
    const top = byUse.slice(0, 8), hi = byUse.filter(r => r.used >= 70).length;
    _dkSlideBase(spec, { type: 'chart', title: 'Capacity used by system, % of capacity', kind: 'bar', horizontal: true, labels: top.map(r => _dkClipName(r.name, 28)).reverse(),
      series: [{ name: 'Percent used', values: top.map(r => Math.round(r.used)).reverse(), colors: top.map(r => r.used >= 85 ? DK.c.bad : r.used >= 70 ? DK.c.warn : DK.c.teal).reverse() }],
      points: [`${hi} of ${byUse.length} ${byUse.length === 1 ? 'system is' : 'systems are'} at 70% used or more.`,
        'Red is 85% or more, amber 70% or more.',
        'A system close to full has little room for growth and snapshots, so expansion or tiering needs to be planned early.'],
      notes: 'Utilisation is the share of capacity in use. Ask which systems have growth coming that the projection cannot see.' });
  }

  const withDays = rows.filter(r => r.days != null).sort((a, b) => a.days - b.days);
  if (withDays.length) {
    _dkSlideBase(spec, { type: 'grid', title: 'Growth and runway', lead: 'How fast each system is growing and how long its capacity lasts at that rate.',
      head: ['System', 'Used', 'Growth per month', 'Runway'], widths: [3.4, 1.4, 2.4, 2.4],
      rows: withDays.map(r => ({ cells: [_dkClipName(r.name, 28), r.used != null ? Math.round(r.used) + '%' : 'not reported', r.growth != null ? '+' + r.growth.toFixed(1) + ' TB' : 'not measured', _dfRunwayText(r.days)], chip: r.days <= 60 ? { text: 'Act now', tone: 'bad' } : r.days <= 180 ? { text: 'Plan', tone: 'warn' } : { text: 'Comfortable', tone: 'good' } })),
      more: 0,
      notes: 'Runway is projected from recent growth. Anything under 60 days needs an expansion or migration decision now.' });
  }

  const withRatio = rows.filter(r => r.ratio != null).sort((a, b) => b.ratio - a.ratio);
  if (withRatio.length >= 2) {
    const top = withRatio.length > 8 ? withRatio.slice(0, 4).concat(withRatio.slice(-4)) : withRatio, low = withRatio.filter(r => r.ratio < 2).length;
    _dkSlideBase(spec, { type: 'chart', title: 'Data reduction by system, ratio to 1', kind: 'bar', horizontal: true, labelFmt: '0.0', labels: top.map(r => _dkClipName(r.name, 28)).reverse(),
      series: [{ name: 'Data reduction ratio', values: top.map(r => Math.round(r.ratio * 10) / 10).reverse(), colors: top.map(r => r.ratio >= 3 ? DK.c.teal : r.ratio >= 2 ? DK.c.info : DK.c.warn).reverse() }],
      points: [fleetRatio ? `Across the systems, ${_fmtCap(cap.totalLogTB, 1)} of data is stored in ${_fmtCap(cap.totalReportedPhysTB, 1)}: ${fleetRatio.toFixed(1)}:1.` : 'Ratio of logical data to the physical space it uses.',
        low ? `${_dkN(low, 'system')} ${low === 1 ? 'is' : 'are'} below 2:1, worth a look at the efficiency settings.` : 'No system is below 2:1.',
        'Ratios depend on the data: already compressed or encrypted data reduces little.'],
      notes: 'Efficiency is what the platform saves. A low ratio is not always a fault; check the workload before changing settings.' });
  }

  if (aggs.length) {
    _dkSlideBase(spec, { type: 'grid', title: 'Aggregates forecast to fill', lead: 'Aggregates Active IQ expects to pass 90% used, or fill, within 12 months.',
      head: ['System', 'Aggregate', 'Used now', 'Months to 90%'], widths: [3.2, 2.6, 1.6, 2.0],
      rows: aggs.map(a => ({ cells: [_dkClipName(a.sys, 26), _dkClipName(a.name || '', 22), a.pct != null ? Math.round(a.pct) + '%' : 'n/a', a.m90 == null ? 'n/a' : (a.m90 === 0 ? 'Now' : String(a.m90))], chip: a.m90 === 0 || (a.m100 != null && a.m100 <= 3) ? { text: 'Urgent', tone: 'bad' } : { text: 'Plan', tone: 'warn' } })),
      more: 0,
      notes: 'Aggregates fill before the system does. Moving volumes or adding disks needs lead time.' });
  }

  _dkPerfSlide(spec, systems, 'capacity');
  const d = [];
  if (soon.length) d.push({ what: `Decide how to add capacity for ${soon.length === 1 ? soon[0].name : 'the ' + soon.length + ' systems with the shortest capacity runway'}`, who: 'Customer and NetApp', when: soon[0].days <= 60 ? 'Within 14 days' : 'Within 30 days', tone: soon[0].days <= 60 ? 'bad' : undefined });
  if (aggs.length) d.push({ what: `Rebalance or extend the ${_dkN(aggs.length, 'aggregate')} forecast to fill within 12 months`, who: 'Customer storage team', when: aggs[0].m90 === 0 ? 'Within 30 days' : 'Within 90 days' });
  const lowN = rows.filter(r => r.ratio != null && r.ratio < 2).length;
  if (lowN) d.push({ what: `Review the efficiency settings on ${_dkN(lowN, 'system')} below 2:1 data reduction`, who: 'Customer storage team', when: 'Within 60 days' });
  if (byUse.length && byUse[0].used >= 70) d.push({ what: `Plan growth for ${byUse.filter(r => r.used >= 70).slice(0, 2).map(r => String(r.name).replace(/ \[archived [^\]]*\]$/, '')).join(' and ')}: tiering, clean-up or expansion`, who: 'Customer storage team', when: 'Within 60 days' });
  if (d.length) _dkSlideBase(spec, { type: 'decisions', title: 'Actions for the next 30 to 90 days', lead: 'What the storage team needs to decide or schedule.', items: d, callout: 'Agree an owner and a date for each line before the call ends.',
    notes: 'Capacity decisions have lead times of weeks; record owners and dates.' });
  return spec;
}

// ── Cabling review: what the cabling data of the systems shows (same model as the Cabling Word document, app.js _cabFleet) ──
function deckBuild_cabling(systems, scopeTitle) {
  // Only what Active IQ flags is shown (shelf and SAS cabling, HA interconnect, cluster and switch cabling, MetroCluster links); the cabling data stays evidence.
  const cust = _dkCustomer(scopeTitle), spec = { kind: 'cabling', title: 'Cabling & Shelves Review', customer: cust, date: _dkMonth(), slides: [] };
  const rows = _cabFleet(systems);
  if (!rows.length) return spec;
  try { const pr = _cabConsistency(systems, rows); if (pr.length) console.error('Cabling representation guard:', pr); } catch (e) {}
  const flagged = rows.filter(r => r.all.length), hiN = rows.reduce((a, r) => a + r.hi.length, 0), byCls = c => flagged.filter(r => r.cls.indexOf(c) >= 0).length;
  const tiles = [{ label: 'Systems checked', value: String(rows.length), sub: 'with cabling data or an Active IQ flag', tone: 'info' },
    { label: 'Flagged by Active IQ', value: String(flagged.length), sub: flagged.length ? `${hiN} high-severity ${hiN === 1 ? 'issue' : 'issues'}` : 'no cabling issue reported', tone: hiN ? 'bad' : (flagged.length ? 'warn' : 'good') }];
  if (byCls('sas')) tiles.push({ label: 'Shelf and SAS cabling', value: String(byCls('sas')), sub: byCls('sas') === 1 ? 'system flagged' : 'systems flagged', tone: 'bad' });
  if (byCls('cluster')) tiles.push({ label: 'Cluster network cabling', value: String(byCls('cluster')), sub: byCls('cluster') === 1 ? 'system flagged' : 'systems flagged', tone: 'warn' });
  _dkSlideBase(spec, { type: 'headline', title: 'Cabling and shelves this month', verdict: flagged.length ? `Active IQ flags a cabling or connectivity issue on ${_dkN(flagged.length, 'system')} of ${rows.length}${hiN ? ', ' + hiN + ' of high severity' : ''}.` : `Active IQ reports no cabling or connectivity issue on the ${_dkN(rows.length, 'system')} checked.`,
    verdictTone: hiN ? 'bad' : (flagged.length ? 'warn' : 'good'), tiles,
    notes: 'Only issues that Active IQ raises are shown. The cabling data collected from each system shows where the issue is; it does not create findings of its own.' });
  if (!flagged.length) return spec;
  _dkSlideBase(spec, { type: 'findings', title: 'Systems with cabling issues', lead: 'The most serious issue Active IQ reports on each system, with its detail; the Cabling and Shelves document lists every one.',
    items: flagged.map(r => { const t = r.all[0]; return { label: t.sev === 'high' ? 'Check now' : t.sev === 'medium' ? 'Plan' : 'Review', tone: t.sev === 'high' ? 'bad' : t.sev === 'medium' ? 'warn' : 'mute', text: _dkClip(r.name + ': ' + t.name + (t.detail ? ' - ' + t.detail : ''), 128), systems: r.all.length, unit: 'issue' }; }),
    notes: 'Each row is the most serious issue Active IQ reports on that system; the number is how many cabling or connectivity issues it has in all. Confirm on the system and with Config Advisor before recabling.' });
  // where each flagged issue is: the drawing of the system (the same drawing as the tab), for the first few flagged systems
  flagged.slice(0, 4).forEach(r => {
    const fg = _cabFigures(r.an)[0], im = fg && _cabSvgPng(fg.svg, 900); if (!im) return;
    _dkSlideBase(spec, { type: 'diagram', title: _dkClip(r.name + ': where the issue is', 70), lead: _dkClip(_dkClip((fg.issue || r.all[0]).name.replace(/[.\s]+$/, ''), 85) + (((fg.issue || r.all[0]).refs && ((fg.issue || r.all[0]).refs.adapters || {}).size + ((fg.issue || r.all[0]).refs.shelves || {}).size) ? '. Red marks what Active IQ flags.' : '. Active IQ names no shelf or port, so nothing is marked.'), 150), image: { data: _cabPngB64(im.bytes), w: im.w, h: im.h },
      notes: 'The drawing comes from the cabling data collected for the system. Only what Active IQ flags is marked in red.' });
  });
  const d = [];
  const sas = flagged.filter(r => r.cls.indexOf('sas') >= 0), cl = flagged.filter(r => r.cls.indexOf('cluster') >= 0), ha = flagged.filter(r => r.cls.indexOf('ha') >= 0), mc = flagged.filter(r => r.cls.indexOf('mcc') >= 0);
  if (ha.length) d.push({ what: `Restore the HA interconnect link on ${ha.length === 1 ? ha[0].name : 'the ' + ha.length + ' systems with an HA link down'}`, who: 'Customer and NetApp support', when: 'Within 7 days', tone: 'bad' });
  if (sas.length) d.push({ what: `Correct the shelf cabling flagged on ${_dkN(sas.length, 'system')}`, who: 'Customer and NetApp', when: 'Within 14 days', tone: sas.some(r => r.hi.length) ? 'bad' : undefined });
  if (cl.length) d.push({ what: `Correct the cluster network cabling flagged on ${_dkN(cl.length, 'system')}`, who: 'Customer data centre team', when: 'Within 30 days' });
  if (mc.length) d.push({ what: `Check the MetroCluster links flagged on ${_dkN(mc.length, 'system')}`, who: 'Customer and NetApp', when: 'Within 14 days' });
  d.push({ what: 'Run Config Advisor on the systems flagged above before any recabling', who: 'Customer storage team', when: 'Within 30 days' });
  _dkSlideBase(spec, { type: 'decisions', title: 'Actions for the next 30 days', lead: 'What the data centre and storage teams need to schedule.', items: d, callout: 'Recable one path at a time and confirm the other path is healthy first.',
    notes: 'Cabling work carries risk to running service; agree a window and an owner for each line.' });
  return spec;
}

// ── Management summary: one model, a deck and a document ─────────────────────────────────────────────────
// The leadership view of everything the working decks and reports cover, in six areas, the decisions needed and the next 90 days. The deck and the Word
// document are written from this one model, so they cannot disagree with each other or with the working reports (same helpers, same counts).
function _dkMgmtModel(systems, scopeTitle) {
  const m = { cust: _dkCustomer(scopeTitle), date: _dkMonth(), domains: [], attention: [], decisions: [], roadmap: { d30: [], d60: [], d90: [] }, value: [] };
  const cnt = _dkCounts(systems), cost = computeCostOfInaction(systems);
  let kev = { rows: [], systems: 0 }; try { kev = _kevExposure(systems); } catch (e) {}
  let hard = { rows: [], evaluated: 0 }; try { hard = _dfHardeningRows(systems); } catch (e) {}
  const gaps = hard.rows.filter(r => r.gap.length).length, kevN = kev.rows.length;
  const arp = _dfArpFacts(systems), arpPct = arp.ontap ? Math.round(arp.enabled / arp.ontap * 100) : null;
  let out = null; try { out = _dfOutlook(systems); } catch (e) {}
  const cleared = out ? out.fixed.critical + out.fixed.high : 0, crit = cnt.n.critical, high = cnt.n.high;
  const cf = _dfContractFacts(systems), bySerial = new Map(systems.map(x => [x.serialNumber, x]));
  const units = recs => _dfUnitReps(recs.map(r => bySerial.get(r.serialNumber)).filter(Boolean));
  const lapsed = units(cf.expired), exp90 = units(cf.expiring90);
  const eosU = new Map(); systems.filter(s => s.lifecycle && s.lifecycle.isNearEos).forEach(s => { const k = _clusterKeyOf(s); if (!eosU.has(k)) eosU.set(k, s); });
  let waves = { wave1: [], wave2: [] }; try { waves = _dfUpgradeWaves(systems); } catch (e) {}
  const ups = waves.wave1.length + waves.wave2.length, pri = waves.wave1.length, otherUp = _dkOtherBehind(systems);
  const oldN = waves.wave1.concat(waves.wave2).filter(c => c.oldLine).length;
  let refresh = []; try { refresh = _dfRefreshPlan(systems); } catch (e) {}
  const soon = _dkCapReps(systems).filter(x => x.projections && x.projections.daysToLimit != null && x.projections.daysToLimit <= 180).map(x => ({ name: _unitOf(x).name, days: Math.max(0, Math.round(x.projections.daysToLimit)) })).sort((a, b) => a.days - b.days);
  let plans = []; try { plans = _prPlanRows(systems); } catch (e) {}
  let cap = null, up = null; try { cap = computeFleetCapacitySummary(systems); up = computeFleetUptimeSummary(systems); } catch (e) {}
  const pn = _dkN;
  try { m.readings = _dfInferences(systems); } catch (e) { m.readings = []; }
  m.n = { crit, high, cves: cost.cves, kev: kevN, gaps, lapsed: lapsed.length, exp90: exp90.length, ups, pri, eos: eosU.size, soon: soon.length, cleared };

  // the six areas
  m.domains.push({ name: 'Security', tone: (kevN || crit) ? 'bad' : (cost.cves || gaps ? 'warn' : 'good'), status: (kevN || crit) ? 'Act' : (cost.cves || gaps ? 'Watch' : 'Good'),
    line: `${pn(cost.cves, 'published vulnerability', 'published vulnerabilities')}, ${kevN} known to be exploited${hard.evaluated ? '; ' + pn(gaps, 'hardening gap') : ''}` });
  m.domains.push({ name: 'Support and contracts', tone: lapsed.length ? 'bad' : (exp90.length ? 'warn' : 'good'), status: lapsed.length ? 'Act' : (exp90.length ? 'Watch' : 'Good'),
    line: lapsed.length ? `${pn(lapsed.length, 'system')} without a support contract${exp90.length ? '; ' + exp90.length + ' more end within 90 days' : ''}` : (exp90.length ? `${pn(exp90.length, 'contract')} end within 90 days` : 'All support contracts are current') });
  m.domains.push({ name: 'Software and hardware lifecycle', tone: (pri || (refresh[0] && refresh[0].days <= 365)) ? 'bad' : (ups || otherUp.grid || otherUp.array || refresh.length ? 'warn' : 'good'), status: (pri || (refresh[0] && refresh[0].days <= 365)) ? 'Act' : (ups || otherUp.grid || otherUp.array || refresh.length ? 'Watch' : 'Good'),
    line: (ups || otherUp.grid || otherUp.array || eosU.size || refresh.length) ? [ups ? `${pn(ups, 'cluster')} to upgrade${pri ? ', ' + pri + ' as a priority' : ''}` : '', otherUp.grid ? `${pn(otherUp.grid, 'StorageGRID grid')} to upgrade` : '', otherUp.array ? `${pn(otherUp.array, 'E-Series array')} to update` : '', oldN ? `${pn(oldN, 'cluster')} on an ONTAP line out of support` : '', eosU.size ? `${pn(eosU.size, 'system')} near end of support` : (refresh.length ? `${pn(refresh.reduce((n, r) => n + r.n, 0), 'system')} reach end of support within 36 months` : '')].filter(Boolean).join('; ') : 'Software and hardware are on supported releases' });
  m.domains.push({ name: 'Capacity', tone: soon[0] && soon[0].days <= 60 ? 'bad' : (soon.length ? 'warn' : 'good'), status: soon[0] && soon[0].days <= 60 ? 'Act' : (soon.length ? 'Watch' : 'Good'),
    line: soon.length ? `${pn(soon.length, 'system')} with under 180 days left; nearest ${soon[0].days} days` : 'No system is within 180 days of its limit' });
  if (arpPct != null) m.domains.push({ name: 'Data protection', tone: arpPct < 50 ? 'bad' : (arpPct < 100 ? 'warn' : 'good'), status: arpPct < 50 ? 'Act' : (arpPct < 100 ? 'Watch' : 'Good'),
    line: `Ransomware protection is on for ${arp.enabled} of ${arp.ontap} ONTAP clusters (${arpPct}%)` });
  if (plans.length) { const base = plans.reduce((a, r) => a + r.baseN, 0), res = plans.reduce((a, r) => a + r.cnt('resolved'), 0), late = plans.some(r => r.healthRaw === 'RED' || r.ms.some(x => x.late));
    m.domains.push({ name: 'Plan delivery', tone: late ? 'warn' : 'good', status: late ? 'Watch' : 'Good', line: `${base ? Math.round(res / base * 100) : 0}% of covered systems remediated; ${plans.reduce((a, r) => a + r.ms.filter(x => x.status === 'COMPLETE').length, 0)} of ${plans.reduce((a, r) => a + r.ms.length, 0)} milestones complete` }); }
  const act = m.domains.filter(d => d.status === 'Act'), watch = m.domains.filter(d => d.status === 'Watch');
  m.tone = act.length ? (act.length >= 3 ? 'bad' : 'warn') : (watch.length ? 'warn' : 'good');
  m.verdict = act.length ? `${act.length} of ${m.domains.length} areas need action this month: ${act.map(d => d.name.toLowerCase()).join(', ')}.` + (watch.length ? ` ${watch.length} more to watch.` : '')
    : (watch.length ? `Nothing needs urgent action. ${watch.length} of ${m.domains.length} areas to watch: ${watch.map(d => d.name.toLowerCase()).join(', ')}.` : 'All areas are in good order.');

  // what changed (30, 60 and 90 days)
  try { const sc = _dfScorecard(_dfTrendScope(systems)); if (sc && sc.rows.length) m.changed = { tally: sc.tally[0], from: sc.wins[0].from, partial: sc.wins[0].partial, windows: sc.wins.filter(w => !w.short).map((w, i) => ({ n: w.n, from: w.from, partial: w.partial, t: sc.tally[i] })) }; } catch (e) {}
  // contracts to settle: lapsed first, then the ones ending within 90 days
  const dateOf = x => { const r = cf.expired.concat(cf.expiring90).find(q => q.serialNumber === x.serialNumber) || {}; return r.endDate ? _dkDay(r.endDate) : 'date not reported'; };
  m.renewals = lapsed.map(x => ({ name: _unitOf(x).name, state: 'Lapsed', date: dateOf(x) })).concat(exp90.map(x => ({ name: _unitOf(x).name, state: 'Ends soon', date: dateOf(x) })));
  m.renewals = m.renewals.filter((r, k, a) => a.findIndex(q => q.name === r.name && q.date === r.date && q.state === r.state) === k);
  m.renewalsMore = Math.max(0, lapsed.length + exp90.length - m.renewals.length);

  // what needs attention, in business terms (most serious first)
  if (kevN) m.attention.push({ what: `${pn(kevN, 'vulnerability', 'vulnerabilities')} known to be exploited ${kevN === 1 ? 'is' : 'are'} present on ${pn(kev.systems, 'system')}`, risk: 'Data exposure and ransomware', urgency: 'Now' });
  if (crit) m.attention.push({ what: `${pn(crit, 'critical finding')} open across the estate`, risk: 'Outage or data loss', urgency: 'Now' });
  if (lapsed.length) m.attention.push({ what: `${pn(lapsed.length, 'system')} with no active support contract`, risk: 'No vendor help in an incident', urgency: 'Now' });
  if (soon[0] && soon[0].days <= 60) m.attention.push({ what: soon[0].days > 0 ? `${soon[0].name} runs out of capacity in ${soon[0].days} days` : `${soon[0].name} is at its capacity threshold now`, risk: 'Outage when full', urgency: 'Now' });
  if (pri) m.attention.push({ what: `${pn(pri, 'cluster')} on software that needs a priority upgrade`, risk: 'Unsupported or exposed software', urgency: 'Soon' });
  if (refresh[0] && refresh[0].days <= 365) m.attention.push({ what: _dkEosPhrase(refresh[0]), risk: 'Unsupported hardware', urgency: 'Soon' });
  if (arp.disabled) m.attention.push({ what: `Ransomware protection is off on ${pn(arp.disabled, 'ONTAP cluster')}`, risk: 'Slower detection of an attack', urgency: 'Soon' });
  if (gaps && m.attention.length < 5) m.attention.push({ what: `${pn(gaps, 'hardening control')} with a gap`, risk: 'Weaker security posture', urgency: 'Planned' });
  if (ups > pri && m.attention.length < 5) m.attention.push({ what: `${pn(ups - pri, 'cluster')} behind the recommended release`, risk: 'Known issues stay open', urgency: 'Planned' });
  
  // decisions for leadership, with what each secures
  if (lapsed.length) m.decisions.push({ what: `Renew support, or confirm retirement, for ${pn(lapsed.length, 'system')}`, why: 'Restores fixes and vendor help', who: 'Customer', when: 'Next call' });
  if (kevN || cleared) m.decisions.push({ what: `Approve a change window for the recommended upgrades${cleared ? ', which clear ' + cleared + ' critical and high findings' : ''}`, why: 'Closes the most serious exposure', who: 'Customer operations', when: kevN ? 'Within 14 days' : 'Within 30 days' });
  if (soon.length) m.decisions.push({ what: `Decide how to add capacity for ${soon.length === 1 ? soon[0].name : 'the ' + soon.length + ' systems with the shortest capacity runway'}`, why: 'Avoids running out of space', who: 'Customer and NetApp', when: soon[0].days <= 60 ? 'Within 14 days' : 'Within 30 days' });
  if (refresh.length) m.decisions.push({ what: refresh[0].days < 0 ? `Plan the refresh of ${refresh[0].model}, which is past end of support` : `Plan the refresh of ${refresh[0].model} ahead of end of support`, why: 'Keeps the platform supported', who: 'Customer and NetApp', when: refresh[0].days <= 365 ? 'Within 30 days' : 'Within 90 days' });
  if (arp.disabled) m.decisions.push({ what: `Turn on ransomware protection on ${pn(arp.disabled, 'ONTAP cluster')}`, why: 'Earlier warning of an attack', who: 'Customer storage team', when: 'Within 30 days' });
  
  // the next 90 days
  if (kevN) m.roadmap.d30.push(`Upgrade the systems exposed to known exploited vulnerabilities`);
  if (pri) m.roadmap.d30.push(`Upgrade the ${pn(pri, 'priority cluster')}${cleared ? ', which clears the most serious findings' : ''}`);   // the upgrade is the first step: it clears most of the critical and high findings
  if (lapsed.length || exp90.length) m.roadmap.d30.push(`Settle ${pn(lapsed.length + exp90.length, 'support contract')} that ${lapsed.length + exp90.length === 1 ? 'has' : 'have'} lapsed or end soon`);
  if (soon.length) m.roadmap.d30.push(`Decide the capacity plan for ${soon.length === 1 ? soon[0].name : 'the ' + soon.length + ' systems with the shortest capacity runway'}`);
  if (arp.disabled) m.roadmap.d30.push('Turn on ransomware protection where it is off');
  if (ups > pri) m.roadmap.d60.push(`Schedule the other ${pn(ups - pri, 'cluster upgrade')}`);
  if (gaps) m.roadmap.d60.push(`Close the ${pn(gaps, 'hardening gap')}`);
  if (refresh.length) m.roadmap.d90.push(`Order replacement for ${refresh[0].model} before ${refresh[0].orderBy === 'now' ? 'its end-of-support date' : _dkDay(refresh[0].orderBy)}`);
  if (plans.length) m.roadmap.d90.push('Review progress against each success plan');
  m.roadmap.d90.push('Re-run this review and confirm the measures have moved');

  // value
  if (cap && cap.savedTB > 0) m.value.push({ label: 'Capacity saved by data reduction', value: _fmtCap(cap.savedTB, 1), sub: 'reported by Active IQ', tone: 'good' });
  if (up) m.value.push({ label: 'Unplanned downtime', value: up.systemsWithEvents ? up.totalOutageMinutes + ' min' : 'None', sub: up.systemsWithEvents ? `${pn(up.systemsWithEvents, 'system')} affected` : 'none listed by Active IQ; not proof none occurred', tone: up.systemsWithEvents ? 'warn' : 'mute' });
  if (cap && cap.totalAvailTB > 0) m.value.push({ label: 'Capacity in use', value: _dkCapTile(cap), sub: _dkCapTileSub(cap), tone: cap.utilPct >= 85 ? 'bad' : (cap.utilPct >= 70 ? 'warn' : 'good') });
  return m;
}

function deckBuild_summary(systems, scopeTitle) {
  const m = _dkMgmtModel(systems, scopeTitle), spec = { kind: 'summary', title: 'Management Summary', customer: m.cust, date: m.date, slides: [] };
  _dkSlideBase(spec, { type: 'scorecard', title: 'Where we stand', verdict: m.verdict, verdictTone: m.tone, domains: m.domains.map(d => ({ name: d.name, tone: d.tone, status: d.status, line: _dkClip(d.line, 84) })),
    notes: 'One page for the whole account. Green is in good order, amber needs watching, red needs action this month. Each area is detailed in the team reviews.' });
  _dkChangesSlide(spec, systems);
  _dkTimeMachineSlide(spec, systems);
  if (m.attention.length) _dkSlideBase(spec, { type: 'decisions', title: 'What needs attention', lead: 'The issues that matter to the business, and what each puts at risk.', headWho: 'What it puts at risk', headWhen: 'Urgency',
    items: m.attention.map(a => ({ what: _dkClip(a.what, 100), who: a.risk, when: a.urgency, tone: a.urgency === 'Now' ? 'bad' : (a.urgency === 'Soon' ? 'warn' : undefined) })),
    notes: 'Start at the top. The team reviews carry the technical detail, the systems and the steps.' });
  if (m.readings && m.readings.length) _dkSlideBase(spec, { type: 'decisions', title: 'What the history suggests', lead: 'Patterns in the data, each with more than one possible reason.', headWho: 'It may mean', headWhen: 'Confirm with',
    items: m.readings.map(r => ({ what: _dkClip(r.title + ': ' + r.shows[0].replace(/\s*\(.*$/, ''), 100), who: r.short, when: 'The customer' })),
    notes: 'These are readings of the history, not conclusions. Raise each as a question with the customer before acting on it.' });
  if (m.decisions.length) _dkSlideBase(spec, { type: 'decisions', title: 'What we need from you', lead: 'Decisions that unblock the work, and what each secures.', headWho: 'Owner', headWhen: 'By when',
    items: m.decisions.map(d => { const _w = d.what + ': ' + d.why.toLowerCase(); return { what: _w.length <= 112 ? _w : _dkClip(d.what, 112), who: d.who, when: d.when }; }),   // a reason that does not fit is left out, never cut off mid-phrase callout: 'Agree an owner and a date for each line before the call ends.',
    notes: 'Do not leave without an owner and a date for each decision.' });
  const cols = [['Next 30 days', m.roadmap.d30], ['31 to 60 days', m.roadmap.d60], ['61 to 90 days', m.roadmap.d90]].map(([h, items]) => ({ head: h, items: items.map(x => _dkClip(x, 74)) }));
  if (cols.some(c => c.items.length)) _dkSlideBase(spec, { type: 'timeline', title: 'The next 90 days', lead: 'What happens, in order.', cols,
    notes: 'The detailed schedule, owners and change windows are in the Operations and Security reviews.' });
  if (m.value.length >= 2) _dkSlideBase(spec, { type: 'kpis', title: 'What the environment delivers', lead: 'Measured from the systems themselves.', tiles: m.value.slice(0, 4),
    notes: 'Balance the risk discussion with what the platform is already saving and protecting.' });
  return spec;
}

// The same model as a Word document of about two pages.
function compileManagementSummary(systems, scopeTitle) {
  const m = _dkMgmtModel(systems, scopeTitle), L = [], cell = _cspCell, rule = '-'.repeat(80);
  L.push('='.repeat(80), 'MANAGEMENT SUMMARY', '='.repeat(80), '');
  L.push(_dfControlText('summary', scopeTitle, systems));
  L.push(rule, '1. THE POSITION', rule);
  L.push(m.verdict, '');
  L.push('  Area | Status | In brief');
  m.domains.forEach(d => L.push(`  ${cell(d.name)} | ${d.status} | ${cell(d.line)}`));
  L.push('');
  L.push(rule, '2. WHAT CHANGED IN THE LAST 30 DAYS', rule);
  if (m.changed) {
    const t = m.changed.tally;
    if (!m.changed.from) L.push('No earlier daily snapshot holds these systems yet, so no change over time can be shown.', ''); else L.push(`Compared with ${m.changed.from}${m.changed.partial ? ' (the history recorded is shorter than 30 days)' : ''}, ${t.better} ${t.better === 1 ? 'measure is' : 'measures are'} better, ${t.unchanged} unchanged and ${t.worse} worse.`, '');
    if ((m.changed.windows || []).length) L.push('  Period | Better | Unchanged | Worse');
    (m.changed.windows || []).forEach(w => L.push(`  Last ${w.n} days${w.partial ? ' (shorter history)' : ''} | ${w.t.better} | ${w.t.unchanged} | ${w.t.worse}`));
  } else L.push('The history needed for a comparison is not yet recorded.');
  L.push('');
  L.push(rule, '3. WHAT NEEDS ATTENTION', rule);
  if (m.attention.length) { L.push('  Issue | What it puts at risk | Urgency'); m.attention.forEach(a => L.push(`  ${cell(a.what)} | ${cell(a.risk)} | ${a.urgency}`)); }
  else L.push('Nothing needs attention beyond routine work.');
  L.push('');
  const sn = n => (m.renewals.length ? n + 1 : n);
  if (m.renewals.length) {
    L.push(rule, '4. SUPPORT CONTRACTS TO SETTLE', rule);
    L.push('  System | Position | Contract end');
    m.renewals.forEach(r => L.push(`  ${cell(r.name)} | ${r.state} | ${r.date}`));
    if (m.renewalsMore) L.push(`  and ${m.renewalsMore} more | Listed in the Sales Refresh and Renewal Proposal | -`);
    L.push('');
  }
  const rn = m.readings && m.readings.length ? 1 : 0;
  if (rn) {
    L.push(rule, `${sn(3) + 1}. WHAT THE HISTORY SUGGESTS`, rule);
    L.push('Patterns in the history, worded as possibilities. Each needs a word with the customer before anyone acts on it.', '');
    L.push('  Reading | What it may mean | Confirm');
    m.readings.forEach(r => L.push(`  ${cell(r.title)} | ${cell(r.maybe.slice(0, 2).join(' Or: ').replace(/\.$/, ''))} | ${cell(r.confirm.split('. ')[0].replace(/\.$/, ''))}`));
    L.push('');
  }
  if (m.value.length) {
    L.push(rule, `${sn(3) + 1 + rn}. WHAT THE ENVIRONMENT DELIVERS`, rule);
    m.value.forEach(v => L.push(`- ${v.label}: ${v.value} (${v.sub}).`));
    L.push('');
  }
  let sgN = 0; const platNo = () => sn(3) + rn + (m.value.length ? 2 : 1) + sgN;   // the platform sections follow the position; every later section shifts by sgN
  try {   // a scope with more than one platform has a section for each, so none of them is left to the general tables
    const gv = typeof _dfStorageGridView === 'function' ? _dfStorageGridView(systems) : { grids: [] }, ev = typeof _dfESeriesView === 'function' ? _dfESeriesView(systems) : { arrays: [] };
    const cl = typeof getClusters === 'function' ? getClusters(systems).filter(u => u.kind === 'cluster') : [];
    if (cl.length && (gv.grids.length || ev.arrays.length)) {
      const rel = new Set(cl.map(u => u.release).filter(Boolean)), arpOn = cl.filter(u => u.nodes.some(n => n.isARPEnabled === true)).length, behind = cl.filter(u => u.nodes.some(n => n.upgrades && n.upgrades.targetVersion && n.upgrades.targetVersion !== 'Up to Date')).length;
      L.push(rule, `${platNo()}. BLOCK AND FILE STORAGE (ONTAP)`, rule);
      L.push(`${cl.length} ONTAP cluster${cl.length !== 1 ? 's' : ''} on ${rel.size} release${rel.size !== 1 ? 's' : ''}; ransomware protection is on for ${arpOn} of ${cl.length}; ${behind} ${behind === 1 ? 'is' : 'are'} behind the recommended release; ${cl.reduce((a, u) => a + u.counts.critical, 0)} critical and ${cl.reduce((a, u) => a + u.counts.high, 0)} high finding${cl.reduce((a, u) => a + u.counts.high, 0) !== 1 ? 's' : ''}.`, '');
      L.push('  Cluster | Nodes | Release | Recommended | Why upgrade | Capacity used | Ransomware protection | Critical/High | Contract ends');
      const _fp = new Map(); try { if (typeof _fleetChangePlan === 'function') _fleetChangePlan(systems).forEach(p => _fp.set(p.customer + '|' + p.name, p)); } catch (e) { /* the reason is optional */ }
      cl.forEach(u => { const n0 = u.nodes[0], tg0 = u.nodes.map(n => n.upgrades && n.upgrades.targetVersion).find(x => x && x !== 'Up to Date'); let tg = tg0; if (tg0 && typeof _dfHeldUpgrade === 'function') { const nh = u.nodes.find(n => n.upgrades && n.upgrades.targetVersion === tg0), h = nh ? _dfHeldUpgrade(nh, { targetVersion: tg0 }, typeof _currentReleaseOf === 'function' ? _currentReleaseOf(nh) : '') : { targetVersion: tg0 }; tg = h ? h.targetVersion : 'none: ' + tg0 + ' is above the hardware limit'; } L.push(`  ${cell(u.name)} | ${u.nodeCount} | ${u.release || '-'} | ${typeof _dfRecCell === 'function' ? _dfRecCell(u.release, tg) : (tg || (u.release ? 'current' : 'not reported'))} | ${tg && typeof _dfUpgradeWhy === 'function' ? (_dfUpgradeWhy(_fp.get(u.customer + '|' + u.name)) || '-') : '-'} | ${n0.clusterCapacityUtilPct != null ? n0.clusterCapacityUtilPct + '%' : '-'} | ${u.nodes.every(n => n.isARPEnabled === true) ? 'on' : u.nodes.some(n => n.isARPEnabled === true) ? 'on some nodes' : u.nodes.every(n => n.isARPEnabled === false) ? 'off' : 'not reported'} | ${u.counts.critical}/${u.counts.high} | ${u.contracts && u.contracts.endDate ? String(u.contracts.endDate).slice(0, 10) : '-'}`); });
      try { const fl = _dfFloorNote(cl.map(u => ({ release: u.release, target: u.nodes.map(n => (n.upgrades && n.upgrades.targetVersion !== 'Up to Date' && !(typeof _dfUpgradeLimits === 'function' && _dfUpgradeLimits(n).length)) ? n.upgrades.targetVersion : null).find(x => x) }))); if (fl) L.push('', fl); } catch (e) { /* note is optional */ }
      L.push(''); sgN++;
    }
    if (gv.grids.length) {   // object storage: how the grids stand, one row per grid
      L.push(rule, `${platNo()}. OBJECT STORAGE (STORAGEGRID)`, rule);
      L.push(`${_dfStorageGridSummaryLine(gv)}.`, '');
      L.push('  Grid | Release | Sites | Nodes | Capacity used | Lowest health score | Support ends');
      gv.grids.forEach(g => { const hs = (g.healthRows || []).map(r => r.score).filter(x => x != null); L.push(`  ${cell(g.gridName)} | ${g.version || '-'} | ${g.sites.length || '-'} | ${g.nodeTotal || '-'} | ${g.cap && g.cap.usedPct != null ? g.cap.usedPct + '%' : '-'} | ${hs.length ? Math.min(...hs) : '-'} | ${g.supportEnd || '-'}`); });
      const top = gv.findings.filter(f => f.severity === 'high' || f.severity === 'medium');
      if (top.length) { const seen = new Set(); L.push('', '  Grid finding | Severity | Grids'); top.forEach(f => { if (seen.has(f.title)) return; seen.add(f.title); L.push(`  ${cell(f.title)} | ${f.severity.charAt(0).toUpperCase() + f.severity.slice(1)} | ${new Set(top.filter(x => x.title === f.title).map(x => x.grid)).size}`); }); }
      L.push(''); sgN++;
    }
    if (ev.arrays.length) {   // block storage: how the arrays stand, one row per array (the controllers of StorageGRID appliances are marked)
      L.push(rule, `${platNo()}. BLOCK STORAGE (E-SERIES)`, rule);
      L.push(`${_dfESeriesSummaryLine(ev)}.`, '');
      if (ev.arrays.some(a => !a.appliance)) L.push('  Array | Role | Model | SANtricity OS | Recommended | Why upgrade | Allocated | Health score | Contract ends | Support ends');
      ev.arrays.filter(a => !a.appliance).forEach(a => L.push(`  ${cell(a.name)} | ${a.appliance ? 'Appliance controller' : 'Standalone'} | ${a.model} | ${a.rel || '-'} | ${a.recText || (typeof _dfRecCell === 'function' ? _dfRecCell(a.rel, a.tgt) : (a.tgt || (a.rel ? 'current' : 'not reported')))} | ${a.tgt ? (a.urgency && !/^(none|n\/a|not set|unknown|-)$/i.test(String(a.urgency).trim()) ? 'Active IQ urgency: ' + a.urgency : "Active IQ's recommended release") : '-'} | ${a.allocPct != null ? a.allocPct + '%' : '-'} | ${a.health != null ? a.health : '-'} | ${a.contractEnd || '-'} | ${a.eos || '-'}`));
      try { const an = _dfApplianceNote(ev); if (an) L.push('', an.trim()); } catch (e) { /* note is optional */ }
      if (ev.findings.length) { const seen = new Set(); L.push('', '  Array finding | Severity | Arrays'); ev.findings.forEach(f => { if (seen.has(f.title)) return; seen.add(f.title); L.push(`  ${cell(f.title)} | ${f.severity.charAt(0).toUpperCase() + f.severity.slice(1)} | ${new Set(ev.findings.filter(x => x.title === f.title).map(x => x.array)).size}`); }); }
      L.push(''); sgN++;
    }
  } catch (e) { sgN = 0; }
  L.push(rule, `${sn(3) + rn + (m.value.length ? 2 : 1) + sgN}. DECISIONS REQUESTED`, rule);
  if (m.decisions.length) { L.push('  Decision | What it secures | Owner | By when'); m.decisions.forEach(d => L.push(`  ${cell(d.what)} | ${cell(d.why)} | ${cell(d.who)} | ${d.when}`)); }
  else L.push('No decision is needed this month.');
  L.push('');
  L.push(rule, `${sn(3) + rn + (m.value.length ? 3 : 2) + sgN}. THE NEXT 90 DAYS`, rule);
  L.push('  Period | Action | Area');
  const areaOf = t => /vulnerab|hardening/i.test(t) ? 'Security' : /support contract/i.test(t) ? 'Support' : /capacity/i.test(t) ? 'Capacity' : /ransomware/i.test(t) ? 'Data protection' : /upgrade|replacement|order/i.test(t) ? 'Lifecycle' : /plan|review|measures/i.test(t) ? 'Plan delivery' : 'General';
  [['Next 30 days', m.roadmap.d30], ['31 to 60 days', m.roadmap.d60], ['61 to 90 days', m.roadmap.d90]].forEach(([h, a]) => a.forEach(x => L.push(`  ${h} | ${cell(x)} | ${areaOf(x)}`)));
  L.push('');
  let insN = 0; try { const ins = _insMd(systems, 'lines', sn(3) + rn + (m.value.length ? 4 : 3) + sgN); if (ins && ins.text) { L.push(ins.text); insN = ins.count; } } catch (e) { console.warn('[insights] summary part failed', e); }
  L.push(rule, `${sn(3) + rn + (m.value.length ? 4 : 3) + sgN + insN}. WHERE THE DETAIL IS`, rule);
  L.push('This summary is the only document leadership needs; it covers what the separate value, executive risk, quarterly review and customer health reports used to carry for management. The working detail (systems, versions, steps and owners) is in the Operations, Security and Capacity reviews and the technical reports that the storage and security teams use.');
  L.push('');
  return L.join('\n');
}

// ── lint ─────────────────────────────────────────────────────────────────────────────────────────────────
// The definition of a correct slide. A defect found in a real deck becomes a rule here.
function deckLint(spec) {
  const bad = [], err = (i, m) => bad.push(`slide ${i + 1} (${spec.slides[i].type}): ${m}`);
  if (!spec.slides.length) bad.push('deck has no slides');
  const leak = /\b(harvest\w*|undefined|NaN|null|\[object|\$\{)\b|\$\{|\[object/i;
  const strs = o => { const r = []; (function w(x, k) { if (x == null) return; if (typeof x === 'string') { if (k !== 'source' && k !== 'notes' && k !== 'data') r.push(x); } else if (typeof x === 'number') { if (!Number.isFinite(x)) r.push('NaN'); } else if (Array.isArray(x)) x.forEach(v => w(v, k)); else if (typeof x === 'object') Object.keys(x).forEach(kk => w(x[kk], kk)); })(o); return r; };
  spec.slides.forEach((s, i) => {
    if (!s.title || s.title.length > 80) err(i, `title missing or over 80 characters (${(s.title || '').length})`);
    if (!s.notes) err(i, 'no speaker notes');
    if (!s.source) err(i, 'no source line');
    if (s.lead && s.lead.length > 150) err(i, 'lead over 150 characters');
    if (s.callout && s.callout.length > 130) err(i, 'callout over 130 characters');
    if (s.verdict && s.verdict.length > 230) err(i, 'verdict over 230 characters');
    if (s.tiles && (s.tiles.length < 2 || s.tiles.length > 5)) err(i, `${s.tiles.length} tiles (2 to 5 allowed)`);
    (s.tiles || []).forEach(t => { if (String(t.value).length > 8) err(i, `tile value too long: ${t.value}`); if (t.sub && t.sub.length > 60) err(i, `tile text too long: ${t.sub}`); });
    if (s.items && s.items.length > (s.compact ? 8 : 6)) err(i, 'more than 6 rows');
    if (s.type === 'diagram' && !(s.image && s.image.data && s.image.w > 0 && s.image.h > 0)) err(i, 'diagram slide with no picture');
    if (s.type === 'trend') { if (!(s.rows || []).length || s.rows.length > 8) err(i, 'a trend table has 1 to 8 rows'); if ((s.windows || []).length !== 3) err(i, 'a trend table has three periods'); (s.rows || []).forEach(r => { if (String(r.label).length > 44) err(i, 'a measure name is over 44 characters'); (r.cells || []).forEach(c => { if (c && (c.verdict + ' ' + c.then + ' \u2192 ' + c.now).length > 40) err(i, 'a cell is over 40 characters'); }); }); }
    if (s.type === 'scorecard') { if ((s.domains || []).length < 3 || s.domains.length > 6) err(i, 'a scorecard has 3 to 6 areas'); s.domains.forEach(d => { if (d.line.length > 90) err(i, 'an area line is over 90 characters'); }); }
    if (s.type === 'timeline') { if (!(s.cols || []).some(c => c.items.length)) err(i, 'timeline with no actions'); s.cols.forEach(c => { if (c.items.length > 4) err(i, 'more than 4 actions in a column'); c.items.forEach(x => { if (x.length > 78) err(i, 'an action is over 78 characters'); }); }); }
    if (s.type === 'grid') { if (!s.rows || !s.rows.length) err(i, 'grid with no rows'); if ((s.rows || []).length > 6) err(i, 'more than 6 rows'); (s.rows || []).forEach(r => { if (r.cells.length !== s.head.length) err(i, 'a row does not match the header'); r.cells.forEach(c => { if (String(c).length > (s.head.length === 2 ? 130 : 80)) err(i, 'a cell is over 80 characters'); }); }); }
    (s.items || []).forEach(it => { if ((it.what || it.text || '').length > 130) err(i, 'a row is over 130 characters'); });
    (s.items || []).forEach(it => { if (it.who && it.who.length > 32) err(i, 'an owner is over 32 characters: ' + it.who); });
    if (s.rows && s.type === 'plans' && s.rows.length > 6) err(i, 'more than 6 plans');
    if (s.type === 'chart' && !(s.series || []).some(x => x.values.some(v => v > 0))) err(i, 'chart with no data');
    if (s.type === 'twocol') s.cols.forEach(c => { if (c.rows.length > 5) err(i, 'more than 5 rows in a column'); });
    strs(s).forEach(t => { if (leak.test(t)) err(i, `text that should not appear: "${String(t).slice(0, 40)}"`); if (/\b1 (systems|findings|contracts|plans|items)\b/i.test(t)) err(i, `plural after 1: "${t.slice(0, 50)}"`); if (/\.\./.test(t.replace(/…/g, ''))) err(i, 'double full stop'); });
  });
  for (let i = 1; i < spec.slides.length; i++) if (spec.slides[i].title === spec.slides[i - 1].title && spec.slides[i].type !== 'plan') err(i, 'same title as the slide before');
  return bad;
}

// ── renderer ─────────────────────────────────────────────────────────────────────────────────────────────
function _dkChrome(pptx, slide, spec, s, n, total) {
  const c = DK.c;
  slide.background = { color: c.bg };
  slide.addShape('rect', { x: 0, y: 0, w: 0.16, h: DK.H, fill: { color: c.navy }, line: { color: c.navy, width: 0 } });
  slide.addText(_dkTxt(s.title), { x: DK.M, y: 0.38, w: DK.W - 2 * DK.M, h: 0.7, fontFace: DK.font, fontSize: 28, bold: true, color: c.ink, valign: 'top', margin: 0, fit: 'shrink' });
  if (s.lead) slide.addText(_dkTxt(s.lead), { x: DK.M, y: 1.06, w: DK.W - 2 * DK.M, h: 0.4, fontFace: DK.font, fontSize: 15, color: c.mute, valign: 'top', margin: 0 });
  slide.addShape('line', { x: DK.M, y: DK.H - 0.5, w: DK.W - 2 * DK.M, h: 0, line: { color: c.line, width: 0.75 } });
  slide.addText(`${spec.customer}  ·  ${spec.title}  ·  ${spec.date}`, { x: DK.M, y: DK.H - 0.44, w: 7.5, h: 0.3, fontFace: DK.font, fontSize: 10, color: c.mute, margin: 0 });
  slide.addText(_dkTxt(s.source || ''), { x: 6.6, y: DK.H - 0.44, w: 4.9, h: 0.3, fontFace: DK.font, fontSize: 10, color: c.mute, align: 'right', margin: 0 });
  slide.addText(String(n), { x: DK.W - DK.M - 0.5, y: DK.H - 0.44, w: 0.5, h: 0.3, fontFace: DK.font, fontSize: 10, bold: true, color: c.navy, align: 'right', margin: 0 });
  if (s.notes) slide.addNotes(_dkTxt(s.notes));
}
const _dkCard = (slide, x, y, w, h, o) => slide.addShape('roundRect', Object.assign({ x, y, w, h, rectRadius: 0.08, fill: { color: DK.c.card }, line: { color: DK.c.line, width: 0.75 }, shadow: { type: 'outer', color: '000000', opacity: 0.08, blur: 6, offset: 2, angle: 90 } }, o || {}));
function _dkChip(slide, text, tone, x, y, w) {
  slide.addShape('roundRect', { x, y, w: w || 1.2, h: 0.3, rectRadius: 0.15, fill: { color: _dkCol(tone, true) }, line: { color: _dkCol(tone, true), width: 0 } });
  slide.addText(_dkTxt(text), { x, y, w: w || 1.2, h: 0.3, fontFace: DK.font, fontSize: 11, bold: true, color: _dkCol(tone), align: 'center', valign: 'middle', margin: 0 });
}
const _dkHealthTone = h => h === 'GREEN' ? 'good' : h === 'RED' ? 'bad' : h === 'YELLOW' ? 'warn' : 'info';

const _DK_ABOUT = {
  exec: "This presentation is written for the customer's executive sponsors. Its purpose is to show the position of the storage estate and the decisions needed this month. It contains the health score, the risks that need a decision, lifecycle and contract exposure, and the plan ahead. Use it to lead the monthly executive review and to record the decisions taken.",
  ops: "This presentation is written for storage operations and change teams. Its purpose is to show what is ageing and what to upgrade, and in which order. It contains the lifecycle position, the upgrade waves with their target releases, and the support position. Use it to agree the upgrade and maintenance schedule at the monthly review.",
  security: "This presentation is written for security and risk officers. Its purpose is to report the security exposure of the estate and the fixes in order. It contains actively exploited vulnerabilities, the advisories that apply, ransomware protection and hardening gaps. Use it to agree which security fixes to schedule first.",
  summary: "This presentation is written for the customer's leadership and management. Its purpose is to give one view of the estate: where it stands, what changed and what needs attention. It contains the position in six areas, the decisions requested and the next 90 days. Use it as the opening of the monthly management review.",
  capacity: "This presentation is written for storage leads and finance. Its purpose is to show how full the systems are and when they will need more capacity. It contains the capacity position, the growth trend, the systems projected to reach the threshold and the efficiency figures. Use it to plan expansion or data placement before capacity runs out.",
  progress: "This presentation is written for the customer's sponsors and the NetApp account team. Its purpose is to show how far each agreed success plan has moved. It contains each plan's measure, its starting value, today's value and the target. Use it at the regular review to confirm progress and decide what to adjust.",
  cabling: "This presentation is written for storage and data centre teams. Its purpose is to show where cabling, shelf paths or drives need attention. It contains the systems with cabling issues, MetroCluster interconnect status where reported, and the actions to schedule. Use it to agree which cabling checks to carry out first."
};
function _dkTitleSlide(pptx, spec) {
  const c = DK.c, s = pptx.addSlide();
  s.background = { color: c.deep };
  s.addShape('ellipse', { x: 8.4, y: -1.6, w: 7.6, h: 7.6, fill: { color: c.navy }, line: { color: c.navy, width: 0 } });
  s.addShape('ellipse', { x: 10.2, y: 3.4, w: 5.2, h: 5.2, fill: { color: c.teal, transparency: 78 }, line: { color: c.teal, width: 0 } });
  s.addShape('rect', { x: DK.M, y: 2.35, w: 0.9, h: 0.08, fill: { color: c.teal }, line: { color: c.teal, width: 0 } });
  s.addText(_dkTxt(spec.title), { x: DK.M, y: 2.6, w: 9, h: 1.3, fontFace: DK.font, fontSize: 48, bold: true, color: 'FFFFFF', margin: 0, valign: 'top', fit: 'shrink' });
  s.addText(_dkTxt(spec.customer), { x: DK.M, y: 3.95, w: 9, h: 0.6, fontFace: DK.font, fontSize: 26, color: c.teal, margin: 0 });
  s.addText(spec.date, { x: DK.M, y: 4.6, w: 9, h: 0.4, fontFace: DK.font, fontSize: 16, color: 'B8C6D4', margin: 0 });
  const ab = _DK_ABOUT[spec.kind];
  if (ab) {
    s.addText('ABOUT THIS PRESENTATION', { x: DK.M, y: 5.25, w: 8.6, h: 0.3, fontFace: DK.font, fontSize: 11, bold: true, color: c.teal, margin: 0, charSpacing: 1 });
    s.addText(ab, { x: DK.M, y: 5.55, w: 8.6, h: 1.1, fontFace: DK.font, fontSize: 13, color: 'D5DEE8', margin: 0, valign: 'top', fit: 'shrink' });
  }
  if (spec.basis) s.addText(_dkTxt('Data basis: ' + spec.basis + (spec.legend ? '. ' + spec.legend : '')), { x: DK.M, y: 7.02, w: 9.3, h: 0.42, fontFace: DK.font, fontSize: 9, color: '7F93A8', margin: 0, valign: 'top', fit: 'shrink' });
  s.addText('Prepared for the monthly review  ·  Confidential', { x: DK.M, y: 6.75, w: 9, h: 0.3, fontFace: DK.font, fontSize: 11, color: '7F93A8', margin: 0 });
}

function _dkDrawTiles(slide, tiles, y, h) {
  const c = DK.c, n = tiles.length, gap = 0.28, W = DK.W - 2 * DK.M, w = (W - gap * (n - 1)) / n;
  tiles.forEach((t, i) => {
    const x = DK.M + i * (w + gap);
    _dkCard(slide, x, y, w, h);
    slide.addShape('rect', { x, y: y + 0.14, w: 0.07, h: h - 0.28, fill: { color: _dkCol(t.tone) }, line: { color: _dkCol(t.tone), width: 0 } });
    slide.addText(_dkTxt(t.label).toUpperCase(), { x: x + 0.3, y: y + 0.22, w: w - 0.5, h: 0.5, fontFace: DK.font, fontSize: 11, bold: true, color: c.mute, margin: 0, valign: 'top', charSpacing: 1 });
    const um = !t.unit && /^([\d.,]+)\s*([A-Za-z]{1,3})$/.exec(String(t.value)), val = um ? um[1] : t.value, unit = um ? ' ' + um[2] : t.unit;
    slide.addText([{ text: _dkTxt(val), options: { fontSize: n > 4 ? 44 : 54, bold: true, color: _dkCol(t.tone) } }].concat(unit ? [{ text: unit, options: { fontSize: 20, color: c.mute } }] : []),
      { x: x + 0.3, y: y + 0.85, w: w - 0.4, h: 1.0, fontFace: DK.font, margin: 0, valign: 'middle' });
    slide.addShape('line', { x: x + 0.3, y: y + 1.98, w: 0.5, h: 0, line: { color: _dkCol(t.tone), width: 2 } });
    slide.addText(_dkTxt(t.sub || ''), { x: x + 0.3, y: y + 2.1, w: w - 0.5, h: h - 2.25, fontFace: DK.font, fontSize: 14, color: c.text, margin: 0, valign: 'top' });
  });
}
// the callout bar under a list: what the room has to do with it
function _dkCallout(slide, text, y) {
  if (!text) return;
  slide.addShape('roundRect', { x: DK.M, y, w: DK.W - 2 * DK.M, h: 0.62, rectRadius: 0.08, fill: { color: DK.c.tealSoft }, line: { color: DK.c.tealSoft, width: 0 } });
  slide.addShape('rect', { x: DK.M, y: y + 0.1, w: 0.07, h: 0.42, fill: { color: DK.c.teal }, line: { color: DK.c.teal, width: 0 } });
  slide.addText(_dkTxt(text), { x: DK.M + 0.3, y, w: DK.W - 2 * DK.M - 0.5, h: 0.62, fontFace: DK.font, fontSize: 14, bold: true, color: DK.c.navy, valign: 'middle', margin: 0 });
}
// row height for a list: few rows are drawn larger, so a slide with two items does not look empty
const _dkRow = n => n <= 2 ? 1.2 : n === 3 ? 1.1 : n === 4 ? 0.98 : 0.86;

function _dkDraw(pptx, spec, s, n) {
  const c = DK.c, slide = pptx.addSlide(), Wd = DK.W - 2 * DK.M;
  _dkChrome(pptx, slide, spec, s, n);
  const top = s.lead ? 1.75 : 1.4;
  if (s.type === 'headline') {
    const tone = s.verdictTone || 'info';
    _dkCard(slide, DK.M, 1.3, Wd, 1.5);
    slide.addShape('rect', { x: DK.M, y: 1.3, w: 0.14, h: 1.5, fill: { color: _dkCol(tone) }, line: { color: _dkCol(tone), width: 0 } });
    slide.addText(_dkTxt(s.verdict), { x: DK.M + 0.45, y: 1.3, w: Wd - 0.75, h: 1.5, fontFace: DK.font, fontSize: 22, color: c.ink, valign: 'middle', margin: 0, fit: 'shrink' });
    _dkDrawTiles(slide, s.tiles, 3.2, 2.95);
  } else if (s.type === 'kpis') {
    _dkDrawTiles(slide, s.tiles, top + 0.35, 3.2);
    _dkCallout(slide, s.callout, top + 0.35 + 3.2 + 0.35);
  } else if (s.type === 'changes') {
    const x0 = DK.M, w0 = 8.1, rh = s.rows.length <= 3 ? 0.9 : s.rows.length <= 5 ? 0.74 : 0.56, ch = 0.65 + s.rows.length * rh + (s.footnote ? 0.5 : 0.3);   // the card ends above the footer line
    _dkCard(slide, x0, top, w0, ch);
    slide.addText('MEASURE', { x: x0 + 0.3, y: top + 0.2, w: 3.8, h: 0.3, fontFace: DK.font, fontSize: 10, bold: true, color: c.mute, margin: 0, charSpacing: 1 });
    ['THEN', 'NOW'].forEach((h, k) => slide.addText(h, { x: x0 + 4.2 + k * 1.2, y: top + 0.2, w: 1.1, h: 0.3, fontFace: DK.font, fontSize: 10, bold: true, color: c.mute, align: 'center', margin: 0, charSpacing: 1 }));
    s.rows.forEach((r, i) => {
      const y = top + 0.65 + i * rh;
      slide.addShape('line', { x: x0 + 0.3, y: y - 0.04, w: w0 - 0.6, h: 0, line: { color: c.line, width: 0.5 } });
      slide.addText(_dkTxt(r.label), { x: x0 + 0.3, y, w: 3.8, h: rh - 0.1, fontFace: DK.font, fontSize: 16, color: c.text, valign: 'middle', margin: 0 });
      slide.addText(_dkTxt(r.then), { x: x0 + 4.2, y, w: 1.1, h: rh - 0.1, fontFace: DK.font, fontSize: 17, color: c.mute, align: 'center', valign: 'middle', margin: 0 });
      slide.addText(_dkTxt(r.now), { x: x0 + 5.4, y, w: 1.1, h: rh - 0.1, fontFace: DK.font, fontSize: 17, bold: true, color: c.ink, align: 'center', valign: 'middle', margin: 0 });
      _dkChip(slide, r.verdict, r.tone, x0 + 6.65, y + (rh - 0.1 - 0.3) / 2, 1.25);
    });
    if (s.footnote) slide.addText(_dkTxt(s.footnote), { x: x0 + 0.3, y: top + ch - 0.52, w: w0 - 0.6, h: 0.42, fontFace: DK.font, fontSize: 10, color: c.mute, valign: 'middle', margin: 0 });
    const px = x0 + w0 + 0.3, pw = DK.W - DK.M - px, cell = (ch - 1.05) / 3;
    _dkCard(slide, px, top, pw, ch, { fill: { color: c.navy }, line: { color: c.navy, width: 0 } });
    slide.addText('Compared with ' + _dkDay(s.from), { x: px + 0.3, y: top + 0.25, w: pw - 0.6, h: 0.3, fontFace: DK.font, fontSize: 12, color: 'B8C6D4', margin: 0 });
    [['better', 'Better', '5ED6A6'], ['unchanged', 'Unchanged', 'B8C6D4'], ['worse', 'Worse', 'FF8A8A']].forEach(([k, l, col], i) => {
      const y = top + 0.75 + i * cell;
      slide.addText(String(s.tally[k]), { x: px + 0.3, y, w: 1.2, h: cell, fontFace: DK.font, fontSize: 40, bold: true, color: col, margin: 0, valign: 'middle' });
      slide.addText(l, { x: px + 1.5, y, w: pw - 1.8, h: cell, fontFace: DK.font, fontSize: 16, color: 'FFFFFF', margin: 0, valign: 'middle' });
    });
    if (s.partial) _dkCallout(slide, 'Less than 30 days of history is recorded, so this compares a shorter span.', top + ch + 0.3);
  } else if (s.type === 'trend') {
    const x0 = DK.M, w0 = Wd, n = s.rows.length, rh = n > 7 ? 0.46 : 0.52, hh = 1.0, ch = hh + n * rh + (s.footnote ? 0.62 : 0.2);
    _dkCard(slide, x0, top, w0, ch);
    const mw = 3.35, nw = 1.1, ww = (w0 - 0.6 - mw - nw) / 3, cx = k => x0 + 0.3 + mw + nw + k * ww;
    slide.addText('MEASURE', { x: x0 + 0.3, y: top + 0.18, w: mw, h: 0.3, fontFace: DK.font, fontSize: 10, bold: true, color: c.mute, margin: 0, charSpacing: 1 });
    slide.addText('NOW', { x: x0 + 0.3 + mw, y: top + 0.18, w: nw, h: 0.3, fontFace: DK.font, fontSize: 10, bold: true, color: c.mute, align: 'center', margin: 0, charSpacing: 1 });
    s.windows.forEach((w, k) => {
      slide.addText(`${_dfPeriodLabel(w.n).toUpperCase()}${w.partial && !w.short ? ' *' : ''}`, { x: cx(k), y: top + 0.18, w: ww - 0.08, h: 0.3, fontFace: DK.font, fontSize: 10, bold: true, color: c.mute, align: 'center', margin: 0, charSpacing: 1 });
      if (w.short) slide.addText('history too short', { x: cx(k), y: top + 0.5, w: ww - 0.08, h: 0.32, fontFace: DK.font, fontSize: 12, italic: true, color: c.mute, align: 'center', margin: 0 });
      else slide.addText([{ text: w.t.better + ' better', options: { color: c.good, bold: true } }, { text: '  ·  ' + w.t.unchanged + ' same  ·  ', options: { color: c.mute } }, { text: w.t.worse + ' worse', options: { color: c.bad, bold: true } }],
        { x: cx(k), y: top + 0.5, w: ww - 0.08, h: 0.32, fontFace: DK.font, fontSize: 12, align: 'center', margin: 0 });
    });
    s.rows.forEach((r, i) => {
      const y = top + hh + i * rh;
      slide.addShape('line', { x: x0 + 0.3, y: y - 0.02, w: w0 - 0.6, h: 0, line: { color: c.line, width: 0.5 } });
      slide.addText(_dkTxt(r.label), { x: x0 + 0.3, y, w: mw - 0.1, h: rh - 0.06, fontFace: DK.font, fontSize: 13, color: c.text, valign: 'middle', margin: 0, fit: 'shrink' });
      slide.addText(_dkTxt(r.now), { x: x0 + 0.3 + mw, y, w: nw, h: rh - 0.06, fontFace: DK.font, fontSize: 14, bold: true, color: c.ink, align: 'center', valign: 'middle', margin: 0, fit: 'shrink' });
      (r.cells || []).forEach((cell, k) => {
        if (!cell) { slide.addText(s.windows[k] && s.windows[k].short ? '' : 'not recorded', { x: cx(k), y, w: ww - 0.08, h: rh - 0.06, fontFace: DK.font, fontSize: 10, italic: true, color: c.mute, align: 'center', valign: 'middle', margin: 0 }); return; }
        const na = cell.verdict === 'n/a';
        if (!na) slide.addShape('roundRect', { x: cx(k), y: y + 0.03, w: ww - 0.08, h: rh - 0.1, rectRadius: 0.06, fill: { color: _dkCol(cell.tone, true) }, line: { color: _dkCol(cell.tone, true), width: 0 } });
        slide.addText(na ? [{ text: _dkTxt(cell.then), options: { color: c.mute, fontSize: 12 } }] : [{ text: cell.verdict + '  ', options: { bold: true, color: _dkCol(cell.tone), fontSize: 11 } }, { text: _dkTxt(cell.then) + ' → ' + _dkTxt(cell.now), options: { color: _dkCol(cell.tone), fontSize: 10 } }],
          { x: cx(k), y: y + 0.03, w: ww - 0.08, h: rh - 0.1, fontFace: DK.font, align: 'center', valign: 'middle', margin: 0, fit: 'shrink' });
      });
    });
    if (s.footnote) slide.addText(_dkTxt(s.footnote), { x: x0 + 0.3, y: top + ch - 0.6, w: w0 - 0.6, h: 0.5, fontFace: DK.font, fontSize: 10, color: c.mute, valign: 'middle', margin: 0 });
  } else if (s.type === 'diagram') {
    const im = s.image, bw = Wd, bh = 7.5 - top - 0.95, k = Math.min(bw / im.w, bh / im.h), w = im.w * k, h = im.h * k;
    _dkCard(slide, DK.M, top, Wd, h + 0.3);
    slide.addImage({ data: 'data:image/png;base64,' + im.data, x: DK.M + (Wd - w) / 2, y: top + 0.15, w, h });
  } else if (s.type === 'findings') {
    const rh = s.compact ? 0.64 : _dkRow(s.items.length);
    s.items.forEach((it, i) => {
      const y = top + i * rh, h = rh - (s.compact ? 0.1 : 0.14);
      _dkCard(slide, DK.M, y, Wd, h);
      slide.addShape('rect', { x: DK.M, y: y + 0.1, w: 0.07, h: h - 0.2, fill: { color: _dkCol(it.tone) }, line: { color: _dkCol(it.tone), width: 0 } });
      _dkChip(slide, it.label || (it.sev === 'critical' ? 'Critical' : 'High'), it.tone, DK.M + 0.3, y + (h - 0.3) / 2, 1.2);
      slide.addText(_dkTxt(it.text), { x: DK.M + 1.75, y, w: Wd - 3.85, h, fontFace: DK.font, fontSize: s.compact ? (String(it.text).length > 90 ? 12 : 14) : (String(it.text).length > 110 ? 14 : 16), color: c.text, valign: 'middle', margin: 0, fit: 'shrink' });
      slide.addText([{ text: String(it.systems), options: { fontSize: 24, bold: true, color: c.ink } }, { text: (it.unit || 'system') + (it.systems === 1 ? '' : 's') ? '  ' + ((it.unit || 'system') + (it.systems === 1 ? '' : 's')) : '', options: { fontSize: 12, color: c.mute } }], { x: DK.W - DK.M - 2.0, y, w: 1.8, h, fontFace: DK.font, align: 'right', valign: 'middle', margin: 0 });
    });
  } else if (s.type === 'chart') {
    const cw = 7.6;
    _dkCard(slide, DK.M, 1.3, cw, 5.3);
    const data = s.series.map(x => ({ name: x.name, labels: s.labels, values: x.values }));
    const hz = !!s.horizontal;
    if (s.kind === 'line') {
      slide.addChart((pptx.charts || pptx.ChartType).LINE, data, { x: DK.M + 0.2, y: 1.45, w: cw - 0.4, h: 5.0, chartColors: s.series.map(x => x.color), lineSize: 3, lineDataSymbolSize: 7, showLegend: s.series.length > 1, legendPos: 'b', legendFontFace: DK.font, legendFontSize: 12, legendColor: c.text,
        catAxisLabelFontFace: DK.font, catAxisLabelFontSize: 12, catAxisLabelColor: c.text, valAxisLabelFontSize: 11, valAxisLabelColor: c.mute, valGridLine: { color: c.line, size: 0.5 }, catGridLine: { style: 'none' }, showValue: false });
    } else
    slide.addChart((pptx.charts || pptx.ChartType).BAR, data, { x: DK.M + 0.2, y: 1.45, w: cw - 0.4, h: 5.0, barDir: hz ? 'bar' : 'col', barGrouping: 'clustered', chartColors: (s.series.length === 1 && s.series[0].colors) ? s.series[0].colors : s.series.map(x => x.color), showLegend: !hz, legendPos: 'b', legendFontFace: DK.font, legendFontSize: 12, legendColor: c.text,
      catAxisLabelFontFace: DK.font, catAxisLabelFontSize: 13, catAxisLabelColor: c.text, valAxisLabelFontSize: 11, valAxisLabelColor: c.mute, valGridLine: { color: c.line, size: 0.5 }, catGridLine: { style: 'none' }, showValue: true, dataLabelFormatCode: s.labelFmt || '#,##0', dataLabelFontSize: 12, dataLabelFontBold: true, dataLabelColor: c.ink, dataLabelPosition: 'outEnd', barGapWidthPct: 60, valAxisMinVal: 0 });
    const px = DK.M + cw + 0.3, pw = DK.W - DK.M - px;
    s.points.forEach((p, i) => {
      const y = 1.3 + i * 1.8;
      _dkCard(slide, px, y, pw, 1.64);
      slide.addShape('ellipse', { x: px + 0.25, y: y + 0.61, w: 0.42, h: 0.42, fill: { color: c.teal }, line: { color: c.teal, width: 0 } });
      slide.addText(String(i + 1), { x: px + 0.25, y: y + 0.61, w: 0.42, h: 0.42, fontFace: DK.font, fontSize: 14, bold: true, color: 'FFFFFF', align: 'center', valign: 'middle', margin: 0 });
      slide.addText(_dkTxt(p), { x: px + 0.85, y: y + 0.12, w: pw - 1.05, h: 1.4, fontFace: DK.font, fontSize: 14, color: c.text, valign: 'middle', margin: 0 });
    });
  } else if (s.type === 'twocol') {
    const gap = 0.3, w = (Wd - gap * (s.cols.length - 1)) / s.cols.length;
    s.cols.forEach((col, k) => {
      const x = DK.M + k * (w + gap);
      _dkCard(slide, x, 1.3, w, 5.3);
      slide.addText(_dkTxt(col.head).toUpperCase(), { x: x + 0.3, y: 1.5, w: w - 0.6, h: 0.3, fontFace: DK.font, fontSize: 11, bold: true, color: c.mute, margin: 0, charSpacing: 1 });
      slide.addText(col.big, { x: x + 0.3, y: 1.85, w: 1.6, h: 0.95, fontFace: DK.font, fontSize: 54, bold: true, color: _dkCol(col.tone), margin: 0, valign: 'middle' });
      slide.addText(_dkTxt(col.bigSub), { x: x + 0.55 + 0.5 * col.big.length, y: 1.85, w: w - 1.2 - 0.5 * col.big.length, h: 0.95, fontFace: DK.font, fontSize: 15, color: c.text, margin: 0, valign: 'middle' });
      if (!col.rows.length) slide.addText('Nothing to report.', { x: x + 0.3, y: 3.2, w: w - 0.6, h: 0.4, fontFace: DK.font, fontSize: 14, color: c.mute, margin: 0 });
      col.rows.forEach((r, i) => {
        const y = 3.1 + i * 0.62;
        slide.addShape('line', { x: x + 0.3, y: y - 0.04, w: w - 0.6, h: 0, line: { color: c.line, width: 0.5 } });
        slide.addText(_dkTxt(r.name), { x: x + 0.3, y, w: w - 2.8, h: 0.34, fontFace: DK.font, fontSize: 14, bold: true, color: c.ink, margin: 0, valign: 'middle' });
        slide.addText(_dkTxt(r.when), { x: x + 0.3, y: y + 0.27, w: w - 2.8, h: 0.28, fontFace: DK.font, fontSize: 11, color: c.mute, margin: 0, valign: 'middle' });
        _dkChip(slide, r.tag, r.tone, x + w - 2.35, y + 0.1, 2.05);
      });
      if (col.more) slide.addText('and ' + col.more + ' more in the full report', { x: x + 0.3, y: 6.15, w: w - 0.6, h: 0.3, fontFace: DK.font, fontSize: 11, italic: true, color: c.mute, margin: 0 });
    });
  } else if (s.type === 'scorecard') {
    const tone = s.verdictTone || 'info';
    _dkCard(slide, DK.M, 1.3, Wd, 1.2);
    slide.addShape('rect', { x: DK.M, y: 1.3, w: 0.14, h: 1.2, fill: { color: _dkCol(tone) }, line: { color: _dkCol(tone), width: 0 } });
    slide.addText(_dkTxt(s.verdict), { x: DK.M + 0.45, y: 1.3, w: Wd - 0.75, h: 1.2, fontFace: DK.font, fontSize: 20, color: c.ink, valign: 'middle', margin: 0, fit: 'shrink' });
    const gap = 0.28, cw = (Wd - gap * 2) / 3, ch = 1.8;
    s.domains.forEach((d, i) => {
      const x = DK.M + (i % 3) * (cw + gap), y = 2.75 + Math.floor(i / 3) * (ch + 0.22);
      _dkCard(slide, x, y, cw, ch);
      slide.addShape('rect', { x, y: y + 0.14, w: 0.07, h: ch - 0.28, fill: { color: _dkCol(d.tone) }, line: { color: _dkCol(d.tone), width: 0 } });
      slide.addText(_dkTxt(d.name), { x: x + 0.3, y: y + 0.18, w: cw - 1.75, h: 0.5, fontFace: DK.font, fontSize: 16, bold: true, color: c.ink, margin: 0, valign: 'top' });
      _dkChip(slide, d.status, d.tone, x + cw - 1.3, y + 0.2, 1.05);
      slide.addText(_dkTxt(d.line), { x: x + 0.3, y: y + 0.8, w: cw - 0.55, h: ch - 0.95, fontFace: DK.font, fontSize: 14, color: c.text, margin: 0, valign: 'top' });
    });
  } else if (s.type === 'timeline') {
    const gap = 0.28, cw = (Wd - gap * 2) / 3, tones = ['bad', 'warn', 'info'];
    s.cols.forEach((col, i) => {
      const x = DK.M + i * (cw + gap), y = top;
      _dkCard(slide, x, y, cw, 4.5);
      slide.addShape('rect', { x, y, w: cw, h: 0.1, fill: { color: _dkCol(tones[i]) }, line: { color: _dkCol(tones[i]), width: 0 } });
      slide.addText(_dkTxt(col.head), { x: x + 0.3, y: y + 0.25, w: cw - 0.6, h: 0.5, fontFace: DK.font, fontSize: 20, bold: true, color: c.ink, margin: 0, valign: 'middle' });
      if (!col.items.length) slide.addText('Nothing scheduled.', { x: x + 0.3, y: y + 1.0, w: cw - 0.6, h: 0.4, fontFace: DK.font, fontSize: 14, italic: true, color: c.mute, margin: 0 });
      col.items.forEach((it, k) => {
        const yy = y + 1.0 + k * 0.85;
        slide.addShape('ellipse', { x: x + 0.3, y: yy + 0.1, w: 0.16, h: 0.16, fill: { color: _dkCol(tones[i]) }, line: { color: _dkCol(tones[i]), width: 0 } });
        slide.addText(_dkTxt(it), { x: x + 0.6, y: yy, w: cw - 0.9, h: 0.75, fontFace: DK.font, fontSize: 14, color: c.text, margin: 0, valign: 'top' });
      });
    });
  } else if (s.type === 'grid') {
    const n = s.rows.length, rh = n <= 3 ? 1.0 : n <= 4 ? 0.9 : n <= 5 ? 0.82 : 0.74, xs = []; let acc = DK.M + 0.3;
    s.widths.forEach(w => { xs.push(acc); acc += w; });
    s.head.forEach((h, k) => slide.addText(String(h).toUpperCase(), { x: xs[k], y: top - 0.32, w: s.widths[k] - 0.1, h: 0.28, fontFace: DK.font, fontSize: 10, bold: true, color: c.mute, margin: 0, charSpacing: 1 }));
    s.rows.forEach((r, i) => {
      const y = top + i * rh, h = rh - 0.14;
      _dkCard(slide, DK.M, y, Wd, h);
      r.cells.forEach((cell, k) => slide.addText(_dkTxt(cell), { x: xs[k], y, w: s.widths[k] - 0.15, h, fontFace: DK.font, fontSize: k === 0 ? 15 : 13, bold: k === 0 || !!(r.tones && r.tones[k]), color: r.tones && r.tones[k] ? _dkCol(r.tones[k]) : k === 0 ? c.ink : c.text, valign: 'middle', margin: 0, fit: 'shrink' }));
      if (r.chip) _dkChip(slide, r.chip.text, r.chip.tone, DK.W - DK.M - 1.75, y + (h - 0.3) / 2, 1.55);
    });
    if (s.more) slide.addText('and ' + s.more + ' more in the report', { x: DK.M, y: top + n * rh - 0.08, w: Wd, h: 0.3, fontFace: DK.font, fontSize: 11, italic: true, color: c.mute, margin: 0 });
    _dkCallout(slide, s.callout, Math.max(top + n * rh + 0.25, 5.85));
  } else if (s.type === 'plans') {
    const rh = _dkRow(s.rows.length);
    slide.addText('BASELINE  →  NOW  →  TARGET', { x: DK.M + 4.7 + 3.4 + 0.2, y: top - 0.32, w: 2.6, h: 0.28, fontFace: DK.font, fontSize: 10, bold: true, color: c.mute, margin: 0, charSpacing: 1 });
    s.rows.forEach((r, i) => {
      const y = top + i * rh, h = rh - 0.14;
      _dkCard(slide, DK.M, y, Wd, h);
      slide.addText(_dkTxt(r.name), { x: DK.M + 0.3, y, w: 4.2, h, fontFace: DK.font, fontSize: 16, bold: true, color: c.ink, valign: 'middle', margin: 0 });
      const bx = DK.M + 4.7, bw = 3.4, by = y + h / 2 - 0.09;
      slide.addShape('roundRect', { x: bx, y: by, w: bw, h: 0.18, rectRadius: 0.09, fill: { color: c.line }, line: { color: c.line, width: 0 } });
      if (r.frac > 0.01) slide.addShape('roundRect', { x: bx, y: by, w: Math.max(0.18, bw * r.frac), h: 0.18, rectRadius: 0.09, fill: { color: _dkCol(_dkHealthTone(r.health)) }, line: { color: _dkCol(_dkHealthTone(r.health)), width: 0 } });
      slide.addText(`${r.base}  →  ${r.now}  →  ${r.tgt}`, { x: bx + bw + 0.2, y, w: 2.3, h, fontFace: DK.font, fontSize: 14, color: c.text, valign: 'middle', margin: 0 });
      _dkChip(slide, r.healthLabel || '', _dkHealthTone(r.health), DK.W - DK.M - 1.55, y + (h - 0.3) / 2, 1.3);
    });
    if (s.more) slide.addText('and ' + s.more + ' more objectives in the progress deck', { x: DK.M, y: top + s.rows.length * rh + 0.02, w: Wd, h: 0.3, fontFace: DK.font, fontSize: 11, italic: true, color: c.mute, margin: 0 });
  } else if (s.type === 'plan') {
    const tone = _dkHealthTone(s.health), lw = 5.4;
    _dkCard(slide, DK.M, 1.3, lw, 5.3);
    _dkChip(slide, s.healthLabel || '', tone, DK.M + 0.3, 1.6, 1.4);
    slide.addText(_dkTxt(s.measure).toUpperCase(), { x: DK.M + 0.3, y: 2.3, w: lw - 0.6, h: 0.5, fontFace: DK.font, fontSize: 11, bold: true, color: c.mute, margin: 0, valign: 'top', charSpacing: 1 });
    [['Baseline', s.base], ['Now', s.now], ['Target', s.tgt]].forEach(([l, v], k) => {
      const x = DK.M + 0.3 + k * 1.65;
      slide.addText(String(v), { x, y: 3.0, w: 1.55, h: 0.9, fontFace: DK.font, fontSize: k === 1 ? 44 : (String(v).length > 6 ? 20 : 32), bold: true, color: k === 1 ? _dkCol(tone) : c.ink, margin: 0, valign: 'middle', fit: 'shrink' });
      slide.addText(l, { x, y: 3.9, w: 1.55, h: 0.3, fontFace: DK.font, fontSize: 12, color: c.mute, margin: 0 });
    });
    slide.addShape('roundRect', { x: DK.M + 0.3, y: 4.85, w: lw - 0.6, h: 0.22, rectRadius: 0.11, fill: { color: c.line }, line: { color: c.line, width: 0 } });
    if (s.frac > 0.01) slide.addShape('roundRect', { x: DK.M + 0.3, y: 4.85, w: Math.max(0.22, (lw - 0.6) * s.frac), h: 0.22, rectRadius: 0.11, fill: { color: _dkCol(tone) }, line: { color: _dkCol(tone), width: 0 } });
    slide.addText(`${Math.round(s.frac * 100)}% of the way to the target${s.end ? ', due ' + s.end : ''}${s.elapsed != null ? ' (' + Math.round(s.elapsed * 100) + '% of the time gone)' : ''}`, { x: DK.M + 0.3, y: 5.2, w: lw - 0.6, h: 0.55, fontFace: DK.font, fontSize: 14, color: c.text, margin: 0, valign: 'top' });
    const rx = DK.M + lw + 0.3, rw = DK.W - DK.M - rx;
    _dkCard(slide, rx, 1.3, rw, 2.75);
    if (s.trend) {
      slide.addChart((pptx.charts || pptx.ChartType).LINE, [{ name: s.measure, labels: s.trend.labels, values: s.trend.values }], { x: rx + 0.15, y: 1.4, w: rw - 0.3, h: 2.55, chartColors: [_dkCol(tone)], lineSize: 3, lineDataSymbolSize: 7, showLegend: false, catAxisLabelFontFace: DK.font, catAxisLabelFontSize: 10, catAxisLabelColor: c.mute, valAxisLabelFontSize: 10, valAxisLabelColor: c.mute, valGridLine: { color: c.line, size: 0.5 }, catGridLine: { style: 'none' }, showTitle: true, title: 'Trend', titleFontSize: 11, titleColor: c.mute, titleFontFace: DK.font });
    } else {
      const tot = s.systems.reduce((a, x) => a + x[1], 0) || 1, bx = rx + 0.3, bw = rw - 0.6;
      slide.addText('SYSTEMS COVERED BY THIS PLAN', { x: bx, y: 1.5, w: bw, h: 0.3, fontFace: DK.font, fontSize: 10, bold: true, color: c.mute, margin: 0, charSpacing: 1 });
      let off = 0;
      s.systems.forEach(([l, v, t]) => { if (!v) return; const w = bw * v / tot; slide.addShape('rect', { x: bx + off, y: 1.95, w, h: 0.4, fill: { color: _dkCol(t) }, line: { color: 'FFFFFF', width: 1.5 } }); off += w; });
      s.systems.forEach(([l, v, t], k) => {
        const x = bx + k * (bw / 3);
        slide.addText(String(v), { x, y: 2.6, w: bw / 3 - 0.1, h: 0.7, fontFace: DK.font, fontSize: 34, bold: true, color: _dkCol(t), margin: 0, valign: 'middle' });
        slide.addText(l, { x, y: 3.3, w: bw / 3 - 0.1, h: 0.3, fontFace: DK.font, fontSize: 12, color: c.mute, margin: 0 });
      });
    }
    if (s.trend) s.systems.forEach(([l, v, t], k) => {
      const x = DK.M + 0.3 + k * 1.65;
      slide.addText(String(v), { x, y: 5.8, w: 1.5, h: 0.5, fontFace: DK.font, fontSize: 22, bold: true, color: _dkCol(t), margin: 0, valign: 'middle' });
      slide.addText(l, { x, y: 6.22, w: 1.55, h: 0.3, fontFace: DK.font, fontSize: 12, color: c.mute, margin: 0 });
    });
    _dkCard(slide, rx, 4.25, rw, 2.35);
    slide.addText('MILESTONES', { x: rx + 0.3, y: 4.38, w: 3, h: 0.28, fontFace: DK.font, fontSize: 10, bold: true, color: c.mute, margin: 0, charSpacing: 1 });
    const mt = { done: ['good', 'Done'], doing: ['info', 'In progress'], todo: ['mute', 'Not started'], late: ['bad', 'Late'] };
    s.ms.forEach((m, i) => {
      const y = 4.72 + i * 0.37, t = mt[m.status] || mt.todo;
      slide.addShape('ellipse', { x: rx + 0.3, y: y + 0.09, w: 0.16, h: 0.16, fill: { color: _dkCol(t[0]) }, line: { color: _dkCol(t[0]), width: 0 } });
      slide.addText(_dkTxt(m.name), { x: rx + 0.6, y, w: rw - 2.95, h: 0.34, fontFace: DK.font, fontSize: 11, color: c.text, margin: 0, valign: 'middle' });
      slide.addText(_dkTxt(m.due), { x: rx + rw - 2.35, y, w: 1.15, h: 0.34, fontFace: DK.font, fontSize: 11, color: c.mute, margin: 0, align: 'right', valign: 'middle' });
      slide.addText(t[1], { x: rx + rw - 1.15, y, w: 0.95, h: 0.34, fontFace: DK.font, fontSize: 11, bold: true, color: _dkCol(t[0]), margin: 0, align: 'right', valign: 'middle' });
    });
  } else if (s.type === 'decisions') {
    const hw = s.headWho || 'Owner', hn = s.headWhen || 'By when', rh = _dkRow(s.items.length);
    slide.addText(hw.toUpperCase(), { x: DK.M + 7.7, y: top - 0.32, w: 2.8, h: 0.28, fontFace: DK.font, fontSize: 10, bold: true, color: c.mute, margin: 0, charSpacing: 1 });
    slide.addText(hn.toUpperCase(), { x: DK.W - DK.M - 1.9, y: top - 0.32, w: 1.7, h: 0.28, fontFace: DK.font, fontSize: 10, bold: true, color: c.mute, margin: 0, charSpacing: 1 });
    s.items.forEach((it, i) => {
      const y = top + i * rh, h = rh - 0.14, dot = it.tone ? _dkCol(it.tone) : c.navy;
      _dkCard(slide, DK.M, y, Wd, h);
      slide.addShape('ellipse', { x: DK.M + 0.22, y: y + (h - 0.5) / 2, w: 0.5, h: 0.5, fill: { color: dot }, line: { color: dot, width: 0 } });
      slide.addText(String(i + 1), { x: DK.M + 0.22, y: y + (h - 0.5) / 2, w: 0.5, h: 0.5, fontFace: DK.font, fontSize: 16, bold: true, color: 'FFFFFF', align: 'center', valign: 'middle', margin: 0 });
      slide.addText(_dkTxt(it.what), { x: DK.M + 1.0, y, w: 6.4, h, fontFace: DK.font, fontSize: 15, color: c.ink, valign: 'middle', margin: 0, fit: 'shrink' });
      slide.addText(_dkTxt(it.who), { x: DK.M + 7.7, y, w: 2.5, h, fontFace: DK.font, fontSize: 13, color: c.text, valign: 'middle', margin: 0, fit: 'shrink' });
      slide.addText(_dkTxt(it.when), { x: DK.W - DK.M - 1.9, y, w: 1.75, h, fontFace: DK.font, fontSize: 13, bold: true, color: c.navy, valign: 'middle', margin: 0 });
    });
    const after = top + s.items.length * rh;
    if (s.more) slide.addText('and ' + s.more + ' more in the report', { x: DK.M, y: after - 0.08, w: Wd, h: 0.3, fontFace: DK.font, fontSize: 11, italic: true, color: c.mute, margin: 0 });
    _dkCallout(slide, s.callout, Math.max(after + 0.3, 5.85));
  }
}

function deckRender(spec) {
  if (typeof window.PptxGenJS !== 'function') throw new Error('pptxgen.bundle.js did not load');
  const pptx = new window.PptxGenJS();
  pptx.defineLayout({ name: 'ARIA_WIDE', width: DK.W, height: DK.H }); pptx.layout = 'ARIA_WIDE';
  pptx.author = ''; pptx.company = ''; pptx.title = spec.title + ' - ' + spec.customer;
  _dkTitleSlide(pptx, spec);
  spec.slides.forEach((s, i) => _dkDraw(pptx, spec, s, i + 2));
  return pptx;
}

// The library sizes the notes page as the slide turned on its side (7.5 x 13.3 inches), which does not fit the notes master it ships, so the speaker notes
// came out as a strip across the top of the page. The notes page is set to the standard 7.5 x 10 inches the master is drawn for.
async function deckBlob(spec) {
  if (typeof _ensurePptx === 'function') await _ensurePptx();
  const buf = await deckRender(spec).write({ outputType: 'arraybuffer' });
  if (typeof JSZip !== 'function') return new Blob([buf], { type: 'application/vnd.openxmlformats-officedocument.presentationml.presentation' });
  const zip = await JSZip.loadAsync(buf), f = zip.file('ppt/presentation.xml');
  if (f) zip.file('ppt/presentation.xml', (await f.async('string')).replace(/<p:notesSz[^>]*\/>/, '<p:notesSz cx="6858000" cy="9144000"/>'));
  return zip.generateAsync({ type: 'blob', mimeType: 'application/vnd.openxmlformats-officedocument.presentationml.presentation', compression: 'DEFLATE' });
}

// ── entry points ─────────────────────────────────────────────────────────────────────────────────────────
const DECK_KINDS = { exec: { build: deckBuild_exec, label: 'Executive Review' }, ops: { build: deckBuild_ops, label: 'Operations and Lifecycle Review' }, security: { build: deckBuild_security, label: 'Security and Compliance Review' }, summary: { build: deckBuild_summary, label: 'Management Summary' }, capacity: { build: deckBuild_capacity, label: 'Capacity and Efficiency Review' }, progress: { build: deckBuild_progress, label: 'Success Plan Progress' }, cabling: { build: deckBuild_cabling, label: 'Cabling and Shelves Review' } };
function _deckScope() {
  try { if (typeof _stageEnsure === 'function') _stageEnsure(null); } catch (_e) { /* staging is an optimisation only */ }   // the scope the Deliverables page is on, as downloadDeliverable() reads it
  let systems = [], title = 'All_Systems';
  const _pc = typeof _plannerCustomerScope === 'function' ? _plannerCustomerScope() : null;
  const _ps = typeof _plannerSetScope === 'function' ? _plannerSetScope() : null;
  if (_ps) { systems = _ps.systems; title = _ps.title; }
  else if (_pc) { systems = state.systems.filter(s => s.customerName === _pc); title = 'Customer_' + _pc; }
  else if (state.activeFilterType === 'ALL') { systems = getFilteredSystems(); if ((state.activeSearchQuery || '').trim()) title = 'Filtered_Portfolio'; }
  else if (state.activeFilterType === 'CUSTOMER') { systems = state.systems.filter(s => s.customerName === state.activeFilterValue); title = 'Customer_' + state.activeFilterValue; }
  else if (state.activeFilterType === 'GROUP') { const g = state.groups.find(x => x.id === state.activeFilterValue); if (g) { systems = state.systems.filter(s => g.systemSerials.includes(s.serialNumber)); title = 'Group_' + g.name; } }
  else if (state.activeFilterType === 'WATCHLIST') { const w = state.watchlists.find(x => x.id === state.activeFilterValue); if (w) { systems = state.systems.filter(s => w.systemSerials.includes(s.serialNumber)); title = 'Watchlist_' + w.name; } }
  return { systems, title };
}
// Marks what was read directly in a deck: the cells of the grid tables (the same cells the Word documents mark, found by _dfMarkRows), and the tiles and charts, which add up many systems. A figure that adds
// up systems includes the directly read ones: a dagger on a tile (and a note in the source line of a chart) when the scope holds a system Active IQ does not list, a double dagger when a value it adds up
// (the tile's or chart's own subject, found by the same column names) was filled from a direct read. Each slide that carries a mark says so in its source line.
function _dkMarkDirect(spec, systems) {
  const maps = _dfDirectMaps(systems), sy = (systems || []).filter(Boolean);
  if (!maps.flag.size && !maps.fills.size) return;
  const direct = sy.some(x => x._direct), keys = new Set(); sy.forEach(x => Object.keys(x._directFilled || {}).forEach(k => keys.add(k)));
  const aiqOnly = /(^|[^a-z])cases?([^a-z]|$)|contract|health score|downtime|sustainab/i;   // figures only Active IQ supplies: a directly read system adds nothing to them
  const about = t => [...keys].some(k => ((_DF_DIRECT_COLS.find(q => q[0] === k) || [])[1] || /^$/).test(String(t || '')));
  const note = used => ['\u2020', '\u2021'].filter(m => used.has(m)).map(m => m === '\u2020' && direct && !used.grid ? '\u2020 the scope includes systems read directly from the system itself; Active IQ does not list them.' : _DF_DIRECT_NOTE[m]).join(' ');
  const all = new Set();
  (spec.slides || []).forEach(sl => {
    const used = new Set();
    if (sl.type === 'grid' && sl.head && sl.rows) { used.grid = true; _dfMarkRows([sl.head.slice()].concat(sl.rows.map(r => r.cells)), maps).forEach(m => used.add(m));
      if (!used.size && direct) { used.add('†'); used.grid = false; }   // a grid that names no system (counts only) in a scope that holds systems read directly: the source line says the figures include them
    }
    if (sl.tiles && sl.tiles.length) sl.tiles.forEach(t => { const m = aiqOnly.test(String(t.label || '')) ? '' : (direct ? '\u2020' : (about(t.label) ? '\u2021' : '')); if (m && !/[\u2020\u2021]$/.test(t.label)) { t.label = t.label + ' ' + m; used.add(m); } });
    const lab = (o, f) => { const m = aiqOnly.test(String(o[f] || '')) ? '' : (direct ? '†' : (about(o[f]) ? '‡' : '')); if (m && o[f] && !/[†‡]$/.test(o[f])) { o[f] = o[f] + ' ' + m; used.add(m); } };   // figures that add up the scope's systems: the label carries the mark
    if ((sl.type === 'changes' || sl.type === 'trend') && sl.rows) sl.rows.forEach(r => lab(r, 'label'));
    if (sl.type === 'plans' && sl.rows) sl.rows.forEach(r => lab(r, 'name'));
    if (sl.type === 'plan') lab(sl, 'measure');
    if (sl.type === 'scorecard' && sl.domains) sl.domains.forEach(r => lab(r, 'name'));
    if (sl.type === 'twocol' && sl.cols) sl.cols.forEach(r => lab(r, 'head'));
    if (sl.type === 'chart') { const m = direct ? '\u2020' : (about([sl.title].concat(sl.labels || [], (sl.series || []).map(q => q.name)).join(' ')) ? '\u2021' : ''); if (m) used.add(m); }
    const tl = sl.type === 'timeline' && sl.cols ? sl.cols.map(c => c.items.map(x => ({ text: x }))) : null;   // timeline: the actions of each column are text lines, marked like findings
    if (tl || ((sl.type === 'findings' || sl.type === 'decisions') && sl.items)) {   // text lists: a directly read system is marked where it is named, and the source line says the counts include such systems
      const fld = sl.type === 'decisions' ? 'what' : 'text', bs = String.fromCharCode(92), esc = k => k.replace(/[^A-Za-z0-9 ]/g, c => bs + c), names = [...maps.flag.keys()].filter(k => k.length > 2).sort((p, q) => q.length - p.length);
      const rx = names.length ? new RegExp('(^|[^A-Za-z0-9_-])(' + names.map(esc).join('|') + ')(?![A-Za-z0-9_-])(?! [†‡])', 'gi') : null;
      const wset = z => new Set(String(z || '').toLowerCase().replace(/[^a-z0-9 ]/g, ' ').split(' ').filter(w => w.length > 3)), sameWords = (a, b) => { const x = wset(a), y = wset(b); if (!x.size || !y.size) return false; let n = 0; x.forEach(w => { if (y.has(w)) n++; }); return n / Math.min(x.size, y.size) >= 0.6; };
      const dRisks = sy.filter(x => x._direct).reduce((a, x) => a.concat((x.risks || []).map(r => r.description || r.title || '')), []).filter(Boolean);
      (tl ? [].concat(...tl) : sl.items).forEach(it => {
        let t = String(it[fld] == null ? '' : it[fld]);
        if (rx) t = t.replace(rx, (m, pre, nm) => { used.add('†'); return pre + nm + ' †'; });
        if (fld === 'text' && t.indexOf('†') < 0 && dRisks.some(r => sameWords(r, t))) { t += ' †'; used.add('†'); }   // a finding that a directly read system carries
        if (!direct && !/[†‡]$/.test(t) && about(t)) { t += ' ‡'; used.add('‡'); }
        it[fld] = t;
      });
      if (tl) sl.cols.forEach((c, i) => { c.items = tl[i].map(o => o.text); });
      used.grid = true;
    }
    if (sl.type === 'diagram') {   // the drawing of one system: marked by the system it shows, and said to come from the direct read where the system is not listed by Active IQ
      const nm = String(sl.title || '').split(':')[0].trim().toLowerCase(), f = maps.fills.get(nm), mk = maps.flag.get(nm) || (f && f.keys.has('cabling') ? '‡' : '');
      if (mk) { sl.title = sl.title + ' ' + mk; used.add(mk); used.grid = true; if (mk === '†' && sl.lead) sl.lead = sl.lead.split('what Active IQ flags').join('what the direct read flags'); }
    }
    used.forEach(m => all.add(m));
    if (used.size) sl.source = (sl.source || '') + '  \u00b7  ' + note(used);
  });
  spec.legend = ['†', '‡'].filter(m => all.has(m)).map(m => _DF_DIRECT_NOTE[m]).join(' ');
}
// A slide never cuts a list: rows, items and column entries beyond what one slide holds continue on following slides ("1 of 3").
function _dkPaginate(spec) {
  const out = [];
  spec.slides.forEach(sl => {
    const key = Array.isArray(sl.rows) && (sl.type === 'grid' || sl.type === 'plans') ? 'rows' : (Array.isArray(sl.items) && sl.type !== 'timeline' ? 'items' : null);
    let cap = key === 'rows' ? 6 : (sl.type === 'decisions' ? 5 : 6);
    const compact = sl.type === 'findings' && key === 'items' && sl.items.length > 12;   // a long run of findings is set in tighter rows, 8 to a slide
    if (compact) cap = 8;
    if (key && sl[key].length > cap) {
      const n = Math.ceil(sl[key].length / cap), size = Math.ceil(sl[key].length / n);   // pages of even length, never one row alone on the last page
      for (let k = 0; k < n; k++) out.push(Object.assign({}, sl, { [key]: sl[key].slice(k * size, (k + 1) * size), more: 0, compact, title: sl.title + ' (' + (k + 1) + ' of ' + n + ')', lead: k ? 'Continued from the previous slide.' : sl.lead }));
      return;
    }
    if ((sl.type === 'twocol' || sl.type === 'timeline') && Array.isArray(sl.cols)) {
      const f = sl.type === 'twocol' ? 'rows' : 'items', c2 = sl.type === 'twocol' ? 5 : 4, n = Math.max(1, ...sl.cols.map(c => Math.ceil((c[f] || []).length / c2)));
      if (n > 1) { for (let k = 0; k < n; k++) out.push(Object.assign({}, sl, { title: sl.title + ' (' + (k + 1) + ' of ' + n + ')', cols: sl.cols.map(c => Object.assign({}, c, { [f]: (c[f] || []).slice(k * c2, (k + 1) * c2), more: 0 })).filter(c => k === 0 || c[f].length) })); return; }
    }
    out.push(sl);
  });
  spec.slides = out;
}
function deckSpec(kind, systems, scopeTitle) {
  const n = (systems || []).filter(x => x && x._direct).length;
  const m = (systems || []).filter(x => x && x._directFilled && Object.keys(x._directFilled).length).length;   // Active IQ systems with values the direct read supplied
  _dkOrigin = n && n === (systems || []).length ? 'direct' : (n || m ? 'both' : 'aiq');
  const spec = DECK_KINDS[kind].build(systems, scopeTitle);
  try { _dkPaginate(spec); } catch (e) { /* a long list stays on one slide */ }
  try { _dkMarkDirect(spec, systems); } catch (e) { /* a mark never stops a deck */ }
  try { const sy = (systems || []).filter(Boolean); if (sy.some(x => x._direct || (x._directFilled && Object.keys(x._directFilled).length))) spec.basis = _dfBasisText(sy, new Date().toISOString().slice(0, 10)); } catch (e) { /* none */ }
  return spec;
}
async function downloadDeck(kind, quiet) {
  const k = DECK_KINDS[kind]; if (!k) return;
  const sc = _deckScope();
  if (!sc.systems.length) { alert('No active systems found in the current scope. Please adjust your Account Filters.'); return; }
  const spec = deckSpec(kind, sc.systems, sc.title), problems = deckLint(spec);
  if (kind === 'cabling' && !spec.slides.length) { if (!quiet) alert('No cabling data has been collected for the systems in scope yet. It arrives with the next full harvest.'); return; }
  if (!spec.slides.length) { if (!quiet) alert('There is nothing to show for this deck in the current scope.'); return; }
  if (problems.length) console.warn('[deck lint]', problems);
  try { _dlBlob(_dlFilename(k.label, sc.title.replace(/_/g, ' '), 'pptx'), await deckBlob(spec)); }
  catch (e) { console.error('Deck generation failed:', e); alert('The deck could not be generated. Check the browser console.'); }
}
