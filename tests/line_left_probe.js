async () => {
  await _ensureDataPlaybooks();
  const base = state.systems.find(s => _platformFamily(s) === 'ontap' && !_isCvoSystem(s));
  const s = JSON.parse(JSON.stringify(base));
  s.customerName = 'Probe Customer';   // no other system shares it: the customer's common release is this system's own
  s.ontapVersion = '9.11.1P6'; s.osVersion = '9.11.1P6'; s.swEndOfLimitedSupport = '2024-01-01';
  s.upgrades = { source: 'active-iq', targetVersion: '9.13.1P8', urgency: 'High' };
  const mk = (id, t) => ({ description: t + ' Vulnerabilities in NetApp Products', riskDetail: 'ONTAP has been determined to have a version or configuration exposed to a vulnerability. Advisory ID: ' + id, severity: 'Critical', category: 'Security', advisoryUrl: 'https://security.netapp.com/advisory/' + id.toLowerCase() + '/', serialNumber: s.serialNumber, systemName: s.systemName });
  s.risks = [mk('NTAP-20230316-0007', 'March 2023 Apache HTTP Server'), mk('NTAP-20230908-0008', 'CVE-2022-24963 Apache Portable Runtime (APR)'), mk('NTAP-20240712-0001', 'July 2024 Apache HTTP Server'), mk('NTAP-20261102-0001', 'CVE-2026-98432 Linux Kernel')];
  s.risks.push({ description: 'ONTAP release below the minimum recommended version', riskDetail: 'The ONTAP release is below the minimum recommended version.', severity: 'Critical', category: 'Configuration', fixAction: 'OS_UPGRADE', serialNumber: s.serialNumber, systemName: s.systemName });
  s.risks.push(mk('NTAP-20269999-0001', 'CVE-2026-11111 No fix yet'));
  [['ntap-20230316-0007', ['9.11.1P10', '9.13.1P4']], ['ntap-20230908-0008', ['9.11.1P19', '9.13.1P6']], ['ntap-20240712-0001', ['9.11.1P16', '9.13.1P8']], ['ntap-20261102-0001', ['9.13.1P8']]].forEach(([id, v]) => { ADVISORY_RES[id] = { id, severity: 'critical', fixes: [{ product: 'ONTAP 9', versions: v }] }; });
  if (typeof _advResVersion !== 'undefined') _advResVersion++;
  const left = _dfLineLeftTarget(s), rows = [];
  for (const r of s.risks) {
    const pb = _dataPlaybook(r, s), txt = pb ? JSON.stringify(pb) : '';
    rows.push({ id: r.riskDetail.slice(-19), pb: !!pb, targets: [...new Set([...txt.matchAll(/image validate -version (\S+?)[ ;"\\]/g)].map(x => x[1]))], res: (riskResolution(s, r) || {}).summary });
  }
  const dec = _sysDecision(s), audit = _dfEngineAudit([s]), fleet = _fleetDecision([s, JSON.parse(JSON.stringify(s))]);
  const cp = _sysChangePlan(s), cpUp = cp.steps.find(x => x.kind === 'upgrade'), cmd = compileChangePlan([s], 'Customer_T');
  const ei = compileEstateIntelligence([s], 'Customer_T', null);
  const _b = _rrBase(s, s.risks[4]), _cur = _rrCurrencyFinding(s.risks[4]), _sec = _rrCurrencyFinding(s.risks[5]); return { rrk: { kind: _b.kind, fixed: _b.fixed, cur: _cur, sec: _sec }, ei: { head: /## 1\. What to do first/.test(ei) && /## 2\. Version parity/.test(ei) && /## 3\. Planning horizon/.test(ei) && /## 4\. Value delivered/.test(ei) }, cp: { target: cp.target && cp.target.text, upCount: cpUp ? cpUp.count : 0, remaining: cp.remaining.length, doc: /Change Plan/.test(cmd) && /Upgrade ONTAP to /.test(cmd) }, dec: { target: dec.target && dec.target.text, leaves: dec.leavesLine, oos: dec.outOfSupport }, audit, fleet: fleet && { n: fleet.count, common: fleet.common.text }, left: left && left.text, fix: (_sysFixTarget(s) || {}).vtext, rows };
}
