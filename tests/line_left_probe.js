async () => {
  await _ensureDataPlaybooks();
  const base = state.systems.find(s => _platformFamily(s) === 'ontap' && !_isCvoSystem(s));
  const s = JSON.parse(JSON.stringify(base));
  s.ontapVersion = '9.11.1P6'; s.osVersion = '9.11.1P6'; s.swEndOfLimitedSupport = '2024-01-01';
  s.upgrades = { source: 'active-iq', targetVersion: '9.13.1P8', urgency: 'High' };
  const mk = (id, t) => ({ description: t + ' Vulnerabilities in NetApp Products', riskDetail: 'ONTAP has been determined to have a version or configuration exposed to a vulnerability. Advisory ID: ' + id, severity: 'Critical', category: 'Security', serialNumber: s.serialNumber, systemName: s.systemName });
  s.risks = [mk('NTAP-20230316-0007', 'March 2023 Apache HTTP Server'), mk('NTAP-20230908-0008', 'CVE-2022-24963 Apache Portable Runtime (APR)'), mk('NTAP-20240712-0001', 'July 2024 Apache HTTP Server'), mk('NTAP-20261102-0001', 'CVE-2026-98432 Linux Kernel')];
  if (typeof _advResVersion !== 'undefined') _advResVersion++;
  const left = _dfLineLeftTarget(s), rows = [];
  for (const r of s.risks) {
    const pb = _dataPlaybook(r, s), txt = pb ? JSON.stringify(pb) : '';
    rows.push({ id: r.riskDetail.slice(-19), pb: !!pb, targets: [...new Set([...txt.matchAll(/image validate -version (\S+?)[ ;"\\]/g)].map(x => x[1]))], res: (riskResolution(s, r) || {}).summary });
  }
  const dec = _sysDecision(s), audit = _dfEngineAudit([s]), fleet = _fleetDecision([s, JSON.parse(JSON.stringify(s))]);
  return { dec: { target: dec.target && dec.target.text, leaves: dec.leavesLine, oos: dec.outOfSupport }, audit, fleet: fleet && { n: fleet.count, common: fleet.common.text }, left: left && left.text, fix: (_sysFixTarget(s) || {}).vtext, rows };
}
