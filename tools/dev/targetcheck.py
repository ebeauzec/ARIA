"""Fleet check of the upgrade plan (run automatically by the session-start sweep, tools/dev/maintenance.py; the result is data/plan_check.json): for every ONTAP system with a plan target, each finding that has a published fix must be cleared by the target
(a fix on the target's line the target is at or above; with no fix listed on that line, only low and medium findings may stay open, they wait for the planned line change).
A target that fixes one finding but not the others on its line (9.16.1P9 against fixes in 9.16.1P14 and 9.16.1P16HF1) is the defect this guards against.
Runs on the local cache through a test server (port 8091); prints counts and release numbers only.

    python tools/dev/targetcheck.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright

JS = """() => {
  const res = { systems: 0, withPlan: 0, bad: 0, badSev: {}, kinds: {}, samples: [], headMismatch: 0, oldLinePlan: 0, cvoOldLine: 0, headSamples: [], crossLine: 0, crossLineBad: 0, heldByHardware: 0 };
  state.systems.forEach(s => {
    if (_platformFamily(s) !== 'ontap') return;
    const fam = 'ontap', cur = _dfVerParse(s.ontapVersion || s.osVersion); if (!cur) return;
    res.systems++;
    const u = s.upgrades || {}; const planTxt = (typeof _dfMoveTarget === 'function' ? _dfMoveTarget(s) : '') || (u.targetVersion && u.targetVersion !== 'Up to Date' ? u.targetVersion : '');   // the release every document names: the decision record's, read through the shared reader
    const T = planTxt ? _dfVerParse(planTxt) : null; if (!T) return; res.withPlan++;
    if (!_dfSameBranch(T, cur)) res.crossLine++;
    /* the engine's own definition of an out-of-support line (Active IQ's date for the system), not a fixed 9.11 */ if (cur.major === 9 && _dfLineOutOfSupport(s, cur) && _dfSameBranch(T, cur)) { res.oldLinePlan++; if (res.samples.length < 12) res.samples.push(['out-of-support line planned on itself', s.ontapVersion, planTxt]); }
    if (_isCvoSystem(s) && cur.major === 9 && cur.n[1] <= ONTAP_OOS_MAX_MINOR && T.major === 9 && T.n[1] <= ONTAP_OOS_MAX_MINOR) { res.cvoOldLine++; if (res.samples.length < 12) res.samples.push(['Cloud Volumes ONTAP on an out-of-support line planned on itself', s.ontapVersion, planTxt]); }
    let bad = 0, firstBad = null;
    let heldByHardware = false; try { heldByHardware = ((typeof _dfUpgradeLimits === 'function' && _dfUpgradeLimits(s)) || []).length > 0; } catch (e) {}
    (s.risks || []).forEach(r => {
      if (r.ack) return;
      const b = _rrBase(s, r); if (b.kind !== 'upgrade' || !b.fixed) return;
      const advId = _advIdOf(r) || _advIdFromCve(_rrCveOf(r)), rec = advId ? ADVISORY_RES[advId] : null; if (!rec) return;
      const fixes = []; (rec.fixes || []).forEach(f => { if (_advProductApplies(s, fam, f.product) && !f.wontfix && _advClass(f.product) === 'ontap') (f.versions || []).forEach(t => { const v = _dfSwRelease(fam, t) && _dfVerParse(t); if (v) fixes.push(v); }); });
      if (!fixes.length) return;
      // already fixed at the current release: nothing to do
      const onBranch = fixes.filter(v => _dfSameBranch(v, T)).sort(_dfVerCmp);
      let cleared;
      if (onBranch.length) cleared = _dfVerCmp(T, onBranch[0]) >= 0;
      else { const maxF = fixes.slice().sort(_dfVerCmp).pop(); cleared = _dfVerCmp(T, maxF) >= 0 || (T.n[0] === 9 && T.n[1] > Math.max(...fixes.map(v => v.n[1]))); }
      const alreadyOk = (() => { const lo = fixes.filter(v => _dfSameBranch(v, cur)).sort(_dfVerCmp)[0]; return lo && _dfVerCmp(cur, lo) >= 0; })();
      // a system whose hardware (shelf modules, cluster switches) stops it above its own line is held on that line on purpose: the finding with no fix there is reported as held, not as a defect
      if (!cleared && !alreadyOk && !onBranch.length && heldByHardware) { res.heldByHardware++; return; }
      if (!cleared && !alreadyOk && (onBranch.length || /^(high|critical)$/i.test(String(r.severity)))) { bad++; if (!firstBad) firstBad = [String(r.severity)[0], advId.slice(-9), 'plan ' + T.text, 'needs ' + (onBranch[0] ? onBranch[0].text : '(line has no fix)')]; res.badSev[r.severity] = (res.badSev[r.severity] || 0) + 1; }
    });
    if (bad) { res.bad++; res.kinds[(_dfSameBranch(T, cur) ? 'same-line' : 'cross-line') + '/' + (u.raisedToFix ? 'raised' : u.raisedToMinimum ? 'min' : 'aiq')] = (res.kinds[(_dfSameBranch(T, cur) ? 'same-line' : 'cross-line') + '/' + (u.raisedToFix ? 'raised' : u.raisedToMinimum ? 'min' : 'aiq')] || 0) + 1; if (res.samples.length < 12) res.samples.push([s.ontapVersion, 'aiq ' + u.aiqTarget, planTxt, bad, firstBad]); }
    const h = _sysHeadTarget(s); if (h && _dfVerCmp(_dfVerParse(h.vtext), T) > 0 && _dfSameBranch(_dfVerParse(h.vtext), T)) { res.headMismatch++; if (res.headSamples.length < 5) res.headSamples.push([s.ontapVersion, planTxt, h.vtext]); }
  });
  return res;
}"""
devlib.start_server()
try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s')}catch(e){}" % devlib.version())
        pg = ctx.new_page()
        pg.goto(devlib.URL)
        pg.wait_for_function('window.state && state.systems && state.systems.length > 0', timeout=180000)
        # the page keeps preparing its advisory data after load: a target read before that is finished is not the target the documents use
        pg.wait_for_function('() => typeof _stagePending !== "undefined" && _stagePending === 0 && _advResLoading === false && Object.keys(ADVISORY_RES || {}).length > 0', timeout=900000, polling=3000)
        pg.wait_for_timeout(20000)
        res = pg.evaluate(JS)
        b.close()
finally:
    devlib.stop_server()
keys = ('systems', 'withPlan', 'bad', 'heldByHardware', 'badSev', 'kinds', 'crossLine', 'headMismatch', 'oldLinePlan', 'cvoOldLine')
summary = {k: res[k] for k in keys}
print(json.dumps(summary))
for x in res['samples']:
    print(x)
failed = bool(res['bad'] or res['headMismatch'] or res['oldLinePlan'] or res['cvoOldLine'])
# the result is kept for the session-start report and the release check (tools/dev/maintenance.py); data/ is git-ignored
try:
    import datetime
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data', 'plan_check.json')
    json.dump({'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'version': devlib.version(), 'failed': failed, 'summary': summary, 'samples': [[str(y) for y in x] for x in res['samples'][:8]]}, open(out, 'w', encoding='utf-8'), indent=1)
except Exception as e:
    print('could not save the result:', e)
sys.exit(1 if failed else 0)
