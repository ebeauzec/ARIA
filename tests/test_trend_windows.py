import os, sys, sqlite3, json, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import server
from datetime import date, timedelta


class TrendPeriodTests(unittest.TestCase):
    def test_a_change_counts_only_in_the_period_it_happened(self):
        db = sqlite3.connect(':memory:')
        db.execute("CREATE TABLE system_snapshots (serial_number TEXT, snapshot_date TEXT, customer_name TEXT, system_name TEXT, snapshot_json TEXT, captured_at TEXT, PRIMARY KEY (serial_number, snapshot_date))")
        db.execute("CREATE TABLE reporting_systems (serial_number TEXT, cluster_name TEXT)")
        server._trend_cache.update({"db": None, "days": {}, "stamp": {}})
        today = date.today()
        def put(d, crit):
            for k in range(6):
                snap = {"riskCounts": {"critical": crit, "high": 1, "medium": 0, "low": 0}}
                db.execute("INSERT INTO system_snapshots VALUES (?,?,?,?,?,?)", (f'S{k}', (today - timedelta(days=d)).isoformat(), 'C', 'n', json.dumps(snap), 'x'))
        put(90, 1); put(60, 1); put(30, 5); put(0, 5)     # rose once, between 60 and 30 days ago
        for k in range(6, 9):                              # three systems that only joined today are not counted in any period
            db.execute("INSERT INTO system_snapshots VALUES (?,?,?,?,?,?)", (f'S{k}', today.isoformat(), 'C', 'n', json.dumps({"riskCounts": {"critical": 9}}), 'x'))
        w = {x['n']: x for x in server._get_trend_windows(db)}
        self.assertEqual((w[30]['then']['critical'], w[30]['now']['critical']), (30, 30))   # steady in the last 30 days
        self.assertEqual((w[60]['then']['critical'], w[60]['now']['critical']), (6, 30))    # the rise
        self.assertEqual((w[90]['then']['critical'], w[90]['now']['critical']), (6, 6))     # steady before it
