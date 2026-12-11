"""LUN history: every LUN of a harvest is recorded; history gets a row only when a LUN is new or changed; a LUN that disappears keeps its old last_seen.
Runs the real _init_db schema and _record_luns / handle_lun_history logic in a child process on an empty temporary data folder."""
import json, os, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHILD = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
import server
db = server._init_db()
def lun(u, usable, used): return {"uuid": u, "svm": "svm1", "path": "/vol/v/" + u, "usableKiB": usable, "usedKiB": used}
def harvest(day, rows):
    server._pending_lun_rows["SN1"] = rows
    server._record_luns(db, "acct", [{"serialNumber": "SN1"}], day); db.commit()
harvest("2026-12-01", [lun("a", 100, 50), lun("b", 100, 100)])
harvest("2026-12-02", [lun("a", 100, 50), lun("b", 100, 100)])          # nothing changed
harvest("2026-12-03", [lun("a", 100, 60), lun("c", 200, 10)])           # a grew, b is gone, c is new
n_hist = {r[0]: r[1] for r in db.execute("select lun_uuid, count(*) from lun_history group by lun_uuid")}
latest = {r[0]: r[1:] for r in db.execute("select lun_uuid, used_kib, first_seen, last_seen from lun_latest")}
# a system that is not in the saved systems keeps its pending rows (they belong to an account that is not saved yet)
server._pending_lun_rows["SN9"] = [lun("z", 1, 1)]
server._record_luns(db, "acct", [{"serialNumber": "SN1"}], "2026-12-04")
# growth: LUN "g1" 80%+ written, 20 days of history; "g2" has a single row (no growth known); "low" is under 80%
for d, used in (("2026-11-01", 100), ("2026-11-20", 150), ("2026-12-10", 190)):
    db.execute("insert or replace into lun_history values ('SN3','g1',?,1000,?)", (d, used + 700))
db.execute("insert into lun_latest values ('SN3','g1','acct','s','/vol/v/g1',1000,890,'2026-11-01','2026-12-10')")
db.execute("insert into lun_history values ('SN3','g2','2026-12-10',1000,900)")
db.execute("insert into lun_latest values ('SN3','g2','acct','s','/vol/v/g2',1000,900,'2026-12-10','2026-12-10')")
db.execute("insert into lun_history values ('SN3','low','2026-11-01',1000,100)")
db.execute("insert into lun_latest values ('SN3','low','acct','s','/vol/v/low',1000,100,'2026-11-01','2026-12-10')")
growth = server._lun_growth(db, 30)
# retention: a LUN with daily rows 200-190 days old, a recent row, and a LUN not seen for 500 days
today = "2027-06-30"
for d in ("2026-12-10", "2026-12-12", "2026-12-20", "2027-01-05", "2027-01-20", "2027-06-20"):
    db.execute("insert or replace into lun_history values ('SN2','m',?,100,10)", (d,))
db.execute("insert into lun_latest values ('SN2','m','acct','s','/vol/v/m',100,10,'2026-12-10','2027-06-30')")
db.execute("insert into lun_history values ('SN2','old','2025-01-01',100,10)")
db.execute("insert into lun_latest values ('SN2','old','acct','s','/vol/v/o',100,10,'2025-01-01','2025-02-01')")
thinned, gone = server._prune_lun_history(db, today)
kept_m = [r[0] for r in db.execute("select snapshot_date from lun_history where serial_number='SN2' and lun_uuid='m' order by 1")]
old_left = db.execute("select (select count(*) from lun_latest where lun_uuid='old') + (select count(*) from lun_history where lun_uuid='old')").fetchone()[0]
print(json.dumps({"hist": n_hist, "latest": latest, "kept": sorted(server._pending_lun_rows), "ret": [thinned, gone, kept_m, old_left], "growth": growth}))
"""
class LunHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = tempfile.mkdtemp()
        env = dict(os.environ, ARIA_DATA_DIR=d)
        p = subprocess.run([sys.executable, '-c', CHILD, ROOT], capture_output=True, text=True, encoding='utf-8', env=env, timeout=120)
        if p.returncode: raise AssertionError(p.stderr[-800:])
        cls.o = json.loads(p.stdout.strip().splitlines()[-1])
    def test_history_rows_only_for_new_or_changed_luns(self):
        self.assertEqual(self.o['hist'], {'a': 2, 'b': 1, 'c': 1})   # a: first + the growth; b: first only (day 2 unchanged); c: first
    def test_latest_keeps_first_and_last_seen(self):
        self.assertEqual(self.o['latest']['a'], [60, '2026-12-01', '2026-12-03'])
        self.assertEqual(self.o['latest']['b'], [100, '2026-12-01', '2026-12-02'])   # gone after day 2: its last_seen stays
        self.assertEqual(self.o['latest']['c'], [10, '2026-12-03', '2026-12-03'])
    def test_rows_of_unsaved_systems_are_kept_for_later(self):
        self.assertEqual(self.o['kept'], ['SN9'])
    def test_retention_thins_old_rows_to_month_end_and_drops_gone_luns(self):
        thinned, gone, kept, old_left = self.o['ret']
        # rows before 2027-01-01 (180 days before 2027-06-30) keep the last of the month; the recent ones stay as they are
        self.assertEqual(kept[0], '2026-12-20')            # December: only the last row of the month stays
        self.assertNotIn('2026-12-10', kept); self.assertNotIn('2026-12-12', kept)
        self.assertEqual(kept[1:], ['2027-01-05', '2027-01-20', '2027-06-20'])   # newer than the cut-off: untouched
        self.assertEqual((thinned, gone, old_left), (4, 1, 0))   # 4 = two December rows, one of lun a, and the first November row of the growth fixture
    def test_growth_uses_the_row_at_the_window_start_or_the_first_row(self):
        g = self.o['growth']
        # as of 2026-12-10 the 30-day window starts 2026-11-10: the row at or before is 2026-11-01 (used 800), now 890
        self.assertEqual(g['g']['SN3']['g1'], [890 - 800, 39])
        self.assertNotIn('g2', g['g']['SN3'])      # one harvest only: no growth is known
        self.assertNotIn('low', g['g']['SN3'])     # under 80% written: not reported
if __name__ == '__main__':
    unittest.main()
