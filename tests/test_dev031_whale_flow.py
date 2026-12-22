import hashlib
import io
import json
import math
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest import mock

from research.whale_flow import aggregate as ag
from research.whale_flow import common as cm
from research.whale_flow import project as pj

T0 = 1702425600000  # 2023-12-13 00:00 UTC


def csv_text(rows, header=True):
    lines = ['agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker'] if header else []
    for i, (price, qty, t, maker) in enumerate(rows):
        lines.append(f'{i},{price},{qty},{i},{i},{t},{"true" if maker else "false"}')
    return '\n'.join(lines) + '\n'


def make_zip(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('X-aggTrades-2023-12-13.csv', text)
    return buf.getvalue()


class FakeResp:
    def __init__(self, content, status=200):
        self.content, self.status_code = content, status
        self.text = content.decode('latin-1')

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeSession:
    def __init__(self, blobs, tamper=False):
        self.blobs, self.tamper, self.calls = blobs, tamper, []

    def get(self, url, **kw):
        self.calls.append(url)
        if url.endswith('.CHECKSUM'):
            b = self.blobs.get(url[:-9])
            if b is None:
                return FakeResp(b'', 404)
            sha = hashlib.sha256(b).hexdigest()
            if self.tamper:
                sha = '0' * 64
            return FakeResp(f'{sha}  file.zip\n'.encode())
        return FakeResp(self.blobs[url])


class ParseTests(unittest.TestCase):
    def test_sides_hours_and_large(self):
        rows = [(10.0, 1.0, T0 + 1, False),          # buy 10
                (10.0, 100.0, T0 + 2, True),         # sell 1000 (large at thr 500)
                (20.0, 50.0, T0 + 3600000 + 5, False),  # buy 1000 next hour (large)
                (21.0, 1.0, T0 + 3600000 + 9, True)]
        hourly, hist, n = ag.parse_lines(io.StringIO(csv_text(rows)), 500.0)
        self.assertEqual(n, 4)
        h0, h1 = hourly[T0], hourly[T0 + 3600000]
        self.assertAlmostEqual(h0['all_buy'], 10.0)
        self.assertAlmostEqual(h0['all_sell'], 1000.0)
        self.assertAlmostEqual(h0['large_sell'], 1000.0)
        self.assertEqual(h0['large_buy'], 0.0)
        self.assertAlmostEqual(h1['large_buy'], 1000.0)
        self.assertEqual((h1['first_price'], h1['last_price']), (20.0, 21.0))
        self.assertEqual(sum(hist.values()), 4)

    def test_no_threshold_means_no_large(self):
        hourly, _, _ = ag.parse_lines(io.StringIO(csv_text([(1.0, 1e9, T0, False)], header=False)), None)
        self.assertEqual(hourly[T0]['large_buy'], 0.0)

    def test_threshold_top_fraction(self):
        # 10,000 trades: 9,990 of notional ~1 and 10 of ~1e6 -> top 0.1% = 10 trades -> threshold near 1e6
        h = {ag.nbin(1.0): 9990, ag.nbin(1e6): 10}
        thr = ag.threshold_from_hists([h])
        self.assertTrue(1e6 / 1.03 < thr <= 1e6)
        self.assertIsNone(ag.threshold_from_hists([]))


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'agg'

    def tearDown(self):
        self.tmp.cleanup()

    def blobs(self, sym, days_):
        out = {}
        for d in days_:
            out[cm.daily_url(sym, d)] = make_zip(csv_text([(1.0, 5.0, T0, False)]))
        return out

    def test_stream_delete_checkpoint_resume(self):
        ds = [date(2023, 12, 1), date(2023, 12, 2)]
        sess = FakeSession(self.blobs('AUSDT', ds))
        with mock.patch.object(cm, 'free_bytes', return_value=100 * 10 ** 9):
            col = ag.Collector(root=self.root, sess=sess, log=lambda m: None)
            stop = col.run([dict(symbol='AUSDT', first_day='2023-12-01', last_day='2023-12-03')])
            self.assertIsNone(stop)
            self.assertEqual(list(col.tmp.iterdir()), [])                 # raw files deleted
            led = [json.loads(x) for x in (self.root / 'ledger.jsonl').read_text().splitlines()]
            self.assertEqual([r['status'] for r in led], ['OK', 'OK', 'MISSING'])
            self.assertTrue(all(r['checksum_ok'] for r in led if r['status'] == 'OK'))
            n_calls = len(sess.calls)
            col2 = ag.Collector(root=self.root, sess=sess, log=lambda m: None)   # resume: nothing redone
            col2.run([dict(symbol='AUSDT', first_day='2023-12-01', last_day='2023-12-03')])
            self.assertEqual(len(sess.calls), n_calls)
            self.assertEqual(col2.state['bytes_transferred'], col.state['bytes_transferred'])

    def test_disk_guard_stops_before_download(self):
        sess = FakeSession(self.blobs('AUSDT', [date(2023, 12, 1)]))
        with mock.patch.object(cm, 'free_bytes', return_value=cm.MIN_FREE_BYTES - 1):
            col = ag.Collector(root=self.root, sess=sess, log=lambda m: None)
            stop = col.run([dict(symbol='AUSDT', first_day='2023-12-01', last_day='2023-12-01')])
        self.assertIn('disk guard', stop)
        self.assertEqual(sess.calls, [])

    def test_transfer_cap(self):
        sess = FakeSession(self.blobs('AUSDT', [date(2023, 12, 1)]))
        with mock.patch.object(cm, 'free_bytes', return_value=100 * 10 ** 9):
            col = ag.Collector(root=self.root, sess=sess, log=lambda m: None)
            col.state['bytes_transferred'] = cm.MAX_TRANSFER_BYTES
            stop = col.run([dict(symbol='AUSDT', first_day='2023-12-01', last_day='2023-12-01')])
        self.assertIn('transfer cap', stop)
        self.assertEqual(sess.calls, [])

    def test_checksum_mismatch_refused_and_deleted(self):
        sess = FakeSession(self.blobs('AUSDT', [date(2023, 12, 1)]), tamper=True)
        with mock.patch.object(cm, 'free_bytes', return_value=100 * 10 ** 9):
            col = ag.Collector(root=self.root, sess=sess, log=lambda m: None)
            with self.assertRaises(ValueError):
                col.run([dict(symbol='AUSDT', first_day='2023-12-01', last_day='2023-12-01')])
            self.assertEqual(list(col.tmp.iterdir()), [])
            self.assertFalse((self.root / 'ledger.jsonl').exists())


class SizingTests(unittest.TestCase):
    def test_fit_and_project(self):
        a, b = pj.fit([dict(bytes=0, seconds=2.0), dict(bytes=10 ** 6, seconds=2.5), dict(bytes=2 * 10 ** 6, seconds=3.0)])
        self.assertAlmostEqual(a, 2.0)
        self.assertAlmostEqual(b, 0.5e-6)
        p = pj.project({'A': {'m': 10 ** 9}}, ['A'], ['m'], a, b, days_per_month=30)
        self.assertEqual(p['daily_files'], 30)
        self.assertAlmostEqual(p['minutes_daily_files'], (60 + 500) / 60, places=1)

    def test_universe_excludes_btc_eth(self):
        syms = [s for s, _ in cm.universe()]
        self.assertNotIn('BTCUSDT', syms)
        self.assertNotIn('ETHUSDT', syms)
        self.assertTrue(all(s.endswith('USDT') for s in syms))


if __name__ == '__main__':
    unittest.main()
