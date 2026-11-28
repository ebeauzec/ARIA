"""tools/playbook_drafter.py: a draft procedure from the EMS event page a finding links. No network: pages come from a fake fetch and a temporary data folder."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import playbook_drafter as pd  # noqa: E402
import playbook_verify as pv  # noqa: E402
import playbooks as pb  # noqa: E402

EMS_URL = 'https://docs.netapp.com/us-en/ontap-ems/ic-hainterconnectlinkdown-events.html'
EMS = ('<html><body><main><h1>ic.hainterconnectlinkdown events</h1><h2>ic.HAInterconnectLinkDown</h2><h3>Severity</h3><p>ERROR</p><h3>Corrective Action</h3>'
       '<p>Verify that both controllers in the HA pair are operational. For internally connected links, disable and reenable the links one at a time by using the '
       '(privilege: advanced) "system ha interconnect link off" and "system ha interconnect link on" commands. If the problem persists, contact NetApp technical support.</p>'
       '<h3>Syslog Message</h3><p>HA interconnect link down</p></main></body></html>')


def cli(command, params):
    return '<html><head><title>%s</title></head><body><main><h1>%s</h1><p>%s</p><h2>Parameters</h2>%s</main></body></html>' % (
        command, command, 'Description of the command. ' * 12, ''.join('<p>[-%s <text>] - A parameter</p>' % p for p in params))


class Fetcher:
    def __init__(self, pages):
        self.pages = pages

    def __call__(self, url):
        v = self.pages.get(url)
        return (v, None) if v else (None, 'HTTP 404')


def gap(**kw):
    g = {'key': 'ontap | HA Configuration | HA Interconnect Link is Down', 'families': ['ontap'], 'count': 2, 'detail': 'A link is down.', 'recommendation': 'Investigate.', 'urls': [EMS_URL]}
    g.update(kw)
    return g


class DrafterTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, 'data'))

    def put(self, *gaps):
        with open(os.path.join(self.d, 'data', pb.GAPS_NAME), 'w') as fh:
            json.dump({'gaps': {g['key']: g for g in gaps}}, fh)

    def test_parse_ems_reads_event_and_corrective_action(self):
        t = pd._page_text(Fetcher({EMS_URL: EMS}), EMS_URL)
        e = pd.parse_ems(t)
        self.assertEqual(e['event'], 'ic.HAInterconnectLinkDown')
        self.assertEqual(e['severity'], 'ERROR')
        self.assertEqual(len(e['actions']), 3)

    def test_draft_is_written_and_approved_only_when_its_commands_check_out(self):
        pages = {EMS_URL: EMS, 'https://docs.netapp.com/us-en/ontap-cli/event-log-show.html': cli('event log show', ['message-name']),
                 'https://docs.netapp.com/us-en/ontap-cli/system-ha-interconnect-link-off.html': cli('system ha interconnect link off', ['node', 'link']),
                 'https://docs.netapp.com/us-en/ontap-cli/system-ha-interconnect-link-on.html': cli('system ha interconnect link on', ['node', 'link'])}
        self.put(gap())
        res = pd.run(self.d, fetch=Fetcher(pages), log=lambda *a: None)
        self.assertEqual(res['drafted'], ['ontap.auto-ha-interconnect-link-is-down'])
        doc = json.load(open(os.path.join(self.d, 'data', pb.LOCAL_NAME)))
        e = doc['playbooks'][0]
        self.assertEqual(e['status'], 'draft')
        self.assertIn('event log show -message-name ic.HAInterconnectLinkDown', e['steps'][0])
        self.assertTrue(any('Commands: system ha interconnect link off ; system ha interconnect link on' in s for s in e['steps']))
        ok, kept = pv.promote(self.d, fetch=Fetcher(pages))
        self.assertEqual((ok, kept), (['ontap.auto-ha-interconnect-link-is-down'], {}))

    def test_a_command_the_reference_does_not_have_keeps_it_a_draft(self):
        pages = {EMS_URL: EMS, 'https://docs.netapp.com/us-en/ontap-cli/event-log-show.html': cli('event log show', ['message-name'])}
        self.put(gap())
        pd.run(self.d, fetch=Fetcher(pages), log=lambda *a: None)
        ok, kept = pv.promote(self.d, fetch=Fetcher(pages))
        self.assertEqual(ok, [])
        self.assertIn('not-found', kept['ontap.auto-ha-interconnect-link-is-down'][0])

    def test_findings_without_an_event_page_are_left_for_a_person_and_not_retried_at_once(self):
        g = gap(key='ontap | System Configuration | System has expiring SOFTWARE licenses', urls=['https://kb.netapp.com/x'])
        self.put(g)
        res = pd.run(self.d, fetch=Fetcher({}), log=lambda *a: None, now=1000)
        self.assertEqual(res['drafted'], [])
        self.assertEqual(list(res['left'].values()), ['no EMS event page linked by the finding'])
        again = pd.run(self.d, fetch=Fetcher({}), log=lambda *a: None, now=2000)
        self.assertEqual(again['left'], {})

    def test_a_gap_without_an_event_page_gets_verified_candidate_pages_on_its_review_item(self):
        key = 'ontap | Service Processor | The service processor network is offline'
        g = gap(key=key, urls=['https://kb.netapp.com/x'])
        self.put(g)
        with open(os.path.join(self.d, 'data', 'library_sitemap_state.json'), 'w') as fh:
            json.dump({'sections': {'ontap': {'system-admin/configure-service-processor-network-task.html': '2026-01-01', 'a/unrelated-backup-task.html': '2026-01-01'}}}, fh)
        qid = pb._gap_id(key)
        with open(os.path.join(self.d, 'data', 'library_update_queue.json'), 'w') as fh:
            json.dump({'items': {qid: {'id': qid, 'kind': 'playbook-gap', 'status': 'open'}}}, fh)
        url = 'https://docs.netapp.com/us-en/ontap/system-admin/configure-service-processor-network-task.html'
        good = '<html><head><title>Configure the service processor network</title></head><body><main><h2>Steps</h2><ol><li>Run the command first.</li><li>Check it.</li></ol></main></body></html>'
        res = pd.run(self.d, fetch=Fetcher({url: good}), log=lambda *a: None)
        self.assertEqual(res['drafted'], [])
        q = json.load(open(os.path.join(self.d, 'data', 'library_update_queue.json')))['items'][qid]
        self.assertEqual([c['url'] for c in q['candidates']], [url])

    def test_a_procedure_drafted_from_a_task_page_is_rewritten_when_the_page_steps_change(self):
        import docs_mirror as dm
        url = 'https://docs.netapp.com/us-en/ontap/a/fix-widget-task.html'
        def page(cmd):
            return ('<html><head><title>Repair the broken widget</title></head><body><article><h1>Repair the broken widget</h1><div class="paragraph"><p>' + 'You can repair a broken widget here. ' * 8 + '</p></div>'
                    '<div class="sect1"><h2>Repair it</h2><div class="olist arabic"><div class="title">Steps</div><ol>' + '<li><p>Run <code>%s</code> now.</p></li>' % cmd * 3 + '</ol></div></div></article></body></html>')
        json.dump({'sections': {'ontap': {'a/fix-widget-task.html': '2026-01-01'}}}, open(os.path.join(self.d, 'data', 'library_sitemap_state.json'), 'w'))
        dm.crawl(self.d, fetch=lambda u: (page('system widget repair'), None), sleep=lambda s: None, log=lambda *a: None)
        entry, why = pd.build_from_task({'key': 'ontap | X | Repair of the broken widget', 'families': ['ontap'], 'detail': 'd'}, url, dm.struct_of(self.d, url))
        self.assertTrue(entry, why)
        json.dump({'playbooks': [entry]}, open(os.path.join(self.d, 'data', pb.LOCAL_NAME), 'w'))
        self.assertEqual(pd.refresh_auto(self.d, log=lambda *a: None), [])      # the page has not changed
        json.dump({'sections': {'ontap': {'a/fix-widget-task.html': '2026-06-01'}}}, open(os.path.join(self.d, 'data', 'library_sitemap_state.json'), 'w'))
        dm.crawl(self.d, fetch=lambda u: (page('system widget fix'), None), sleep=lambda s: None, log=lambda *a: None)
        self.assertEqual(pd.refresh_auto(self.d, log=lambda *a: None), [entry['id']])
        new = json.load(open(os.path.join(self.d, 'data', pb.LOCAL_NAME)))['playbooks'][0]
        self.assertIn('system widget fix', new['steps'][0])

    def test_only_ontap_findings_and_an_older_release_page_is_read_as_current(self):
        self.assertEqual(pd._ems_url('https://docs.netapp.com/us-en/ontap-ems-9121/ic-hainterconnectlinkdown-events.html'), EMS_URL)
        self.put(gap(key='eseries | Security | Some long finding title here', families=['eseries']))
        res = pd.run(self.d, fetch=Fetcher({EMS_URL: EMS}), log=lambda *a: None)
        self.assertEqual((res['drafted'], res['left']), ([], {}))


if __name__ == '__main__':
    unittest.main()
