import json, os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import library_updater as lu  # noqa: E402


def _w(d, name, obj):
    with open(os.path.join(d, name), 'w', encoding='utf-8') as fh:
        json.dump(obj, fh)


class ResolvedLedger(unittest.TestCase):
    def test_a_new_machine_starts_with_the_items_the_maintainer_resolved(self):
        with tempfile.TemporaryDirectory() as dev, tempfile.TemporaryDirectory() as new:
            _w(dev, lu.QUEUE_NAME, {'items': {
                'a1': {'id': 'a1', 'kind': 'page-changed', 'title': 'P changed', 'status': 'acknowledged'},
                'v1': {'id': 'v1', 'kind': 'new-version', 'title': 'Trident 26.10', 'status': 'closed'},
                'o1': {'id': 'o1', 'kind': 'page-changed', 'title': 'Open one', 'status': 'open'}}})
            self.assertEqual(lu.export_resolved(dev), 2)
            with open(os.path.join(dev, lu.RESOLVED_NAME), encoding='utf-8') as fh:
                led = json.load(fh)
            self.assertNotIn('o1', led['ids'])
            _w(new, lu.RESOLVED_NAME, led)
            _w(new, lu.QUEUE_NAME, {'items': {
                'a1': {'id': 'a1', 'kind': 'page-changed', 'title': 'P changed', 'status': 'open'},
                'zz': {'id': 'zz', 'kind': 'new-version', 'title': 'Trident 26.10', 'status': 'open'},
                'o1': {'id': 'o1', 'kind': 'page-changed', 'title': 'Open one', 'status': 'open'}}})
            q = lu.load_queue(new)
            self.assertEqual(q['a1']['status'], 'acknowledged')
            self.assertEqual(q['zz']['status'], 'acknowledged')   # same release, another item id
            self.assertEqual(q['o1']['status'], 'open')

    def test_the_ledger_ships_in_the_reference_pack(self):
        import reference_pack as rp
        self.assertIn('library_resolved.json', rp.DATA_FILES)

    def test_every_approved_local_procedure_is_also_shipped(self):
        loc = os.path.join(ROOT, 'data', 'playbooks_local.json')
        if not os.path.exists(loc):
            self.skipTest('no local procedures on this machine')

        def ids(f, only_approved):
            with open(f, encoding='utf-8') as fh:
                v = json.load(fh).get('playbooks') or []
            v = v if isinstance(v, list) else list(v.values())
            return {x['id'] for x in v if x.get('id') and (not only_approved or x.get('status') == 'approved')}
        missing = ids(loc, True) - ids(os.path.join(ROOT, 'tools', 'playbooks.json'), False)
        self.assertFalse(missing, 'approved on this machine but not shipped (run tools/reference_pack.py refresh-seed): %s' % sorted(missing))


if __name__ == '__main__':
    unittest.main()
