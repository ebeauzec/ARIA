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
const _dkSentence = (s, n) => { s = _dkTxt(s); const m = s.match(/^(.{20,}?[.;])\s/); return _dkClip(m && m[1].length <= n ? m[1].replace(/[.;]$/, '') : s.replace(/\.$/, ''), n); };
const _dkClip = (s, n) => { s = _dkTxt(s); return s.length <= n ? s : s.slice(0, n - 1).replace(/[\s,;:(-]+\S*$/, '') + '…'; };
const _dkN = (n, one, many) => `${n} ${n === 1 ? one : (many || one + 's')}`;
const _dkDay = d => { const t = Date.parse(d); return isNaN(t) ? '' : new Date(t).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }); };
const _dkMonth = () => new Date().toLocaleDateString('en-GB', { month: 'long', year: 'numeric' });
const _dkSource = () => 'Source: NetApp Active IQ data as of ' + _dkDay(new Date().toISOString());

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
function _dkSlideBase(spec, s) { spec.slides.push(Object.assign({ notes: '', source: _dkSource() }, s)); return s; }

// ── builder: Executive Review ────────────────────────────────────────────────────────────────────────────
function deckBuild_exec(systems, scopeTitle) {
  const cust = _dkCustomer(scopeTitle), spec = { kind: 'exec', title: 'Monthly Executive Review', customer: cust, date: _dkMonth(), slides: [] };
  const score = computeAccountHealthScore(systems), grade = getHealthGrade(score), cnt = _dkCounts(systems), cost = computeCostOfInaction(systems);
  const out = (() => { try { return _dfOutlook(systems); } catch (e) { return null; } })();
  const cf = _dfContractFacts(systems), bySerial = new Map(systems.map(x => [x.serialNumber, x]));
  const units = recs => { const reps = _dfUnitReps(recs.map(r => bySerial.get(r.serialNumber)).filter(Boolean)); return reps.map(x => { const r = recs.find(q => q.serialNumber === x.serialNumber) || {}; return Object.assign({}, r, { systemName: x.clusterName || x.systemName || r.systemName }); }); };
  const lapsed = units(cf.expired), exp90 = units(cf.expiring90);
  const eos = systems.filter(s => s.lifecycle && s.lifecycle.isNearEos);
  const eosUnits = new Map(); eos.forEach(s => { const k = _clusterKeyOf(s); if (!eosUnits.has(k)) eosUnits.set(k, s); });
  const rows = (() => { try { return _prPlanRows(systems); } catch (e) { return []; } })();
  const crit = cnt.n.critical, high = cnt.n.high, cleared = out ? out.fixed.critical + out.fixed.high : 0;
  const healthTone = score >= 80 ? 'good' : score >= 65 ? 'warn' : 'bad';
  const verdictTone = crit >= 10 ? 'bad' : (crit > 0 || high > 0 || lapsed.length > 0) ? 'warn' : 'good';
  const parts = [];
  if (crit + high) parts.push((crit ? `${_dkN(crit, 'critical finding')} and ${_dkN(high, 'high finding')}` : _dkN(high, 'high finding')) + (crit || high === 1 ? (crit + high === 1 ? ' is' : ' are') : ' are') + ' open' + (cnt.affected ? ' across ' + _dkN(cnt.affected, 'system') : '') + (crit ? '' : ', and no critical findings'));
  else parts.push('No critical or high findings are open');
  if (cleared) parts.push(`${cleared} of them ${cleared === 1 ? 'is' : 'are'} cleared by the recommended upgrades`);
  if (lapsed.length) parts.push(`${_dkN(lapsed.length, 'support contract')} ${lapsed.length === 1 ? 'has' : 'have'} lapsed`);
  const verdict = parts.join('; ') + '.';

  // 1 headline
  const tiles = [
    { label: 'Account health', value: String(score), unit: '/100', sub: 'Grade ' + grade, tone: healthTone },
    { label: 'Critical and high findings', value: String(crit + high), sub: cleared ? `${cleared} cleared by planned upgrades` : (crit + high ? 'open now' : 'none open'), tone: crit ? (crit >= 10 ? 'bad' : 'warn') : (high ? 'warn' : 'good') },
    { label: 'Support contracts', value: String(lapsed.length), sub: lapsed.length ? `lapsed; ${exp90.length} more end within 90 days` : (exp90.length ? `none lapsed; ${exp90.length} end within 90 days` : 'all current'), tone: lapsed.length ? 'bad' : (exp90.length ? 'warn' : 'good') },
    { label: 'Near end of support', value: String(eosUnits.size), sub: eosUnits.size ? (eosUnits.size === 1 ? 'system to plan for' : 'systems to plan for') : 'nothing approaching', tone: eosUnits.size ? 'warn' : 'good' }
  ];
  if (rows.length) {
    const base = rows.reduce((a, r) => a + r.baseN, 0), res = rows.reduce((a, r) => a + r.cnt('resolved'), 0);
    tiles.push({ label: 'Success plan progress', value: base ? Math.round(res / base * 100) + '%' : '0%', sub: `${res} of ${base} systems remediated`, tone: base && res / base >= 0.5 ? 'good' : 'info' });
  }
  _dkSlideBase(spec, { type: 'headline', title: 'Where we stand this month', verdict, verdictTone, tiles,
    notes: `Open with the verdict. Health score ${score}/100 (grade ${grade}). Findings are counted once per cluster, grid or array. Ask whether anything in the business changed since last month (new projects, freezes, audits) that moves these priorities.` });

  // 2 what changed
  try {
    const sc = _dfScorecard(_dfTrendScope(systems));
    if (sc && sc.rows.length) {
      const pick = sc.rows.filter(r => r.cells[0] && r.cells[0].verdict !== 'n/a').slice(0, 7);
      const tone = v => v === 'Better' ? 'good' : v === 'Worse' ? 'bad' : 'mute';
      const t = sc.tally[0];
      _dkSlideBase(spec, { type: 'changes', title: 'What changed in the last 30 days',
        lead: 'The measures that matter, now against the same day last month.', tally: t, from: sc.wins[0].from, partial: sc.wins[0].partial,
        rows: pick.map(r => ({ label: r.label, now: r.now, then: r.cells[0].then, verdict: r.cells[0].verdict, tone: tone(r.cells[0].verdict) })),
        notes: `Compared with the daily Active IQ snapshot of ${sc.wins[0].from}. Walk the "worse" rows first, then credit what improved.` });
    }
  } catch (e) { console.warn('[deck changes]', e); }

  // 3 top findings
  {
    const items = [];
    const sevRank = { critical: 0, high: 1 };
    const m = new Map();
    getClusters(systems).forEach(c => c.risks.forEach(x => {
      const sev = String(x.risk.severity || '').toLowerCase(); if (!(sev in sevRank)) return;
      const isCve = (typeof _spIsCve === 'function') && _spIsCve(x.risk);
      const key = isCve ? 'CVE|' + sev : sev + '|' + String(x.risk.description || '').replace(/^\s*[A-Za-z][A-Za-z0-9 _.-]{1,28}:\s+(?=[A-Z])/, '');
      let e = m.get(key); if (!e) { e = { sev, cve: isCve, desc: String(x.risk.description || ''), units: new Set(), n: 0 }; m.set(key, e); }
      e.units.add(c.name || c.key || ''); e.n++;
    }));
    [...m.values()].sort((a, b) => sevRank[a.sev] - sevRank[b.sev] || b.units.size - a.units.size).slice(0, 6).forEach(e => items.push({
      sev: e.sev, tone: e.sev === 'critical' ? 'bad' : 'warn',
      text: e.cve ? `${_dkN(e.n, 'known security vulnerability', 'known security vulnerabilities')} in NetApp software` : _dkSentence(e.desc.replace(/^\s*[A-Za-z][A-Za-z0-9 _.-]{1,28}:\s+(?=[A-Z])/, ''), 110),
      systems: e.units.size
    }));
    if (items.length) _dkSlideBase(spec, { type: 'findings', title: 'What needs attention first', lead: 'The most serious open findings, grouped, with the number of systems each one affects.', items,
      notes: 'Frame each row as a business risk: availability, data exposure, supportability. The detailed list is in the Technical Risks report.' });
  }

  // 4 outlook chart
  if (out && (out.now.critical + out.now.high + out.now.medium) > 0) {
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
    const dl = r => ({ name: _dkClip(r.systemName || r.serialNumber || '', 30), when: r.endDate ? _dkDay(r.endDate) : 'date not reported' });
    _dkSlideBase(spec, { type: 'twocol', title: 'Support and lifecycle',
      cols: [
        { head: 'Support contracts', tone: lapsed.length ? 'bad' : (exp90.length ? 'warn' : 'good'),
          big: String(lapsed.length + exp90.length), bigSub: lapsed.length ? `${lapsed.length} lapsed, ${exp90.length} ending within 90 days` : `ending within 90 days`,
          rows: lapsed.slice(0, 3).map(r => Object.assign(dl(r), { when: 'Ended ' + dl(r).when, tag: 'Lapsed', tone: 'bad' })).concat(exp90.slice(0, 5 - Math.min(3, lapsed.length)).map(r => Object.assign(dl(r), { when: 'Ends ' + dl(r).when, tag: (r.daysRemaining != null ? 'In ' + r.daysRemaining + ' days' : 'Soon'), tone: 'warn' }))),
          more: Math.max(0, lapsed.length - 3) + Math.max(0, exp90.length - (5 - Math.min(3, lapsed.length))) },
        { head: 'Approaching end of support', tone: eosUnits.size ? 'warn' : 'good', big: String(eosUnits.size), bigSub: eosUnits.size === 1 ? 'system' : 'systems',
          rows: [...eosUnits.values()].slice(0, 5).map(s => ({ name: _dkClip(s.clusterName || s.systemName || s.serialNumber, 30), when: _dkDay(s.lifecycle.eosDate) || 'date not reported', tag: 'End of support', tone: 'warn' })),
          more: Math.max(0, eosUnits.size - 5) }
      ].filter(col => col.rows.length || col.big !== '0'),
      notes: 'A lapsed contract means no support entitlement, which matters for any incident or advisory. Ask for the renewal decision here. End-of-support platforms need a refresh plan, not a rush.' });
  }

  // 6 value delivered
  {
    let cap = null, up = null, arp = null;
    try { cap = computeFleetCapacitySummary(systems); up = computeFleetUptimeSummary(systems); arp = _dfArpFacts(systems); } catch (e) {}
    const vt = [];
    if (cap && cap.savedTB > 0) vt.push({ label: 'Capacity saved by data reduction', value: _fmtCap(cap.savedTB, 1), sub: 'reported by Active IQ', tone: 'good' });
    if (up) vt.push({ label: 'Unplanned downtime', value: up.systemsWithEvents ? up.totalOutageMinutes + ' min' : 'None', sub: up.systemsWithEvents ? `${_dkN(up.systemsWithEvents, 'system')} affected` : 'no outage events recorded', tone: up.systemsWithEvents ? 'warn' : 'good' });
    if (arp && arp.ontap) vt.push({ label: 'Ransomware protection on', value: Math.round(arp.enabled / arp.ontap * 100) + '%', sub: `${arp.enabled} of ${arp.ontap} ONTAP clusters`, tone: arp.enabled === arp.ontap ? 'good' : 'warn' });
    if (vt.length >= 2) _dkSlideBase(spec, { type: 'kpis', title: 'Value the environment is delivering', lead: 'Measured from the systems themselves.', tiles: vt,
      notes: 'Use this slide to balance the risk discussion: what the platform is already saving and protecting.' });
  }

  // 7 success plans
  if (rows.length > 1) {
    _dkSlideBase(spec, { type: 'plans', title: 'Success plan objectives', lead: 'Each objective is measured from Active IQ against the baseline recorded when it was agreed.',
      rows: rows.slice(0, 6).map(r => ({ name: _dkClip(r.name, 44), health: r.healthRaw, healthLabel: r.health, frac: Math.max(0, Math.min(1, r.frac || 0)), now: r.now, base: r.base, tgt: r.dir === 'down' ? (r.tgt === 0 ? 'none' : '≤ ' + r.tgt) : '≥ ' + r.tgt, end: _dkDay(r.end) })),
      more: Math.max(0, rows.length - 6), notes: 'The full detail, by system, is in the Success Plan Progress deck.' });
  }

  // 8 decisions
  {
    const d = [];
    if (lapsed.length) d.push({ what: `Renew, or confirm retirement of, ${_dkN(lapsed.length, 'system')} with a lapsed support contract`, who: 'Customer', when: 'Next call' });
    if (cleared) d.push({ what: `Agree a change window for the recommended upgrades, which clear ${cleared} critical and high findings`, who: 'Customer operations', when: 'Within 30 days' });
    if (exp90.length) d.push({ what: `Start renewal for ${_dkN(exp90.length, 'contract')} ending within 90 days`, who: 'Customer, with the NetApp account team', when: 'Within 30 days' });
    if (eosUnits.size) d.push({ what: `Decide the refresh approach for ${_dkN(eosUnits.size, 'system')} approaching end of support`, who: 'Customer and NetApp', when: 'Within 60 days' });
    try { const a = _dfArpFacts(systems); if (a.disabled) d.push({ what: `Turn on ransomware protection on ${_dkN(a.disabled, 'ONTAP cluster')} where it is off`, who: 'Customer storage team', when: 'Within 30 days' }); } catch (e) {}
    if (d.length) _dkSlideBase(spec, { type: 'decisions', title: 'What we need from you', lead: 'Decisions and actions for the coming month.', items: d.slice(0, 5), callout: 'Agree an owner and a date for each line before the call ends.',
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
      rows: objs.slice(0, 6).map(o => { const m = o.model.measures[0]; return { name: _dkClip(o.s.title, 44), health: '', healthLabel: 'Proposed', frac: 0, now: m.baseline, base: m.baseline, tgt: _dkClip(m.targetText, 14), end: m.due || '' }; }),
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
    rows: rows.slice(0, 6).map(r => ({ name: _dkClip(r.name, 44), health: r.healthRaw, healthLabel: r.health, frac: Math.max(0, Math.min(1, r.frac || 0)), now: r.now, base: r.base, tgt: r.dir === 'down' ? (r.tgt === 0 ? 'none' : '≤ ' + r.tgt) : '≥ ' + r.tgt, end: _dkDay(r.end) })),
    more: Math.max(0, rows.length - 6), notes: 'Bars show how far each measure has moved from its baseline to the target.' });
  rows.slice(0, 8).forEach(r => {
    const h = r.hist || [], step = Math.max(1, Math.ceil(h.length / 10)), pick = h.filter((_, k) => k % step === 0 || k === h.length - 1);
    const lateM = r.ms.filter(m => m.late).length;
    _dkSlideBase(spec, { type: 'plan', title: _dkClip(r.name, 70), health: r.healthRaw, healthLabel: r.health, measure: r.label,
      base: r.base, now: r.now, tgt: r.dir === 'down' ? (r.tgt === 0 ? 'none' : r.tgt + ' or fewer') : r.tgt + ' or higher', end: _dkDay(r.end), frac: Math.max(0, Math.min(1, r.frac || 0)), elapsed: (r.elapsed != null && r.elapsed >= 0.01) ? r.elapsed : null,
      systems: [['Remediated', r.cnt('resolved'), 'good'], ['Still affected', r.cnt('open'), 'warn'], ['Newly affected', r.cnt('new'), 'bad']],
      trend: pick.length >= 2 ? { labels: pick.map(p => String(p.d).slice(5)), values: pick.map(p => Number(p.value)) } : null,
      ms: r.ms.slice(0, 5).map(m => ({ name: _dkClip(m.name, 58), due: _dkDay(m.due), status: m.late ? 'late' : (m.status === 'COMPLETE' ? 'done' : (m.status === 'IN_PROGRESS' ? 'doing' : 'todo')) })),
      notes: `${r.stage}. ${lateM ? lateM + ' milestone(s) late. ' : ''}Ask what is blocking the next milestone.` });
  });
  // what changed
  const done = [], back = [], fresh = [];
  rows.forEach(r => Object.values(r.tsys).forEach(t => {
    if (t.state === 'resolved' && t.resolvedAt && t.resolvedAt >= since) done.push(t.name);
    if (t.reopenedAt && t.reopenedAt >= since && t.state !== 'resolved') back.push(t.name);
    if (t.state === 'new' && t.firstSeen && t.firstSeen >= since) fresh.push(t.name);
  }));
  _dkSlideBase(spec, { type: 'kpis', title: 'What changed in the last 30 days', lead: 'Systems that moved under the plans since ' + _dkDay(since) + '.', tiles: [
    { label: 'Remediated', value: String(done.length), sub: done.length ? _dkClip([...new Set(done)].slice(0, 3).join(', ') + (done.length > 3 ? ' and more' : ''), 46) : 'none recorded', tone: 'good' },
    { label: 'Affected again', value: String(back.length), sub: back.length ? _dkClip([...new Set(back)].slice(0, 3).join(', '), 46) : 'none', tone: back.length ? 'bad' : 'good' },
    { label: 'Newly affected', value: String(fresh.length), sub: fresh.length ? _dkClip([...new Set(fresh)].slice(0, 3).join(', '), 46) : 'none', tone: fresh.length ? 'warn' : 'good' }],
    notes: 'Systems that were fixed and have come back need a root cause, not another fix.', callout: back.length ? 'A system that was fixed and is affected again needs a root cause, not another fix.' : '' });
  // overdue
  const late = []; rows.forEach(r => { r.ms.filter(m => m.late).forEach(m => late.push({ what: _dkClip(m.name, 70), who: _dkClip(r.name, 40), when: 'Was due ' + _dkDay(m.due), tone: 'bad' })); r.acts.filter(a => a.late).forEach(a => late.push({ what: _dkClip(a.name, 70), who: _dkClip(a.owner || 'Unassigned', 40), when: 'Was due ' + _dkDay(a.due), tone: 'warn' })); });
  if (late.length) _dkSlideBase(spec, { type: 'decisions', title: 'Overdue, and what is needed to unblock it', lead: _dkN(late.length, 'item') + ' past ' + (late.length === 1 ? 'its' : 'their') + ' date.', items: late.slice(0, 5), more: Math.max(0, late.length - 5), headWho: 'Owner / plan', headWhen: 'Date', callout: 'For each item: is it blocked, no longer needed, or just late? Re-date or close it before the call ends.',
    notes: 'For each item: is it blocked, no longer needed or just late? Re-date or close it before leaving the call.' });
  // next 30 days
  const nxt = []; rows.forEach(r => { r.ms.filter(m => m.status !== 'COMPLETE' && m.due && m.due >= today && m.due <= ahead).forEach(m => nxt.push({ what: _dkClip(m.name, 70), who: _dkClip(r.name, 40), when: _dkDay(m.due) })); r.acts.filter(a => a.status !== 'COMPLETE' && a.due && a.due >= today && a.due <= ahead).forEach(a => nxt.push({ what: _dkClip(a.name, 70), who: _dkClip(a.owner || 'Unassigned', 40), when: _dkDay(a.due) })); });
  if (nxt.length) _dkSlideBase(spec, { type: 'decisions', title: 'Coming up in the next 30 days', lead: 'Milestones and actions due before the next call.', items: nxt.slice(0, 5), more: Math.max(0, nxt.length - 5), headWho: 'Owner / plan', headWhen: 'Due', callout: 'Confirm an owner and a change window for each before the next call.', notes: 'Confirm owners and change windows for each.' });
  return spec;
}

// ── lint ─────────────────────────────────────────────────────────────────────────────────────────────────
// The definition of a correct slide. A defect found in a real deck becomes a rule here.
function deckLint(spec) {
  const bad = [], err = (i, m) => bad.push(`slide ${i + 1} (${spec.slides[i].type}): ${m}`);
  if (!spec.slides.length) bad.push('deck has no slides');
  const leak = /\b(harvest\w*|undefined|NaN|null|\[object|\$\{)\b|\$\{|\[object/i;
  const strs = o => { const r = []; (function w(x, k) { if (x == null) return; if (typeof x === 'string') { if (k !== 'source' && k !== 'notes') r.push(x); } else if (typeof x === 'number') { if (!Number.isFinite(x)) r.push('NaN'); } else if (Array.isArray(x)) x.forEach(v => w(v, k)); else if (typeof x === 'object') Object.keys(x).forEach(kk => w(x[kk], kk)); })(o); return r; };
  spec.slides.forEach((s, i) => {
    if (!s.title || s.title.length > 80) err(i, `title missing or over 80 characters (${(s.title || '').length})`);
    if (!s.notes) err(i, 'no speaker notes');
    if (!s.source) err(i, 'no source line');
    if (s.lead && s.lead.length > 150) err(i, 'lead over 150 characters');
    if (s.callout && s.callout.length > 130) err(i, 'callout over 130 characters');
    if (s.verdict && s.verdict.length > 230) err(i, 'verdict over 230 characters');
    if (s.tiles && (s.tiles.length < 2 || s.tiles.length > 5)) err(i, `${s.tiles.length} tiles (2 to 5 allowed)`);
    (s.tiles || []).forEach(t => { if (String(t.value).length > 8) err(i, `tile value too long: ${t.value}`); if (t.sub && t.sub.length > 60) err(i, `tile text too long: ${t.sub}`); });
    if (s.items && s.items.length > 6) err(i, 'more than 6 rows');
    (s.items || []).forEach(it => { if ((it.what || it.text || '').length > 130) err(i, 'a row is over 130 characters'); });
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

function _dkTitleSlide(pptx, spec) {
  const c = DK.c, s = pptx.addSlide();
  s.background = { color: c.deep };
  s.addShape('ellipse', { x: 8.4, y: -1.6, w: 7.6, h: 7.6, fill: { color: c.navy }, line: { color: c.navy, width: 0 } });
  s.addShape('ellipse', { x: 10.2, y: 3.4, w: 5.2, h: 5.2, fill: { color: c.teal, transparency: 78 }, line: { color: c.teal, width: 0 } });
  s.addShape('rect', { x: DK.M, y: 2.35, w: 0.9, h: 0.08, fill: { color: c.teal }, line: { color: c.teal, width: 0 } });
  s.addText(_dkTxt(spec.title), { x: DK.M, y: 2.6, w: 9, h: 1.3, fontFace: DK.font, fontSize: 48, bold: true, color: 'FFFFFF', margin: 0, valign: 'top', fit: 'shrink' });
  s.addText(_dkTxt(spec.customer), { x: DK.M, y: 3.95, w: 9, h: 0.6, fontFace: DK.font, fontSize: 26, color: c.teal, margin: 0 });
  s.addText(spec.date, { x: DK.M, y: 4.6, w: 9, h: 0.4, fontFace: DK.font, fontSize: 16, color: 'B8C6D4', margin: 0 });
  s.addText('Prepared for the monthly review  ·  Confidential', { x: DK.M, y: 6.75, w: 9, h: 0.3, fontFace: DK.font, fontSize: 11, color: '7F93A8', margin: 0 });
  s.addNotes('Welcome and agenda. State the aim: agree the priorities and the decisions needed this month.');
}

function _dkDrawTiles(slide, tiles, y, h) {
  const c = DK.c, n = tiles.length, gap = 0.28, W = DK.W - 2 * DK.M, w = (W - gap * (n - 1)) / n;
  tiles.forEach((t, i) => {
    const x = DK.M + i * (w + gap);
    _dkCard(slide, x, y, w, h);
    slide.addShape('rect', { x, y: y + 0.14, w: 0.07, h: h - 0.28, fill: { color: _dkCol(t.tone) }, line: { color: _dkCol(t.tone), width: 0 } });
    slide.addText(_dkTxt(t.label).toUpperCase(), { x: x + 0.3, y: y + 0.22, w: w - 0.5, h: 0.5, fontFace: DK.font, fontSize: 11, bold: true, color: c.mute, margin: 0, valign: 'top', charSpacing: 1 });
    slide.addText([{ text: _dkTxt(t.value), options: { fontSize: n > 4 ? 44 : 54, bold: true, color: _dkCol(t.tone) } }].concat(t.unit ? [{ text: t.unit, options: { fontSize: 18, color: c.mute } }] : []),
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
    const x0 = DK.M, w0 = 8.1, rh = s.rows.length <= 3 ? 0.9 : s.rows.length <= 5 ? 0.76 : 0.66, ch = 0.95 + s.rows.length * rh;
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
    const px = x0 + w0 + 0.3, pw = DK.W - DK.M - px, cell = (ch - 1.05) / 3;
    _dkCard(slide, px, top, pw, ch, { fill: { color: c.navy }, line: { color: c.navy, width: 0 } });
    slide.addText('Compared with ' + _dkDay(s.from), { x: px + 0.3, y: top + 0.25, w: pw - 0.6, h: 0.3, fontFace: DK.font, fontSize: 12, color: 'B8C6D4', margin: 0 });
    [['better', 'Better', '5ED6A6'], ['unchanged', 'Unchanged', 'B8C6D4'], ['worse', 'Worse', 'FF8A8A']].forEach(([k, l, col], i) => {
      const y = top + 0.75 + i * cell;
      slide.addText(String(s.tally[k]), { x: px + 0.3, y, w: 1.2, h: cell, fontFace: DK.font, fontSize: 40, bold: true, color: col, margin: 0, valign: 'middle' });
      slide.addText(l, { x: px + 1.5, y, w: pw - 1.8, h: cell, fontFace: DK.font, fontSize: 16, color: 'FFFFFF', margin: 0, valign: 'middle' });
    });
    if (s.partial) _dkCallout(slide, 'Less than 30 days of history is recorded, so this compares a shorter span.', top + ch + 0.3);
  } else if (s.type === 'findings') {
    const rh = _dkRow(s.items.length);
    s.items.forEach((it, i) => {
      const y = top + i * rh, h = rh - 0.14;
      _dkCard(slide, DK.M, y, Wd, h);
      slide.addShape('rect', { x: DK.M, y: y + 0.1, w: 0.07, h: h - 0.2, fill: { color: _dkCol(it.tone) }, line: { color: _dkCol(it.tone), width: 0 } });
      _dkChip(slide, it.sev === 'critical' ? 'Critical' : 'High', it.tone, DK.M + 0.3, y + (h - 0.3) / 2, 1.05);
      slide.addText(_dkTxt(it.text), { x: DK.M + 1.6, y, w: Wd - 3.7, h, fontFace: DK.font, fontSize: 16, color: c.text, valign: 'middle', margin: 0 });
      slide.addText([{ text: String(it.systems), options: { fontSize: 24, bold: true, color: c.ink } }, { text: it.systems === 1 ? '  system' : '  systems', options: { fontSize: 12, color: c.mute } }], { x: DK.W - DK.M - 2.0, y, w: 1.8, h, fontFace: DK.font, align: 'right', valign: 'middle', margin: 0 });
    });
  } else if (s.type === 'chart') {
    const cw = 7.6;
    _dkCard(slide, DK.M, 1.3, cw, 5.3);
    const data = s.series.map(x => ({ name: x.name, labels: s.labels, values: x.values }));
    slide.addChart((pptx.charts || pptx.ChartType).BAR, data, { x: DK.M + 0.2, y: 1.45, w: cw - 0.4, h: 5.0, barDir: 'col', barGrouping: 'clustered', chartColors: s.series.map(x => x.color), showLegend: true, legendPos: 'b', legendFontFace: DK.font, legendFontSize: 12, legendColor: c.text,
      catAxisLabelFontFace: DK.font, catAxisLabelFontSize: 13, catAxisLabelColor: c.text, valAxisLabelFontSize: 11, valAxisLabelColor: c.mute, valGridLine: { color: c.line, size: 0.5 }, catGridLine: { style: 'none' }, showValue: true, dataLabelFontSize: 12, dataLabelFontBold: true, dataLabelColor: c.ink, dataLabelPosition: 'outEnd', barGapWidthPct: 60, valAxisMinVal: 0 });
    const px = DK.M + cw + 0.3, pw = DK.W - DK.M - px;
    s.points.forEach((p, i) => {
      const y = 1.3 + i * 1.8;
      _dkCard(slide, px, y, pw, 1.64);
      slide.addShape('ellipse', { x: px + 0.25, y: y + 0.25, w: 0.42, h: 0.42, fill: { color: c.teal }, line: { color: c.teal, width: 0 } });
      slide.addText(String(i + 1), { x: px + 0.25, y: y + 0.25, w: 0.42, h: 0.42, fontFace: DK.font, fontSize: 14, bold: true, color: 'FFFFFF', align: 'center', valign: 'middle', margin: 0 });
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
      slide.addText(String(v), { x, y: 3.0, w: 1.55, h: 0.9, fontFace: DK.font, fontSize: k === 1 ? 44 : 32, bold: true, color: k === 1 ? _dkCol(tone) : c.ink, margin: 0, valign: 'middle', fit: 'shrink' });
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
      slide.addText(_dkTxt(it.what), { x: DK.M + 1.0, y, w: 6.55, h, fontFace: DK.font, fontSize: 15, color: c.ink, valign: 'middle', margin: 0, fit: 'shrink' });
      slide.addText(_dkTxt(it.who), { x: DK.M + 7.7, y, w: 2.8, h, fontFace: DK.font, fontSize: 13, color: c.text, valign: 'middle', margin: 0, fit: 'shrink' });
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

// ── entry points ─────────────────────────────────────────────────────────────────────────────────────────
const DECK_KINDS = { exec: { build: deckBuild_exec, label: 'Executive Review' }, progress: { build: deckBuild_progress, label: 'Success Plan Progress' } };
function _deckScope() {   // the scope the Deliverables page is on, as downloadDeliverable() reads it
  let systems = [], title = 'All_Systems';
  if (state.activeFilterType === 'ALL') { systems = getFilteredSystems(); if ((state.activeSearchQuery || '').trim()) title = 'Filtered_Portfolio'; }
  else if (state.activeFilterType === 'CUSTOMER') { systems = state.systems.filter(s => s.customerName === state.activeFilterValue); title = 'Customer_' + state.activeFilterValue; }
  else if (state.activeFilterType === 'GROUP') { const g = state.groups.find(x => x.id === state.activeFilterValue); if (g) { systems = state.systems.filter(s => g.systemSerials.includes(s.serialNumber)); title = 'Group_' + g.name; } }
  else if (state.activeFilterType === 'WATCHLIST') { const w = state.watchlists.find(x => x.id === state.activeFilterValue); if (w) { systems = state.systems.filter(s => w.systemSerials.includes(s.serialNumber)); title = 'Watchlist_' + w.name; } }
  return { systems, title };
}
function deckSpec(kind, systems, scopeTitle) { return DECK_KINDS[kind].build(systems, scopeTitle); }
async function downloadDeck(kind) {
  const k = DECK_KINDS[kind]; if (!k) return;
  const sc = _deckScope();
  if (!sc.systems.length) { alert('No active systems found in the current scope. Please adjust your Account Filters.'); return; }
  const spec = deckSpec(kind, sc.systems, sc.title), problems = deckLint(spec);
  if (problems.length) console.warn('[deck lint]', problems);
  try { await deckRender(spec).writeFile({ fileName: _dlFilename(k.label, sc.title.replace(/_/g, ' '), 'pptx') }); }
  catch (e) { console.error('Deck generation failed:', e); alert('The deck could not be generated. Check the browser console.'); }
}
