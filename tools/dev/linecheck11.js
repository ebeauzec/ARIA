async () => {
  try { await _ensureDataPlaybooks(); } catch (e) {}
  const out = { n: 0, other: 0, stepMulti: [], resMulti: [], otherMulti: [], left: 0, groups: 0, upFindings: 0 };
  state.systems.forEach((s, si) => {
    const fam = _platformFamily(s);
    if (fam === 'ontap') {
      out.n++;
      const steps = new Map(), res = new Map(), gk = new Set(); let ups = 0;
      (s.risks || []).forEach(r => {
        let pb = null; try { pb = _dataPlaybook(r, s); } catch (e) {}
        if (pb) {
          const txt = JSON.stringify(pb);
          [...txt.matchAll(/image (?:validate|update)[^"]*?-version (9\.\d+\.\d+(?:P\d+)?(?:HF\d+)?)/g)].forEach(m => steps.set(m[1], (steps.get(m[1]) || 0) + 1));
          if (/^ONTAP upgrade to /.test(pb.groupKey || '')) { gk.add(pb.groupKey); ups++; }
        }
        try { const x = riskResolution(s, r); const m = x && /^Upgrade \S+ to at least (9\.\d+\.\d+(?:P\d+)?(?:HF\d+)?)/.exec(String(x.summary || '')); if (m) res.set(m[1], (res.get(m[1]) || 0) + 1); } catch (e) {}
      });
      out.groups += gk.size; out.upFindings += ups;
      const left = (typeof _dfLineLeftTarget === 'function') ? _dfLineLeftTarget(s) : null; if (left) out.left++;
      const u = s.upgrades || {};
      if (steps.size > 1) out.stepMulti.push({ si, cur: s.ontapVersion, plan: u.targetVersion, left: left && left.text, steps: [...steps] });
      if (res.size > 1) out.resMulti.push({ si, cur: s.ontapVersion, plan: u.targetVersion, left: left && left.text, res: [...res] });
    } else if (fam === 'eseries' || fam === 'storagegrid') {
      out.other++;
      const t = new Map();
      (s.risks || []).forEach(r => { let pb = null; try { pb = _dataPlaybook(r, s); } catch (e) {} if (!pb) return; const txt = JSON.stringify(pb); [...txt.matchAll(/(?:SANtricity OS|StorageGRID) (\d+\.\d+(?:\.\d+)*[A-Za-z0-9.]*)/g)].forEach(m => { const v = m[1].replace(/[.,;]+$/, ''); if (/\d/.test(v) && v.length > 3) t.set(v, (t.get(v) || 0) + 1); }); });
      if (t.size > 1) out.otherMulti.push({ si, fam, cur: s.santricityVersion || s.osVersion, versions: [...t] });
    }
  });
  return out;
}
