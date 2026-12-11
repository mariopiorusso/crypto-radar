import gzip
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts import derivatives_sample_check as sc


class SampleCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def zipfile(self, name, text):
        p = self.d / name
        with zipfile.ZipFile(p, 'w') as z:
            z.writestr(name.replace('.zip', '.csv'), text)
        return p

    def test_metrics_interval_and_gap_counted(self):
        text = ('create_time,symbol,sum_open_interest\n2026-11-01 00:00:00,X,1\n'
                '2026-11-01 00:05:00,X,2\n2026-11-01 00:15:00,X,3\n')
        r = sc.check_metrics([self.zipfile('m.zip', text)])
        self.assertEqual(r['interval_seconds'], {300: 1, 600: 1})
        self.assertEqual(r['rows_per_file'], {3: 1})

    def test_headerless_spot_aggtrades_buyer_maker_means_taker_sell(self):
        text = ('1,10.0,2.0,1,1,1761955200000000,True,True\n'
                '2,10.0,3.0,2,2,1761955200100000,False,True\n')
        r = sc.check_trades([self.zipfile('a.zip', text)], 6, buyer_maker=True, headerless=(2, 5))
        self.assertEqual((r['taker_sell_qty'], r['taker_buy_qty']), (2.0, 3.0))
        self.assertEqual(r['ts_units'], {'us': 2})
        self.assertEqual(r['unknown_side_rows'], 0)

    def test_side_column_and_unknown_side(self):
        p = self.d / 'b.csv.gz'
        with gzip.open(p, 'wt') as f:
            f.write('timestamp,symbol,side,size,price\n1761955200.1,X,Buy,1,1\n1761955200.2,X,Sell,4,1\n1761955200.3,X,,9,1\n')
        r = sc.check_trades([p], 'side', buyer_maker=False)
        self.assertEqual((r['taker_buy_qty'], r['taker_sell_qty'], r['unknown_side_rows']), (1.0, 4.0, 1))
        self.assertEqual(r['ts_units'], {'s': 3})


if __name__ == '__main__':
    unittest.main()
