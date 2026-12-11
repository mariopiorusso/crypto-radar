import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts import public_history_download as dl


class Host:
    """Fake static host: url -> bytes; absent urls are 404."""

    def __init__(self, files):
        self.files, self.gets = files, []

    def head(self, url):
        return len(self.files[url]) if url in self.files else 'MISSING'

    def get(self, url):
        self.gets.append(url)
        if url not in self.files:
            import urllib.error
            raise urllib.error.HTTPError(url, 404, 'nf', None, None)
        return self.files[url]


def checksum(body, name):
    return f'{hashlib.sha256(body).hexdigest()}  {name}\n'.encode()


class DownloaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.out = self.root / 'data' / 'sample'
        self.url = dl.file_url('um_metrics', 'BTCUSDT', '2026-11-01')
        self.body = b'zipbytes'

    def tearDown(self):
        self.tmp.cleanup()

    def run_dl(self, host, max_bytes=1000, end='2026-11-01', **kw):
        return dl.run('um_metrics', ['BTCUSDT'], '2026-11-01', end, self.out, max_bytes, root=self.root,
                      head=host.head, getter=host.get, pause=0, **kw)

    def test_requires_size_cap(self):
        host = Host({self.url: self.body})
        for cap in (None, 0, -5):
            with self.assertRaises(dl.Refused):
                self.run_dl(host, max_bytes=cap)
        self.assertEqual(host.gets, [])

    def test_cli_without_cap_refuses_before_network(self):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = dl.main(['--dataset', 'um_metrics', '--symbols', 'BTCUSDT', '--start', '2026-11-01',
                          '--end', '2026-11-01', '--out-dir', 'data/never-created'])
        self.assertEqual(rc, 2)
        self.assertIn('--max-bytes is required', err.getvalue())

    def test_hard_ceiling(self):
        with self.assertRaises(dl.Refused):
            self.run_dl(Host({}), max_bytes=dl.HARD_CAP_BYTES + 1)

    def test_refuses_when_plan_exceeds_cap_and_downloads_nothing(self):
        host = Host({self.url: self.body, self.url + '.CHECKSUM': checksum(self.body, 'f')})
        with self.assertRaises(dl.Refused):
            self.run_dl(host, max_bytes=len(self.body) - 1)
        self.assertEqual(host.gets, [])
        self.assertFalse(self.out.exists())

    def test_cap_counts_previous_ledger_bytes(self):
        host = Host({self.url: self.body, self.url + '.CHECKSUM': checksum(self.body, 'f')})
        self.run_dl(host, max_bytes=len(self.body))
        with self.assertRaises(dl.Refused):
            self.run_dl(host, max_bytes=len(self.body))

    def test_out_dir_must_be_under_data(self):
        with self.assertRaises(dl.Refused):
            dl.run('um_metrics', ['BTCUSDT'], '2026-11-01', '2026-11-01', self.root / 'elsewhere', 100,
                   root=self.root, head=Host({}).head, getter=Host({}).get)

    def test_verified_download_and_missing_day_is_not_zero(self):
        host = Host({self.url: self.body, self.url + '.CHECKSUM': checksum(self.body, 'f')})
        res = self.run_dl(host, end='2026-11-02')
        status = {f['period']: f['status'] for f in res['files']}
        self.assertEqual(status, {'2026-11-01': 'VERIFIED', '2026-11-02': 'MISSING'})
        self.assertTrue((self.out / 'um_metrics' / 'BTCUSDT' / 'BTCUSDT-metrics-2026-11-01.zip').exists())
        ledger = [json.loads(x) for x in (self.out / 'ledger.jsonl').read_text().splitlines()]
        self.assertEqual(ledger[1]['status'], 'MISSING')
        self.assertNotIn('path', ledger[1])

    def test_checksum_mismatch_discards_file(self):
        host = Host({self.url: self.body, self.url + '.CHECKSUM': checksum(b'other', 'f')})
        res = self.run_dl(host)
        self.assertEqual(res['files'][0]['status'], 'CHECKSUM_MISMATCH')
        self.assertFalse((self.out / 'um_metrics').exists())
        self.assertEqual(dl.ledger_bytes(self.out), 0)

    def test_missing_checksum_on_binance_is_not_accepted(self):
        res = self.run_dl(Host({self.url: self.body}))
        self.assertEqual(res['files'][0]['status'], 'CHECKSUM_UNAVAILABLE')

    def test_unknown_size_refuses(self):
        host = Host({self.url: self.body})
        host.head = lambda url: None
        with self.assertRaises(dl.Refused):
            self.run_dl(host)

    def test_plan_only_downloads_nothing(self):
        host = Host({self.url: self.body})
        res = self.run_dl(host, plan_only=True)
        self.assertEqual(res['planned_bytes'], len(self.body))
        self.assertEqual(host.gets, [])

    def test_periods_and_urls(self):
        self.assertEqual(dl.periods('monthly', '2026-09-15', '2026-11-02'), ['2026-09', '2026-10', '2026-11'])
        with self.assertRaises(dl.Refused):
            dl.periods('daily', '2026-11-02', '2026-11-01')
        self.assertEqual(dl.file_url('okx_trades', 'BTC-USDT-SWAP', '2026-12-01'),
                         'https://static.okx.com/cdn/okex/traderecords/trades/daily/20261201/BTC-USDT-SWAP-trades-2026-12-01.zip')
        self.assertEqual(dl.file_url('bybit_trading', 'BTCUSDT', '2026-11-01'),
                         'https://public.bybit.com/trading/BTCUSDT/BTCUSDT2026-11-01.csv.gz')

    def test_today_is_refused(self):
        from datetime import date
        with self.assertRaises(dl.Refused):
            dl.periods('daily', '2026-01-01', date.today().isoformat())


if __name__ == '__main__':
    unittest.main()
