import unittest

from scripts import derivatives_coverage as dc


def uni(cid, sym, last='1'):
    return {'coin_id': cid, 'symbol': sym, 'name': cid, 'in_last_scan': last, 'stablecoin': 0,
            'first_ts': '2026-09-15T00:00:00+00:00', 'last_ts': '2026-11-23T00:00:00+00:00'}


class CoverageTests(unittest.TestCase):
    def test_maps_by_coin_id_not_ticker(self):
        tickers = [{'symbol': 'STXUSDT', 'base': 'STX', 'target': 'USDT', 'coin_id': 'blockstack', 'contract_type': 'perpetual'},
                   {'symbol': 'UUSDT', 'base': 'U', 'target': 'USDT', 'coin_id': 'some-other-u', 'contract_type': 'perpetual'}]
        self.assertEqual(dc.map_coin('blockstack', 'stx', 'binance_um', tickers)[:2], ('MAPPED', 'STXUSDT'))
        status, sym, note = dc.map_coin('united-stables', 'u', 'binance_um', tickers)
        self.assertEqual((status, sym), ('AMBIGUOUS', ''))
        self.assertIn('some-other-u', note)
        self.assertEqual(dc.map_coin('absent', 'zzz', 'binance_um', tickers), ('MISSING', '', ''))

    def test_multiplier_contract_and_collision_are_flagged(self):
        tickers = [{'symbol': '1000PEPEUSDT', 'base': '1000PEPE', 'target': 'USDT', 'coin_id': 'pepe', 'contract_type': 'perpetual'}]
        status, sym, note = dc.map_coin('pepe', 'pepe', 'binance_um', tickers)
        self.assertEqual((status, sym), ('MAPPED', '1000PEPEUSDT'))
        self.assertIn('differs', note)
        tickers.append({'symbol': 'PEPEUSDT', 'base': 'PEPE', 'target': 'USDT', 'coin_id': 'pepe-clone', 'contract_type': 'perpetual'})
        self.assertEqual(dc.map_coin('pepe', 'pepe', 'binance_um', tickers)[0], 'AMBIGUOUS')

    def test_multiplier_contract_under_other_or_no_coin_id_is_ambiguous(self):
        tickers = [{'symbol': '1000SHIBUSDT', 'base': '1000SHIB', 'target': 'USDT', 'coin_id': '1000shib', 'contract_type': 'perpetual'},
                   {'symbol': '1MBABYDOGEUSDT', 'base': '1MBABYDOGE', 'target': 'USDT', 'coin_id': None, 'contract_type': 'perpetual'}]
        status, sym, note = dc.map_coin('shiba-inu', 'shib', 'binance_um', tickers)
        self.assertEqual((status, sym), ('AMBIGUOUS', ''))
        self.assertIn('1000SHIBUSDT', note)
        self.assertEqual(dc.map_coin('baby-doge-coin', 'babydoge', 'binance_um', tickers)[0], 'AMBIGUOUS')
        self.assertEqual(dc.normalize_base('SHIB1000'), 'SHIB')
        self.assertEqual(dc.normalize_base('1INCH'), '1INCH')

    def test_expired_and_quarterly_contracts_ignored(self):
        tickers = [{'symbol': 'BTCUSDT_261225', 'base': 'BTC', 'target': 'USDT', 'coin_id': 'bitcoin', 'contract_type': 'futures'}]
        self.assertEqual(dc.map_coin('bitcoin', 'btc', 'binance_um', tickers)[0], 'MISSING')

    def test_spot_prefers_usdt_and_okx_format(self):
        tickers = [{'base': 'ETH', 'target': 'BTC', 'coin_id': 'ethereum'}, {'base': 'ETH', 'target': 'USDT', 'coin_id': 'ethereum'}]
        self.assertEqual(dc.map_coin('ethereum', 'eth', 'binance_spot', tickers)[1], 'ETHUSDT')
        self.assertEqual(dc.map_coin('ethereum', 'eth', 'okx_spot', tickers)[1], 'ETH-USDT')

    def test_file_dates_and_missing_days_unknown_not_zero(self):
        keys = ['p/BTCUSDT-metrics-2026-11-01.zip', 'p/BTCUSDT-metrics-2026-11-01.zip.CHECKSUM', 'p/BTCUSDT-metrics-2026-11-03.zip']
        dates = dc.file_dates(keys, 'BTCUSDT')
        self.assertEqual(dates, ['2026-11-01', '2026-11-03'])
        self.assertEqual(dc.missing_days(dates, '2026-11-01', '2026-11-03'), 1)
        self.assertEqual(dc.file_dates(['m/BTCUSDT-fundingRate-2026-11.zip'], 'BTCUSDT'), ['2026-11'])

    def test_build_rows_classification(self):
        cw = {'binance_um': [{'symbol': 'STXUSDT', 'base': 'STX', 'target': 'USDT', 'coin_id': 'blockstack', 'contract_type': 'perpetual'}],
              'bybit_linear': [{'symbol': 'MNTUSDT', 'base': 'MNT', 'target': 'USDT', 'coin_id': 'mantle', 'contract_type': 'perpetual'}],
              'binance_spot': [{'base': 'XYZ', 'target': 'USDT', 'coin_id': 'xyz'}]}
        idx = {'um_metrics': {'STXUSDT': ['2026-09-15', '2026-09-17']}}
        rows = dc.build_rows([uni('blockstack', 'stx'), uni('mantle', 'mnt'), uni('xyz', 'xyz'), uni('none', 'nn')],
                             cw, idx, {'trading': ['MNTUSDT']}, ('2026-09-15', '2026-09-17'), ['NNUSDT', 'STXUSDT'])
        by = {r['coin_id']: r for r in rows}
        self.assertEqual(by['blockstack']['coverage_class'], 'BINANCE_UM_HISTORY')
        self.assertEqual(by['blockstack']['um_metrics_missing_days_in_window'], 1)
        self.assertEqual(by['mantle']['coverage_class'], 'ALT_VENUE_PERP_ONLY')
        self.assertEqual(by['mantle']['bybit_trading_file_dir'], 1)
        self.assertEqual(by['xyz']['coverage_class'], 'SPOT_ONLY')
        self.assertEqual(by['none']['coverage_class'], 'NO_VENUE')
        self.assertEqual(by['none']['um_metrics_missing_days_in_window'], '')
        self.assertEqual(by['none']['binance_um_ticker_only_folder'], 'NNUSDT')
        self.assertEqual(by['blockstack']['binance_um_ticker_only_folder'], '')
        self.assertEqual(dc.summarize(rows)['class_NO_VENUE'], 1)


if __name__ == '__main__':
    unittest.main()
