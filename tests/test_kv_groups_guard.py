"""A shorter list of subgroups keeps the longer one as aiq_custom_groups_previous (tools/state_store.kv_set)."""
import json, os, sqlite3, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import state_store as ss


class GroupsGuard(unittest.TestCase):
    def test_emptied_list_keeps_previous(self):
        db = sqlite3.connect(':memory:')
        g = json.dumps([{"id": "g1", "name": "A", "systemSerials": ["1"]}])
        self.assertTrue(ss.kv_set(db, 'aiq_custom_groups', g))
        self.assertTrue(ss.kv_set(db, 'aiq_custom_groups', '[]'))
        kv = ss.kv_all(db)
        self.assertEqual(kv['aiq_custom_groups'], '[]')
        self.assertEqual(kv['aiq_custom_groups_previous'], g)
        self.assertTrue(ss.kv_set(db, 'aiq_custom_groups', json.dumps([{"id": "g2"}])))   # a longer list does not touch the saved copy
        self.assertEqual(ss.kv_all(db)['aiq_custom_groups_previous'], g)


if __name__ == '__main__':
    unittest.main()
