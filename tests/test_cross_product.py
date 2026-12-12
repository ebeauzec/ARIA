"""A system is only ever described in its own product's terms: a StorageGRID or E-Series system never gets ONTAP releases, ONTAP commands or ONTAP wording,
and counts of clusters, grids and arrays are never mixed with counts of node records. Needs Playwright (skipped without it)."""
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("ARIA_DEV_PORT", "8138")
sys.path.insert(0, str(ROOT / "tools" / "dev"))

try:
    from playwright.sync_api import sync_playwright
    import devlib
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright is not available")
class CrossProductTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        devlib.start_server()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        ctx = cls.browser.new_context()
        ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true')}catch(e){}" % devlib.version())
        cls.page = ctx.new_page()
        cls.page.goto(devlib.URL)
        cls.page.wait_for_function("window.state && state.systems && state.systems.length > 5", timeout=420000)
        cls.page.wait_for_timeout(4000)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            devlib.stop_server()

    def test_an_eseries_platform_string_no_name_fragment_matches_is_not_taken_for_ontap(self):
        r = self.page.evaluate("""() => { const x = { systemName: 'XP-ARRAY-1', serialNumber: '100000000002', customerName: 'Test Customer', platformType: 'E-SERIES', platform: '3000', model: '3000', santricityVersion: '11.90R6', risks: [] };
          state.systems.push(x); try { return { fam: _platformFamily(x), latest: getLatestSupportedVersion('3000'), hops: calculateUpgradePath('3000', '11.90R6', '12.10').length >= 0 }; } finally { state.systems.pop(); } }""")
        self.assertEqual(r["fam"], "eseries")
        self.assertTrue(r["latest"].startswith("SANtricity"), r["latest"])

    def test_no_system_is_offered_another_products_release_or_wording(self):
        r = self.page.evaluate("() => _dfConsistencyAudit(state.systems).filter(x => ['latest-release-of-other-product', 'ontap-wording-on-non-ontap-system', 'other-product-in-text'].includes(x.rule)).map(x => x.rule + ' | ' + x.system + ' | ' + x.detail)")
        self.assertEqual(r, [])

    def test_the_runbook_note_counts_other_products_in_clusters_not_node_records(self):
        r = self.page.evaluate("""() => { const S = state.systems, onl = S.filter(s => _platformFamily(s) === 'ontap');
          const t = compileCustomerSuccessPlanText('T', [], [], onl, [], [], {});
          return { onlyOntapNote: /NOTE: The CLI commands in this roadmap are ONTAP commands/.test(t) }; }""")
        self.assertFalse(r["onlyOntapNote"])

    def test_a_line_that_only_says_a_product_is_absent_is_dropped(self):
        r = self.page.evaluate(r"""() => _dfDropNotApplicable(['# T', '', '## 1. Section', '', 'Kept line one.', '- Replication: N/A (no ONTAP systems in scope)', '- SANtricity: kept line two.',
          '| Check | no ONTAP system | x |', '- Capacity: N/A for this volume', ''].join('\n'))""")
        self.assertIn("Kept line one.", r)
        self.assertIn("SANtricity: kept line two.", r)
        self.assertIn("N/A for this volume", r)
        self.assertNotIn("no ONTAP system", r)

    def test_the_executive_summary_lists_releases_only_for_the_products_in_scope(self):
        r = self.page.evaluate(r"""() => { const o = {};
          for (const f of ['ontap', 'storagegrid', 'eseries']) { const S = state.systems.filter(s => _platformFamily(s) === f && !_gridManagedSan(s)); if (!S.length) continue;
            try { const t = compileExecutiveSummaryMd(S, 'T'), U = getClusters(S);
              o[f] = { ont: /ONTAP releases in use/.test(t), sg: /StorageGRID releases in use/.test(t), san: /SANtricity OS releases in use/.test(t), grids: U.some(u => u.kind === 'grid'), arrays: U.some(u => u.kind === 'array' && !u.appliance) };
            } catch (e) { o[f] = 'ERR ' + e; } }
          return o; }""")
        self.assertIn("ontap", r)
        self.assertEqual(r["ontap"], {"ont": True, "sg": False, "san": False, "grids": False, "arrays": False})
        if "storagegrid" in r:
            g = r["storagegrid"]
            self.assertFalse(g["ont"], g)
            self.assertFalse(g["san"], g)
            self.assertEqual(g["sg"], g["grids"], g)
        if "eseries" in r:
            e = r["eseries"]
            self.assertFalse(e["ont"], e)
            self.assertFalse(e["sg"], e)
            self.assertEqual(e["san"], e["arrays"], e)

    def test_the_runbook_names_the_products_in_scope_and_leaves_appliance_controllers_to_their_grid(self):
        r = self.page.evaluate(r"""() => { const by = f => state.systems.filter(s => _platformFamily(s) === f && !_gridManagedSan(s)), t = S => compileCustomerSuccessPlanText('T', [], [], S, [], [], {}),
          act = x => (/ACTION 2\.1: ([^\n]*)/.exec(x) || [])[1] || '', note = x => (/NOTE: [^\n]*/.exec(x) || [''])[0], o = {};
          const on = by('ontap'), sg = by('storagegrid'), es = by('eseries'), app = state.systems.filter(_gridManagedSan);
          { const x = t(on); o.on = { title: act(x), note: note(x) }; }
          if (sg.length) { const x = t(sg); o.sg = { title: act(x), note: note(x) }; }
          if (sg.length && app.length) { const x = t(sg.concat(app)); o.sgapp = { title: act(x), note: note(x) }; }
          if (es.length) { const x = t(es); o.es = { title: act(x), note: note(x) }; }
          return o; }""")
        self.assertEqual(r["on"], {"title": "ONTAP OS Upgrades", "note": ""})
        if "sg" in r:
            self.assertEqual(r["sg"]["title"], "StorageGRID OS Upgrades")
            self.assertEqual(r["sg"]["note"], "NOTE: Use Grid Manager for the tasks in this roadmap.")   # no ONTAP wording in a scope that has no ONTAP system
        if "sgapp" in r:   # the storage controller of an appliance is upgraded with its grid: it adds no SANtricity upgrade and no E-Series array to the count
            self.assertEqual(r["sgapp"]["title"], "StorageGRID OS Upgrades")
            self.assertNotIn("SANtricity", r["sgapp"]["note"])
            self.assertNotIn("E-Series", r["sgapp"]["note"])
            self.assertNotIn("ONTAP", r["sgapp"]["note"])
        if "es" in r:
            self.assertEqual(r["es"]["title"], "SANtricity OS Upgrades")
            self.assertEqual(r["es"]["note"], "NOTE: Use SANtricity System Manager for the tasks in this roadmap.")

    def test_the_configuration_review_describes_only_the_products_in_scope(self):
        r = self.page.evaluate(r"""() => { const o = {};
          for (const f of ['ontap', 'storagegrid', 'eseries']) { const S = state.systems.filter(s => _platformFamily(s) === f && !_gridManagedSan(s)); if (!S.length) continue;
            try { const t = compileConfigReviewMd(S, 'T'); o[f] = { covOnt: /Covered for ONTAP/.test(t), covSg: /Covered for StorageGRID/.test(t), covEs: /Covered for E-Series/.test(t), advisor: /Config Advisor/.test(t), cards: /cards in unsupported slots/.test(t) }; }
            catch (e) { o[f] = 'ERR ' + e; } }
          return o; }""")
        self.assertEqual(r["ontap"]["covOnt"], True, r)
        self.assertFalse(r["ontap"]["covSg"] or r["ontap"]["covEs"], r)
        for f, key in (("storagegrid", "covSg"), ("eseries", "covEs")):
            if f in r:
                self.assertTrue(r[f][key], r[f])
                self.assertFalse(r[f]["covOnt"] or r[f]["advisor"] or r[f]["cards"], r[f])

    def test_the_audit_flags_a_system_described_as_ontap_only_because_nothing_else_matched(self):
        r = self.page.evaluate(r"""() => { const base = state.systems.find(s => _platformFamily(s) === 'ontap' && _ontapEvidence(s));
          const x = Object.assign({}, base, { systemName: 'XP-MYSTERY', serialNumber: '100000000003', platformType: 'MYSTERY', platform: 'ZZ9', model: 'ZZ9', ontapVersion: '', osVersion: '' });
          const n = L => L.filter(a => a.rule === 'ontap-by-default').length;
          return { fake: n(_dfConsistencyAudit([x])), real: n(_dfConsistencyAudit(state.systems.filter(s => _platformFamily(s) === 'ontap'))) }; }""")
        self.assertEqual(r, {"fake": 1, "real": 0})

    def test_astra_and_cloud_volumes_service_are_managed_services_and_cloud_volumes_ontap_stays_ontap(self):
        r = self.page.evaluate(r"""() => { const base = state.systems.find(s => _platformFamily(s) === 'ontap' && _ontapEvidence(s));
          const mk = (pt, pl, id, ver) => Object.assign({}, base, { systemName: 'XP-' + id, serialNumber: '1000000000' + id, platformType: pt, platform: pl, model: pl, ontapVersion: ver, osVersion: ver });
          const a = mk('ASTRA', 'ASTRA', '11', ''), c = mk('Cloud Volumes Service', 'CLOUDAWS', '12', ''), v = mk('Cloud Volumes ONTAP', 'CDvM200', '13', '9.15.1P5'), m = mk('MYSTERY', 'ZZ9', '14', '');
          const n = x => _dfConsistencyAudit([x]).filter(z => z.rule === 'ontap-by-default').length;
          return { fam: [a, c, v, m].map(_platformFamily), flagged: [a, c, v, m].map(n), product: _famProduct(_platformFamily(a)) }; }""")
        self.assertEqual(r["fam"], ["managed", "managed", "ontap", "ontap"], r)
        self.assertEqual(r["flagged"], [0, 0, 0, 1], r)     # the two services are decided on; a platform nobody decided on is still reported
        self.assertNotEqual(r["product"], "ONTAP", r)
        # NetApp's page: Astra Control Service is run by NetApp, Astra Control Center by the customer; the platform type says which it is for neither, so no text may claim who manages it
        self.assertNotIn("managed", r["product"], r)

    def test_the_audit_flags_an_upgrade_step_where_the_decision_needs_no_upgrade(self):
        r = self.page.evaluate(r"""() => { const s0 = state.systems.find(s => _platformFamily(s) === 'ontap' && _ontapEvidence(s)), od = window._sysDecision, oc = window._sysChangePlan;
          const v = _dfVerParse('9.15.1P5');
          try { window._sysDecision = () => ({ target: v, current: v, reason: 'none' }); window._sysChangePlan = () => ({ steps: [{ kind: 'upgrade', label: 'Upgrade ONTAP to 9.15.1P5', items: [] }], remaining: [] });
            return _dfConsistencyAudit([s0]).filter(a => a.rule === 'upgrade-step-without-upgrade').length;
          } finally { window._sysDecision = od; window._sysChangePlan = oc; } }""")
        self.assertEqual(r, 1)

    def test_an_action_that_ends_in_a_full_stop_is_not_printed_with_two(self):
        r = self.page.evaluate(r"""() => { const o = window._dfRefreshPlan, S = state.systems.filter(s => _platformFamily(s) === 'ontap' && !_gridManagedSan(s));
          try { window._dfRefreshPlan = () => [{ model: 'FAS0000', n: 2, days: 100, eos: '2027-03-01' }];
            const plan = _dfActionPlan(S, [], []), t = compileExecutiveSummaryMd(S, 'T');
            return { actions: plan.map(p => p.action), refresh: plan.filter(p => /hardware refresh/i.test(p.action)).length, twoStops: (t.match(/(?<!\.)\.\.(?!\.)/g) || []).length };
          } finally { window._dfRefreshPlan = o; } }""")
        self.assertGreaterEqual(r["refresh"], 1)
        for a in r["actions"]:
            self.assertIsNone(re.search(r"[.\s]$", a), a)
        self.assertEqual(r["twoStops"], 0)

    def test_the_ticket_text_of_a_procedure_has_its_placeholders_filled(self):
        r = self.page.evaluate(r"""() => { const save = _DATA_PLAYBOOKS, sys = state.systems.find(s => _platformFamily(s) === 'ontap' && _ontapEvidence(s));
          _DATA_PLAYBOOKS = [{ id: 'test.ticket', match: 'zzprobe', family: 'ontap', cause: 'c', impact: 'i', steps: ['1. Check: vserver show -vserver {svm}'], ticket: { risk: 'Low for {svm}', window: 'Any', rollback: 'vserver modify -vserver {svm} -x' } }];
          try { const p = _dataPlaybook({ description: 'zzprobe finding', riskDetail: '', severity: 'medium', recommendation: '' }, sys); return p ? p.ticket : null; } finally { _DATA_PLAYBOOKS = save; } }""")
        self.assertIsNotNone(r)
        for k in ("risk", "window", "rollback"):
            self.assertNotIn("{", r[k], r)
        self.assertIn("<svm>", r["rollback"])

    def test_a_switch_firmware_banner_is_read_or_cut_at_a_whole_word(self):
        nx = "Cisco Nexus Operating System (NX-OS) Software 10.4(4) TAC support: http://www.cisco.com/tac Copyright (c) 2002-2024, Cisco Systems, Inc. All rights reserved."
        other = "Vendor Networks OS release notes follow the usual pattern and keep going for a long time without any recognisable version marker at all, so cut it well Copyright (c) 2020"
        r = self.page.evaluate("""([nx, other]) => ({ nx: _dfSwFwShort(nx), efos: _dfSwFwShort('EFOS, 3.9.0.2, Linux 4.15.18-d60bb35b, 2016.05.00.06'), other: _dfSwFwShort(other),
          ver: _dfSwBaseline('N9K-C93180YC-FX3', 'Cisco', nx).version })""", [nx, other])
        self.assertEqual(r["nx"], "NX-OS 10.4(4)")
        self.assertEqual(r["efos"], "EFOS 3.9.0.2")
        self.assertEqual(r["ver"], "10.4(4)")
        self.assertTrue(r["other"].endswith("..."), r["other"])
        cut = r["other"][:-3]
        self.assertTrue(other.startswith(cut) and other[len(cut)] == " ", r["other"])   # the cut falls between two words
        self.assertNotIn("Copyright", r["other"])

    def test_an_action_title_in_the_runbook_is_a_clause_not_a_sentence_cut_short(self):
        r = self.page.evaluate(r"""() => { const base = state.systems.find(s => _platformFamily(s) === 'ontap' && _ontapEvidence(s)); if (!base) return null;
          const x = Object.assign({}, base, { risks: [{ severity: 'high', category: 'Lifecycle', description: 'This platform has reached end of availability', riskDetail: 'x', recommendation: '' }] });
          const d = compileExtendedDeliverables([x], x.risks, [], [], [], 'T'); return d.implementationPlans.match(/ACTION \d+: [^\n]*/g) || []; }""")
        self.assertTrue(r, "the runbook has no action for the probe finding")
        for title in r:
            self.assertFalse(title.rstrip().endswith("..."), title)

    def test_fact_check_accepts_a_release_from_the_snapshot_comparison(self):
        r = self.page.evaluate("""() => { _chgCache.set('t|probe', { ok: true, rows: [{ name: 'xp-cluster', os: '9.97.1P6 -> 9.98.1P4' }] }); window._factProv = null; try { _factProv = null; } catch (e) {}
          try { return _dfFactScan('Changed 9.97.1P6 to 9.98.1P4'); } finally { _chgCache.delete('t|probe'); try { _factProv = null; } catch (e) {} } }""")
        self.assertEqual(r, [])

    def test_a_scope_without_ontap_never_reads_ontap_wording(self):
        r = self.page.evaluate(r"""() => { const o = {};
          for (const f of ['eseries', 'storagegrid']) { const S = state.systems.filter(s => _platformFamily(s) === f && !_gridManagedSan(s)); if (!S.length) continue;
            try { const plan = _dfUnbrand(compileCustomerSuccessPlanText('T', [], [], S, [], [], {})), impl = _dfUnbrand(compileExtendedDeliverables(S, [], [], [], [], 'T').implementationPlans), sw = _dfUnbrand(compileSwitchesMd(S, 'T'));
              const sec = _cspDraftObjectives(S, 'T').map(x => ((x.model.measures || []).map(m => m.measuredBy).join(' ')) + ' ' + x.s.title + ' ' + x.s.metricLabel).join(' ');
              o[f] = { plan: (plan.match(/[^\n]*ONTAP[^\n]*/g) || []).filter(l => !/Success Plan \|/.test(l)).slice(0, 5), impl: (impl.match(/[^\n]*ONTAP[^\n]*/g) || []).filter(l => !/https?:\/\//.test(l)).slice(0, 5), sw: (sw.match(/[^\n]*ONTAP[^\n]*/g) || []).slice(0, 3), sec: /ONTAP|Ransomware/.test(sec) }; }
            catch (e) { o[f] = 'ERR ' + e; } }
          return o; }""")
        self.assertTrue(r, "the demo data holds no E-Series or StorageGRID system")
        for f, v in r.items():
            self.assertNotIsInstance(v, str, v)
            self.assertEqual(v["plan"], [], f)
            self.assertEqual(v["impl"], [], f)
            self.assertEqual(v["sw"], [], f)
            self.assertFalse(v["sec"], f)

    def test_the_security_plan_of_a_scope_without_ontap_is_measured_on_its_security_findings(self):
        r = self.page.evaluate(r"""() => { const es = state.systems.find(s => _platformFamily(s) === 'eseries' && !_gridManagedSan(s)), on = state.systems.find(s => _platformFamily(s) === 'ontap' && _ontapEvidence(s));
          if (!es || !on) return null; const t = SUCCESS_PLAN_TEMPLATES.find(x => x.key === 'security_hardening');
          const a = t.evaluate([Object.assign({}, es, { risks: [{ severity: 'high', category: 'Security', description: 'Linux kernel advisory', riskDetail: 'x', recommendation: 'Upgrade SANtricity' }] })]);
          const b = t.evaluate([Object.assign({}, on, { isARPEnabled: false, risks: [] })]);
          return { a: a && { label: a.metricLabel, n: a.metricValue, measure: a.measureText, text: a.challenges }, b: b && { label: b.metricLabel, n: b.metricValue, measure: b.measureText || '' } }; }""")
        self.assertIsNotNone(r)
        self.assertEqual(r["a"]["label"], "Open security risk findings")
        self.assertEqual(r["a"]["n"], 1)
        self.assertNotRegex(r["a"]["measure"] + r["a"]["text"], r"ONTAP|Ransomware")
        self.assertEqual(r["b"]["label"], "Systems without Anti-Ransomware Protection")   # a scope with ONTAP is unchanged
        self.assertEqual(r["b"]["n"], 1)

    def test_the_object_a_finding_names_is_never_a_word_of_its_sentence(self):
        r = self.page.evaluate(r"""() => { const sys = state.systems.find(s => _platformFamily(s) === 'ontap'); const c = d => _rvCtx({ riskDetail: d }, sys);
          return { dns: c('Vserver has a single DNS server configured.').svm, named: c('The SVM vs1 has a single DNS server.').svm, vserver: c('Vserver vs_prod: LDAP signing is off').svm,
            pol: c('Export policy allows every client.').policy, both: [c('Export Policy pol_a on SVM vs1 allows every client address.').policy, c('Export Policy pol_a on SVM vs1 allows every client address.').svm] }; }""")
        self.assertEqual(r["dns"], "<svm>")
        self.assertEqual(r["named"], "vs1")
        self.assertEqual(r["vserver"], "vs_prod")
        self.assertEqual(r["pol"], "<policy>")
        self.assertEqual(r["both"], ["pol_a", "vs1"])

    def test_a_ticket_ends_its_risk_and_window_with_one_full_stop(self):
        r = self.page.evaluate(r"""() => { const base = state.systems.find(s => _platformFamily(s) === 'ontap' && _ontapEvidence(s)); if (!base) return null;
          const x = Object.assign({}, base, { risks: [{ severity: 'high', category: 'Config', description: 'zz probe finding', riskDetail: '', recommendation: '', hasPlaybook: true,
            remediationPlan: { cause: 'c', impact: 'i', steps: ['1. Check: vserver show'], groupKey: '', ticket: { risk: 'Low.', window: 'Any window.', rollback: 'Undo it.' } } }] });
          return _dfAppendProcedureTickets('# T\n', [x]); }""")
        self.assertIsNotNone(r)
        self.assertIn("Risk of the change: Low.  Window: Any window.\n", r)
        self.assertIsNone(re.search(r"(?<!\.)\.\.(?!\.)", r), r)

    def test_a_blank_site_part_is_not_printed_as_an_address_part(self):
        r = self.page.evaluate(r"""() => { const base = state.systems.find(s => _platformFamily(s) === 'ontap'); if (!base) return null;
          const x = enrichSystemTelemetry(Object.assign({}, base, { siteCity: ' Riyadh ', siteState: '  ', siteCountry: 'SA ', siteName: ' Main ' }));
          return { city: x.siteCity, state: x.siteState, country: x.siteCountry, name: x.siteName }; }""")
        self.assertEqual(r, {"city": "Riyadh", "state": "", "country": "SA", "name": "Main"})

    def test_the_configuration_review_counts_a_grid_once_per_check(self):
        r = self.page.evaluate(r"""() => { const rows = [], a = { severity: 'medium', detail: 'Rule "A" stores 1 copy.' }, b = { severity: 'high', detail: 'Rule "B" stores 1 copy.' };
          _cfgPutRow(rows, 'grid', 'G1', 'C1', 14, 'sg:x', a); _cfgPutRow(rows, 'grid', 'G1', 'C1', 14, 'sg:x', b); _cfgPutRow(rows, 'grid', 'G1', 'C1', 14, 'sg:x', a);
          _cfgPutRow(rows, 'grid', 'G1', 'C2', 3, 'sg:x', a); _cfgPutRow(rows, 'grid', 'G1', 'C1', 14, 'sg:y', a);
          return rows.map(r => [r.customer, r.id, r.severity, r.sevRank, r.evidence]); }""")
        self.assertEqual(len(r), 3, r)
        self.assertEqual(r[0][:4], ["C1", "sg:x", "high", 1])
        self.assertIn('Rule "A"', r[0][4])
        self.assertIn('Rule "B"', r[0][4])
        self.assertEqual(r[0][4].count('Rule "A"'), 1)   # the same text is not added twice

    def test_a_plan_with_no_affected_systems_does_not_name_zero_systems(self):
        r = self.page.evaluate(r"""() => { const m = _spComposePlan({ templateKey: 'sla_recovery', metricLabel: 'Share within SLA', metricValue: 60, targetDirection: 'up', affectedSystems: [], stage: 'PREVENT_AND_SOLVE', challenges: 'c', objectives: [], remediationSteps: [] });
          return m.milestones[0].actions.map(a => a.name); }""")
        for name in r:
            self.assertNotRegex(name, r"\b0 systems\b|\(\)")
        self.assertTrue(any(x.startswith("Review the scope of this plan") for x in r), r)

    def test_a_count_of_one_and_a_list_of_addresses_are_polished(self):
        r = self.page.evaluate(r"""() => ({ vol: _dfPolish('Storage efficiency features are not enabled on 1 volumes: a:b', false), drv: _dfPolish('This 2806 system has 1 WUH721818AL5204 drives running a version', false),
          label: _dfPolish('Node 1 ports: e0a, e0b', false), many: _dfPolish('not enabled on 11 volumes: a:b', false), urls: _dfPolish('see https://a.example/x , https://b.example/y', false) })""")
        self.assertIn("on 1 volume:", r["vol"])
        self.assertIn("has 1 WUH721818AL5204 drive running", r["drv"])
        self.assertIn("Node 1 ports", r["label"])
        self.assertIn("on 11 volumes:", r["many"])
        self.assertEqual(r["urls"], "see https://a.example/x, https://b.example/y")

    def test_the_efficiency_procedure_keeps_the_dots_of_a_truncated_list(self):
        r = self.page.evaluate(r"""async () => { await _ensureDataPlaybooks(); const sys = state.systems.find(s => _platformFamily(s) === 'ontap' && _ontapEvidence(s)); if (!sys || !_DATA_PLAYBOOKS.some(e => e.id === 'ontap.inline-efficiency')) return null;
          const p = _dataPlaybook({ description: 'Inline efficiency features are not enabled on non-root volumes', riskDetail: 'Inline efficiency features are not enabled on 4 volumes: vs1:v1, vs1:v2, vs1:v3, ... and 1 other', severity: 'medium', recommendation: '' }, sys);
          return p && p.cause; }""")
        if r is None:
            self.skipTest("the procedure library is not loaded in this run")
        self.assertIsNone(re.search(r"(?<!\.)\.\.(?!\.)", r), r)
        self.assertIn("vs1:v1, vs1:v2, vs1:v3, ... and 1 other)", r)   # Active IQ's own words after the list are kept

    def test_the_runbook_preflight_line_names_other_products_only_when_they_are_in_scope(self):
        r = self.page.evaluate("""() => { const S = state.systems, onl = S.filter(s => _platformFamily(s) === 'ontap'), pick = f => { const L = compileExtendedDeliverables(f, [], [], [], [], 'T').implementationPlans.split(String.fromCharCode(10)), i = L.findIndex(l => l.includes('PRE-FLIGHT CHECKS')); return L.slice(i, i + 3).join(' / '); };
          return { only: pick(onl), all: pick(S) }; }""")
        self.assertNotIn("see per-system checks", r["only"])
        self.assertNotIn("checks for )", r["all"])

    def test_one_cluster_read_through_two_accounts_is_one_cluster_and_is_counted_once(self):
        r = self.page.evaluate("""() => { const mk = (n, acct, sn) => ({ systemName: 'XC-' + n, serialNumber: sn, customerName: 'Split Test Co', clusterName: 'XC-CLUST', accountId: acct, platformType: 'ONTAP', platform: 'AFF-A300', model: 'AFF-A300', osVersion: '9.15.1P20', ontapVersion: '9.15.1P20', hwEndOfSupport: '2027-01-01' });
          const S = [mk('N01', 'acctA', '900000000001'), mk('N02', 'acctB', '900000000002')];
          return { clusters: getClusters(S).length, eos: _dfRefreshPlan(S).reduce((a, x) => a + x.n, 0), audit: _dfConsistencyAudit(S).filter(x => /count/.test(x.rule)).map(x => x.rule) }; }""")
        self.assertEqual(r["clusters"], 1)
        self.assertEqual(r["eos"], 1)
        self.assertEqual(r["audit"], [])

    def test_the_outlook_chart_is_left_out_when_no_critical_or_high_finding_is_cleared(self):
        r = self.page.evaluate("""() => { const o = { now: { critical: 3, high: 14, medium: 50 }, after: { critical: 3, high: 14, medium: 28 }, fixed: { critical: 0, high: 0, medium: 22 } };
          const orig = _dfOutlook; window._dfOutlook = () => o; try { const t = deckSpec('exec', state.systems.slice(0, 40), 'T').slides.map(s => s.title); return t; } finally { window._dfOutlook = orig; } }""")
        self.assertNotIn("Open findings now, and after the recommended upgrades", r)

    def test_a_storagegrid_appliance_controller_shows_the_grid_release_not_its_santricity_os(self):
        r = self.page.evaluate("""() => { const grid = { systemName: 'GR-ADMIN', serialNumber: '100000000003', customerName: 'Grid Test Co', platformType: 'StorageGRID', platform: 'SG-VM', model: 'SG-VM', sgVersion: '12.1.0.1', storagegridTopology: { gridName: 'GR-GRID', sites: [{ name: 'S1', nodes: [] }] } };
          const ctl = { systemName: 'gr-sg-st01', serialNumber: '100000000004', customerName: 'Grid Test Co', platformType: 'E-Series', platform: 'SG5760', model: 'SG5760', santricityVersion: '11.70.2P1', platformExtras: { parentGrid: 'GR-GRID' } };
          const keep = state.systems; state.systems = keep.concat([grid, ctl]); try { const c = getClusters([grid, ctl]).find(x => x.appliance); return { release: c.release, own: c.releases, os: c.osName }; } finally { state.systems = keep; } }""")
        self.assertEqual(r["release"], "12.1.0.1")
        self.assertEqual(r["os"], "StorageGRID")
        self.assertEqual(r["own"], ["11.70.2P1"])

    def test_a_platform_code_shared_by_two_products_still_gets_its_own_products_latest_release(self):
        r = self.page.evaluate("""() => { const g = { systemName: 'SH-GRID', serialNumber: '100000000005', customerName: 'Shared Code Co', platformType: 'StorageGRID', platform: 'E08', model: 'E08', sgVersion: '12.1.0.1' };
          const a = { systemName: 'SH-ARRAY', serialNumber: '100000000006', customerName: 'Shared Code Co', platformType: 'E-Series', platform: 'E08', model: 'E08', santricityVersion: '11.80' };
          const keep = state.systems; state.systems = keep.concat([g, a]); try { return [getLatestSupportedVersion('E08', g), getLatestSupportedVersion('E08', a)]; } finally { state.systems = keep; } }""")
        self.assertRegex(r[0], r"^StorageGRID ")
        self.assertRegex(r[1], r"^SANtricity")

    def test_the_storagegrid_headline_says_how_the_node_count_splits(self):
        r = self.page.evaluate("""() => { const g = { systemName: 'NS-ADMIN', serialNumber: '100000000005', customerName: 'Node Split Co', platformType: 'StorageGRID', platform: 'SG-VM', model: 'SG-VM', sgVersion: '12.1.0.1',
            storagegridTopology: { gridName: 'NS-GRID', installedNodeCount: 3, sites: [{ name: 'S1', nodes: [{ hostName: 'ns-an1', serialNumber: 'AN-1', storageNodeType: 'Primary Admin' }, { hostName: 'ns-st1', serialNumber: 'ST-1', storageNodeType: 'Storage' }, { hostName: 'ns-st2', serialNumber: 'ST-2', storageNodeType: 'Storage' }] }] } };
          const keep = state.systems; state.systems = keep.concat([g]); try { return _dfStorageGridSummaryLine(_dfStorageGridView([g])); } finally { state.systems = keep; } }""")
        self.assertIn("3 nodes (2 storage and 1 admin, gateway or other)", r)

    def test_a_planned_move_to_a_newer_release_is_written_as_a_change_step_even_when_it_clears_no_listed_finding(self):
        r = self.page.evaluate(r"""() => { const od = window._sysDecision; const cur = _dfVerParse('9.15.1P20HF1'), tgt = _dfVerParse('9.15.1P21'), rec = '9.19.1P4';
          const s = { systemName: 'MV-NODE-01', serialNumber: '100000000001', customerName: 'Move Test Co', clusterName: 'MVCLUS01', platformType: 'ONTAP', platform: 'FAS8300', model: 'FAS8300', ontapVersion: '9.15.1P20HF1', recommendedOSVersion: rec, risks: [] };
          try { window._sysDecision = () => ({ product: 'ONTAP', target: tgt, current: cur, leavesLine: false, reason: null, openOnInterim: [], outOfSupport: false });
            const p = _sysChangePlan(s), t = compileChangePlan([s], 'Move Test Co');
            return { steps: p.steps.map(x => [x.kind, x.label, x.count]), rec: p.recommended && p.recommended.text, text: t }; } finally { window._sysDecision = od; } }""")
        self.assertEqual(r["steps"], [["upgrade", "Upgrade ONTAP to 9.15.1P21", 0]])
        self.assertEqual(r["rec"], "9.19.1P4")
        self.assertIn("Upgrade ONTAP to 9.15.1P21", r["text"])
        self.assertNotIn("no change below moves the release", r["text"])

    def test_a_system_already_on_its_planned_release_gets_no_move_step(self):
        r = self.page.evaluate(r"""() => { const od = window._sysDecision; const v = _dfVerParse('9.15.1P21');
          const s = { systemName: 'MV-NODE-02', serialNumber: '100000000002', customerName: 'Move Test Co', platformType: 'ONTAP', platform: 'FAS8300', model: 'FAS8300', ontapVersion: '9.15.1P21', risks: [] };
          try { window._sysDecision = () => ({ product: 'ONTAP', target: v, current: v, leavesLine: false, reason: null, openOnInterim: [], outOfSupport: false }); return _sysChangePlan(s).steps.length; } finally { window._sysDecision = od; } }""")
        self.assertEqual(r, 0)

    def test_the_installed_node_count_is_the_grid_node_count_when_the_topology_lists_more(self):
        r = self.page.evaluate("""() => { const g = { systemName: 'IC-ADMIN', serialNumber: '100000000006', customerName: 'Installed Count Co', platformType: 'StorageGRID', platform: 'SG-VM', model: 'SG-VM', sgVersion: '12.1.0.1',
            storagegridTopology: { gridName: 'IC-GRID', installedNodeCount: 2, sites: [{ name: 'S1', nodes: [{ hostName: 'ic-an1', serialNumber: 'AN-1', storageNodeType: 'Primary Admin' }, { hostName: 'ic-st1', serialNumber: 'ST-1', storageNodeType: 'Storage' }, { hostName: 'ic-gw1', serialNumber: 'GW-1', storageNodeType: 'Gateway' }] }] } };
          const keep = state.systems; state.systems = keep.concat([g]); try { const v = _dfStorageGridView([g]); return [v.totals.nodes, _dfStorageGridSummaryLine(v)]; } finally { state.systems = keep; } }""")
        self.assertEqual(r[0], 2)
        self.assertIn("2 nodes (the installed node count; the topology lists 1 further entry)", r[1])

    def test_a_scope_title_loses_its_kind_prefix_and_a_placeholder_tam_is_not_a_name(self):
        r = self.page.evaluate("""() => [_dfScopeName('Customer: Example Co'), _dfScopeName('Customer_Example_Co'), _dfScopeName('Watchlist: North Sites'),
          _dfTamName([{ salesHealth: { supportTam: 'N/A' } }]), _dfTamName([{ salesHealth: { supportTam: 'N/A' } }, { salesHealth: { supportTam: 'Pat Example (TAM)' } }])]""")
        self.assertEqual(r[0], "Example Co")
        self.assertEqual(r[1], "Example Co")
        self.assertEqual(r[2], "North Sites")
        self.assertEqual(r[3], "")
        self.assertEqual(r[4], "Pat Example")

    def test_a_kind_word_left_in_front_of_a_customer_name_is_dropped_unless_it_is_the_name(self):
        r = self.page.evaluate("""() => { const keep = state.systems; state.systems = keep.concat([{ systemName: 'x', serialNumber: '100000000001', customerName: 'Customer Care Example' }]);
          try { return [_dfScopeName('Customer Not A Real Customer Name'), _dfScopeName('Customer Care Example')]; } finally { state.systems = keep; } }""")
        self.assertEqual(r[0], "Not A Real Customer Name")
        self.assertEqual(r[1], "Customer Care Example")

    def test_a_support_bulletin_id_in_front_of_guidance_leaves_no_colon_or_impact_tag(self):
        r = self.page.evaluate("""() => [_rrCleanGuide('SU999: [Impact Critical] LDAP connections fail'), _rrCleanGuide('CONTAP-825174: ONTAP node in reboot loop'), _rrCleanGuide(': [Impact High] Something broke here')]""")   # compliance-ok: made-up test id for the scrub of a leading bulletin id
        self.assertEqual(r[0], "LDAP connections fail")
        self.assertEqual(r[1], "ONTAP node in reboot loop")
        self.assertEqual(r[2], "Something broke here")

    def test_a_heading_that_is_a_system_name_with_a_section_number_keeps_its_capitals(self):
        r = self.page.evaluate("""() => _dxHeadText('2.4 HOST-ABCDE-01')""")
        self.assertEqual(r, "2.4 HOST-ABCDE-01")

    def test_a_placeholder_account_team_name_is_not_a_name(self):
        r = self.page.evaluate("""() => [_dfRealName('N/A'), _dfRealName(' Pat Example '), _dfRealName('Unassigned')]""")
        self.assertEqual(r, ["", "Pat Example", ""])

    def test_the_severity_outlook_table_writes_zero_not_an_empty_cell(self):
        r = self.page.evaluate("""() => _wdTable(['Severity', 'Now', 'After'], [['Critical', String(3), String(0)]])""")
        self.assertIn("| Critical | 3 | 0 |", r)

    def test_a_review_whose_only_findings_are_command_only_leaves_no_empty_table(self):
        r = self.page.evaluate("""() => { const orig = _cfgReview; const row = { name: 'c1', customer: 'X', id: 'unowned', src: 'aiq', severity: 'medium', sevRank: 2, evidence: '' };
          window._cfgReview = () => ({ rows: [row], clusters: 1, checks: [{ check: { id: 'unowned', label: 'Unowned disks', src: 'aiq', rec: 'Assign them', cmd: ['storage disk show'] }, rows: [row] }] });
          try { const NL = String.fromCharCode(10); return [_dfAppendCfg('X' + NL, [{}], 'brief'), _dfAppendCfg('X' + NL, [{}], 'cli')]; } finally { window._cfgReview = orig; } }""")
        self.assertNotIn("Check | Source", r[0])
        self.assertIn("Unowned disks", r[1])

    def test_an_all_capitals_system_name_with_a_tag_stays_a_list_item_in_word(self):
        r = self.page.evaluate("""() => { const NL = String.fromCharCode(10); const d = _dxParse(['1. Item', '   - BONP1BKSTR001 [archived 17 November 2026]', '   - BONP1BKSTR002 [archived 17 November 2026]'].join(NL), false, {}); return d.blocks.filter(b => /BONP1/.test(JSON.stringify(b))).map(b => b.t); }""")
        self.assertTrue(r and all(x == "bullet" for x in r), r)

    def test_a_site_name_with_a_space_before_the_comma_is_written_cleanly(self):
        r = self.page.evaluate("""() => _dfPolish('Johannesburg Site ZA, Johannesburg , ZA | AFF A700', false)""")
        self.assertIn("Johannesburg, ZA", r)
        self.assertNotIn(" , ", r)

    def test_a_system_with_the_name_of_an_archived_one_says_it_replaces_it(self):
        r = self.page.evaluate("""() => { const live = { systemName: 'RP-NODE-01', serialNumber: '100000000001', customerName: 'Replace Test Co' };
          const keepSys = state.systems, keepArc = state.archive; state.systems = keepSys.concat([live]);
          state.archive = { systems: [{ serial: '100000000002', name: 'rp-node-01', customer: 'Replace Test Co', lastSeen: '2026-11-17' }, { serial: '100000000003', name: 'other', customer: 'Replace Test Co' }] };
          try { return [_replacesEarlier(live), _replacesEarlier({ systemName: 'other-live', serialNumber: '100000000004', customerName: 'Replace Test Co' })]; } finally { state.systems = keepSys; state.archive = keepArc; } }""")
        self.assertEqual(r[0]["serial"], "100000000002")
        self.assertIsNone(r[1])


if __name__ == "__main__":
    unittest.main()
