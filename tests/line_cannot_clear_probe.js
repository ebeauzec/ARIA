async () => {
  await _ensureDataPlaybooks();
  const base = state.systems.find(s => _platformFamily(s) === 'ontap' && !_isCvoSystem(s));
  const mkSys = (cust, fixesB) => {
    const s = JSON.parse(JSON.stringify(base));
    s.customerName = cust; s.ontapVersion = '9.13.1P10'; s.osVersion = '9.13.1P10'; s.swEndOfLimitedSupport = '2028-06-30';
    s.upgrades = { source: 'active-iq', targetVersion: '9.15.1P3', urgency: 'High' };
    const mk = (id, t) => ({ description: t + ' Vulnerabilities in NetApp Products', riskDetail: 'ONTAP has been determined to have a version or configuration exposed to a vulnerability. Advisory ID: ' + id, severity: 'Critical', category: 'Security', advisoryUrl: 'https://security.netapp.com/advisory/' + id.toLowerCase() + '/', serialNumber: s.serialNumber, systemName: s.systemName });
    s.risks = [mk('NTAP-20230316-0007', 'March 2023 Apache HTTP Server'), mk('NTAP-20261102-0001', 'CVE-2026-98432 Linux Kernel')];
    ADVISORY_RES['ntap-20230316-0007'] = { id: 'ntap-20230316-0007', severity: 'critical', fixes: [{ product: 'ONTAP 9', versions: ['9.13.1P21HF1', '9.15.1P2'] }] };
    ADVISORY_RES['ntap-20261102-0001'] = { id: 'ntap-20261102-0001', severity: 'critical', fixes: [{ product: 'ONTAP 9', versions: fixesB }] };
    if (typeof _advResVersion !== 'undefined') _advResVersion++;
    return s;
  };
  const pick = (s) => { const d = _sysDecision(s), cp = _sysChangePlan(s), doc = compileChangePlan([s], 'Customer_T'); return { target: d.target && d.target.text, interim: d.interim && d.interim.text, reason: d.reason, open: d.openOnInterim.length, leaves: d.leavesLine, oos: d.outOfSupport, cpTarget: cp.target && cp.target.text, cpNote: cp.leaveNote, doc, audit: _dfEngineAudit([s]), fleet: _fleetDecision([s]).common.text }; };
  const a = pick(mkSys('Probe A', ['9.15.1P6']));            // one finding is fixed only on the newer line
  const b = pick(mkSys('Probe B', ['9.13.1P8', '9.15.1P6'])); // the current line clears both
  const ga = ['11.70.1.GA', '11.80.1GA', '11.80GA', '11.70R3', '11.30.0X00.0022'].map(x => { const v = _dfVerParse(x); return v ? v.text : null; });
  return { a, b, ga };
}
