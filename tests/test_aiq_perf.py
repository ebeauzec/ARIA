"""Active IQ performance report (CSV): columns found by name, bad rows counted, hourly points merged, summary read for engineers.
Placeholder names only (cluster-a, Customer A)."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import aiq_perf as ap  # noqa: E402

HDR = "CLUSTER NAME,CUSTOMER NAME,TIME,IOPS OPS/SEC,INS MB/SEC,OUTS MB/SEC\n"
CSV = HDR + "\n".join([
    "cluster-a,Customer A,\"Mon, 07 Dec 2026 02:00:00\",1000,100,300",
    "cluster-a,Customer A,\"Mon, 07 Dec 2026 03:00:00\",4000,200,600",
    "cluster-a,Customer A,\"Mon, 07 Dec 2026 04:00:00\",2000,900,100",
    "cluster-b,Customer B,\"Mon, 07 Dec 2026 02:00:00\",50,1,2",
    "cluster-b,Customer B,not a time,50,1,2",
    "cluster-b,Customer B,\"Mon, 07 Dec 2026 03:00:00\",,1,2",
]) + "\n"


class Parse(unittest.TestCase):
    def test_columns_are_found_by_name_and_the_rest_reported(self):
        c = ap.match_columns(["OUTS MB/SEC", "Cluster Name", "Customer Name", "Time", "IOPS OPS/SEC", "INS MB/SEC", "Read Hit %"])
        self.assertEqual((c['outMBs'], c['cluster'], c['customer'], c['time'], c['iops'], c['inMBs']), (0, 1, 2, 3, 4, 5))
        self.assertEqual(c['unused'], ["Read Hit %"])
        self.assertEqual(ap.match_columns(["Cluster", "Time", "IOPS", "Latency (ms)"])['latMs'], 3)

    def test_rows_are_read_and_bad_ones_counted(self):
        r = ap.parse_csv(CSV)
        self.assertTrue(r['ok'])
        self.assertEqual((len(r['points']), r['skipped'], r['rows']), (4, 2, 6))
        self.assertEqual(r['points'][0]['t'], '2026-12-07T02:00:00')
        self.assertEqual(r['points'][1]['outMBs'], 600.0)

    def test_a_report_without_the_needed_columns_is_refused_with_the_names_it_has(self):
        r = ap.parse_csv("Name,Value\nx,1\n")
        self.assertFalse(r['ok'])
        self.assertIn('Columns found: Name, Value', r['error'])

    def test_semicolon_files_with_a_byte_order_mark_and_thousands_commas(self):
        r = ap.parse_csv("\ufeffCLUSTER NAME;TIME;IOPS OPS/SEC\ncluster-a;2026-12-07 02:00:00;\"1,500\"\n")
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['points'][0]['iops'], 1500.0)


class Store(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def test_import_twice_does_not_double_the_hours(self):
        a = ap.import_csv(self.d, 'r.csv', CSV)
        b = ap.import_csv(self.d, 'r.csv', CSV)
        self.assertEqual((a['added'], b['added']), (4, 0))
        self.assertEqual(sum(s['hours'] for s in ap.overview(self.d)['clusters']), 4)
        self.assertEqual(len(ap.overview(self.d)['imports']), 2)

    def test_summary_peaks_and_ratios(self):
        ap.import_csv(self.d, 'r.csv', CSV)
        s = [x for x in ap.overview(self.d)['clusters'] if x['cluster'] == 'cluster-a'][0]
        self.assertEqual((s['hours'], s['start'], s['end']), (3, '2026-12-07T02:00:00', '2026-12-07T04:00:00'))
        self.assertEqual(s['peakIops'], {'value': 4000.0, 'at': '2026-12-07T03:00:00'})
        self.assertEqual(s['avgIops'], round(7000 / 3, 1))
        self.assertEqual(s['peakTotalMBs'], {'value': 1000.0, 'at': '2026-12-07T04:00:00'})   # 900 + 100: the throughput peak is not at the IOPS peak
        self.assertEqual(s['atPeakIops']['totalMBs'], 800.0)
        self.assertEqual(s['peakInMBs']['value'], 900.0)
        self.assertEqual(s['peakOutMBs']['value'], 600.0)
        self.assertEqual(s['atPeakThroughput']['iops'], 2000.0)
        self.assertEqual(s['ioSizeAtPeakIopsKiB'], round(800 * 1024 / 4000, 2))      # 204.8 KiB per I/O at the IOPS peak
        self.assertNotIn('latency', s)

    def test_latency_is_summarised_when_the_report_has_it(self):
        ap.import_csv(self.d, 'l.csv', "CLUSTER NAME,TIME,IOPS,LATENCY MS\ncluster-a,2026-12-07 02:00:00,1000,2\ncluster-a,2026-12-07 03:00:00,3000,6\ncluster-a,2026-12-07 04:00:00,0,90\n")
        lat = ap.overview(self.d)['clusters'][0]['latency']
        self.assertEqual((lat['maxMs'], lat['iopsWeightedMs']), (90.0, 5.0))             # idle hour's 90 ms does not weigh in

    def test_delete_one_and_all(self):
        ap.import_csv(self.d, 'r.csv', CSV)
        self.assertEqual(ap.delete(self.d, 'CLUSTER-B'), 1)
        self.assertEqual([c['cluster'] for c in ap.overview(self.d)['clusters']], ['cluster-a'])
        self.assertEqual(ap.delete(self.d), 1)
        self.assertEqual(ap.overview(self.d)['clusters'], [])


if __name__ == "__main__":
    unittest.main()
