"""DEV-021: historical test of the frozen DEV-020 plan (features, statistics, guardrails)."""
import csv
import io
import json
import random
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from research.derivatives_prereg import dev_checks as dc
from research.derivatives_test import features as fx
from research.derivatives_test import fetch
from research.derivatives_test import run
from research.validation_bench import bench as vb
from scripts import public_history_download as dl

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / 'docs' / 'prereg' / 'dev-020-plan.json'


def write_zip(path, rows):
    buf = io.StringIO()
    csv.writer(buf, lineterminator='\n').writerows(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr(path.stem + '.csv', buf.getvalue())
    return path


T = fx.ts('2024-03-01T00:00:00Z')


class PlanBindingTests(unittest.TestCase):
    def test_plan_hash_is_the_recorded_one(self):
        plan, digest = run.verify_plan()
        self.assertEqual(digest, (ROOT / 'docs' / 'prereg' / 'dev-020-plan.sha256').read_text().split()[0])
        self.assertEqual(plan['id'], 'PR-DEV020-v1')

    def test_hypotheses_are_exactly_the_plan_family(self):
        plan = json.loads(PLAN.read_text(encoding='utf-8'))
        self.assertEqual(run.HYPS, plan['signals'])
        self.assertEqual(sorted(run.TESTED + list(run.NOT_TESTED)), sorted(plan['signals']))

    def test_fetch_jobs_cover_plan_windows_and_never_aggtrades(self):
        self.assertNotIn('um_aggTrades', [j[0] for j in fetch.JOBS])
        for _, start, end in fetch.JOBS:
            self.assertLessEqual(start, '2023-12-31')
            self.assertEqual(end, '2026-11-30')
        self.assertEqual(fetch.CAP_BYTES, 50_000_000_000)

    def test_klines_dataset_paths_match_plan(self):
        self.assertEqual(dl.file_url('um_klines_5m', 'BTCUSDT', '2025-07'),
                         'https://data.binance.vision/data/futures/um/monthly/klines/BTCUSDT/5m/BTCUSDT-5m-2025-07.zip')
        self.assertEqual(dl.file_url('um_klines_5m_daily', 'BTCUSDT', '2026-11-30'),
                         'https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/5m/BTCUSDT-5m-2026-11-30.zip')

    def test_non_ascii_symbol_is_percent_encoded(self):
        u = fetch.quote('https://data.binance.vision/data/x/币安USDT/a.zip')
        self.assertTrue(u.isascii())
        self.assertTrue(u.startswith('https://data.binance.vision/data/x/%E5'))


class FetchCapTests(unittest.TestCase):
    def test_cap_refuses_before_download(self):
        items = [dict(url='u1', size=30_000_000_000, status='PLANNED'),
                 dict(url='u2', size=25_000_000_000, status='PLANNED')]
        with self.assertRaises(dl.Refused):
            fetch.enforce_cap(items, 0)
        self.assertEqual(fetch.enforce_cap(items[:1], 10), 30_000_000_000)
        with self.assertRaises(dl.Refused):
            fetch.enforce_cap([dict(url='u3', size=None, status='PLANNED')], 0)

    def test_checksum_mismatch_is_not_stored(self):
        with tempfile.TemporaryDirectory() as d:
            item = dict(dataset='um_metrics', symbol='X', period='2025-01-01', url='https://h/x.zip', status='PLANNED')
            def fake(url, method='GET', timeout=0):
                return (200, {}, b'body') if not url.endswith('.CHECKSUM') else (200, {}, ('0' * 64 + ' x').encode())
            with mock.patch.object(fetch, '_open', fake):
                rec = fetch.fetch_one(item, Path(d))
            self.assertEqual(rec['status'], 'CHECKSUM_MISMATCH')
            self.assertFalse(any(Path(d).rglob('*.zip')))

    def test_daily_fallback_only_after_first_monthly_file(self):
        with tempfile.TemporaryDirectory() as d:
            led = Path(d) / 'um_klines_5m' / 'ledger.jsonl'
            led.parent.mkdir(parents=True)
            recs = [('2023-11', 'MISSING'), ('2023-12', 'VERIFIED'), ('2024-01', 'MISSING'), ('2026-11', 'MISSING')]
            led.write_text(''.join(json.dumps(dict(dataset='um_klines_5m', symbol='X', period=p, status=s,
                                                   url=f'u{p}')) + '\n' for p, s in recs))
            items = fetch.klines_daily_fallback(['X'], Path(d))
        periods = sorted({i['period'][:7] for i in items})
        self.assertEqual(periods, ['2024-01', '2026-11'])
        self.assertEqual(len(items), 31 + 30)


class FeatureTests(unittest.TestCase):
    def test_price_is_close_of_kline_opening_five_minutes_before(self):
        k = fx.Klines(run.N_SLOTS)
        k.add(T - 300, 10.0)
        k.add(T, 11.0)
        self.assertEqual(k.price(T), 10.0)       # known at T (closes T - 1 ms)
        self.assertEqual(k.price(T + 300), 11.0)
        self.assertIsNone(k.price(T - 300))

    def test_eligibility_needs_30_days_of_history_and_a_price(self):
        k = fx.Klines(run.N_SLOTS)
        k.add(T, 1.0)
        t = T + 30 * fx.DAY
        k.add(t - 300, 2.0)
        self.assertTrue(k.eligible(t))
        k2 = fx.Klines(run.N_SLOTS)
        k2.add(T + 300, 1.0)
        k2.add(t - 300, 2.0)
        self.assertFalse(k2.eligible(t))
        self.assertFalse(k.eligible(t + 300))     # no price at t + 300

    def test_series_starts_30_days_after_first_kline_and_uses_close_time(self):
        k = fx.Klines(run.N_SLOTS)
        for j in range(0, 31 * 288):
            k.add(T + j * 300, 1.0 + j)
        s = k.series(0, float('inf'))
        self.assertEqual(s[0], (T + 30 * fx.DAY + 300, 1.0 + 30 * 288))

    def test_load_klines_respects_max_ts_and_header(self):
        with tempfile.TemporaryDirectory() as d:
            p = write_zip(Path(d) / 'k.zip', [['open_time', 'open', 'high', 'low', 'close', 'volume'],
                                              [int(T * 1000), 1, 1, 1, 5, 1], [int((T + 300) * 1000), 1, 1, 1, 6, 1]])
            k = fx.load_klines([p], run.N_SLOTS, max_ts=T + 300)
            self.assertEqual(k.price(T + 300), 5.0)
            self.assertIsNone(k.price(T + 600))

    def test_metrics_keep_first_duplicate_and_hour_rows_only(self):
        with tempfile.TemporaryDirectory() as d:
            p = write_zip(Path(d) / 'm.zip', [
                ['create_time', 'symbol', 'sum_open_interest', 'sum_open_interest_value'],
                ['2024-03-01 00:55:00', 'X', '100', '1000'], ['2024-03-01 00:55:00', 'X', '999', '1'],
                ['2024-03-01 00:50:00', 'X', '5', '5'], ['2024-03-02 00:55:00', 'X', '', '1']])
            m = fx.load_metrics([p])
        self.assertEqual(m[T + 3300], (100.0, 1000.0))
        self.assertNotIn(T + 3000, m)
        self.assertIsNone(fx.metrics_values(m, T + 3600 + fx.DAY))   # empty cell -> undefined, not zero

    def test_h2_uses_plan_definition(self):
        m = {T - 300: (100.0, 1000.0), T + fx.DAY - 300: (111.0, 111.0 * 10.4)}
        v = fx.metrics_values(m, T + fx.DAY)
        self.assertAlmostEqual(v[0], 0.11)
        self.assertAlmostEqual(v[1], 0.04)
        self.assertTrue(fx.h2(v))
        self.assertFalse(fx.h2((0.11, 0.029)))

    def test_funding_matches_dev_checks(self):
        rnd = random.Random(1)
        rows = sorted((T + k * 4 * 3600 + rnd.randint(0, 30), rnd.choice([4.0, 8.0]), rnd.uniform(-1e-3, 1e-3))
                      for k in range(200))
        f = fx.Funding(rows)
        for t in range(int(T) - 3600, int(T) + 900 * 3600, 3600):
            self.assertEqual(f.f8(t), dc.funding_8h(rows, t))
        self.assertTrue(fx.h1(-0.0005))
        self.assertFalse(fx.h1(-0.00049))
        self.assertFalse(fx.h1(None))

    def test_top3_ties_by_coin_id(self):
        self.assertEqual(fx.top3({'b': 0.2, 'a': 0.2, 'c': 0.1, 'd': 0.3}), ['d', 'a', 'b'])

    def test_events_eligibility_cooldown_and_h4_window(self):
        n = run.N_SLOTS
        kl = {}
        for c in ('a', 'b', 'c', 'd', 'e'):
            k = fx.Klines(n)
            for j in range(0, 40 * 288):
                k.add(T + j * 300, 1.0 + (j if c == 'a' else 0) * 1e-3)
            kl[c] = k
        kl['late'] = fx.Klines(n)
        for j in range(20 * 288, 40 * 288):
            kl['late'].add(T + j * 300, 1.0)
        uni = [dict(coin_id=c, symbol=c.upper()) for c in kl]
        start = T + 34 * fx.DAY
        fund = {c: fx.Funding([(start - 1800 + k * 3600, 1.0, -0.001) for k in range(48)]) for c in kl}
        evs, diag = fx.build_events(uni, kl, fund, {}, start, start + 2 * fx.DAY, h4_end=start + fx.DAY)
        h1 = evs['H1_funding_neg_extreme']
        self.assertNotIn('late', {c for _, c in h1})                    # not yet 30 days listed
        self.assertEqual(sorted({c for _, c in h1}), ['a', 'b', 'c', 'd', 'e'])
        self.assertEqual(len(h1), 10)                                    # once per coin per 24 h
        h4 = evs['H4_top3_72h_gainer']
        self.assertTrue(all(t < start + fx.DAY for t, _ in h4))
        self.assertIn((start, 'a'), h4)
        self.assertEqual(evs['H2_oi_price_up'], [])                      # no metrics -> undefined -> false

    def test_btc_monthly_returns(self):
        k = fx.Klines(run.N_SLOTS)
        k.add(fx.ts('2025-07-31T23:55:00Z'), 100.0)
        k.add(fx.ts('2025-08-31T23:55:00Z'), 110.0)
        r = fx.btc_monthly_returns(k, ['2025-08', '2025-09'])
        self.assertAlmostEqual(r['2025-08'], 0.10)
        self.assertIsNone(r['2025-09'])


class StatisticsTests(unittest.TestCase):
    def rows(self, n=200, mu=0.002, seed=3):
        rnd = random.Random(seed)
        return [dict(day=f'2025-08-{1 + i % 28:02d}', tpsl=rnd.gauss(mu, 0.02), ctrl_tpsl=rnd.gauss(0, 0.01))
                for i in range(n)]

    def test_replicates_reproduce_the_bench_ci(self):
        rows = self.rows()
        p, ci = run.one_sided_p(rows, 1)
        lo, hi = vb.day_bootstrap(rows, run.edge, 2000, 7)
        self.assertEqual(ci, (lo, hi))

    def test_one_sided_p_formula(self):
        rows = self.rows()
        vals = run.boot_replicates(rows, run.edge)
        self.assertEqual(run.one_sided_p(rows, 1)[0], (1 + sum(v <= 0 for v in vals)) / 2001)
        self.assertEqual(run.one_sided_p(rows, -1)[0], (1 + sum(v >= 0 for v in vals)) / 2001)
        self.assertEqual(run.one_sided_p([], 1)[0], 1.0)

    def test_holm_step_down(self):
        h = run.holm({'a': 0.004, 'b': 0.006, 'c': 0.02, 'd': 0.001, 'e': 1.0})
        self.assertTrue(h['d']['significant'] and h['a']['significant'])   # 0.001 <= .005, 0.004 <= .00625
        self.assertTrue(h['b']['significant'])                             # 0.006 <= .008333
        self.assertFalse(h['c']['significant'])                            # 0.02 > .0125
        self.assertFalse(h['e']['significant'])
        h2 = run.holm({'a': 0.009, 'b': 0.001, 'c': 0.001, 'd': 1, 'e': 1})
        self.assertFalse(h2['a']['significant'])                           # 0.009 > 0.025/3
        self.assertAlmostEqual(h2['b']['threshold'], 0.005)

    def test_criteria_pass_and_fail(self):
        rows = self.rows(400, mu=0.02)
        for i, r in enumerate(rows):
            r['day'] = f'D{i % 80:03d}'
        p, ci = run.one_sided_p(rows, 1)
        rep = dict(trades=400, distinct_days=80, net_per_trade_pct={'base_0.5pct': 1.5},
                   edge_vs_random_pct=2.0, edge_vs_random_ci95=[1, 3],
                   portfolio=dict(strategy={'base_0.5pct': dict(sharpe=2.0, max_drawdown_pct=-5.0)},
                                  buy_and_hold={'base_0.5pct': dict(sharpe=1.0, max_drawdown_pct=-20.0)},
                                  cash=dict(sharpe=None)))
        c = run.criteria('H1', rep, rows, [rows[:200], rows[200:]],
                         dict(p=p, rank=1, threshold=0.005, significant=True, ci=ci), 1)
        self.assertTrue(all(v['holds'] for v in c.values() if v['applies']))
        rep['portfolio']['strategy']['base_0.5pct']['max_drawdown_pct'] = -25.0
        c = run.criteria('H1', rep, rows, [rows[:200], rows[200:]],
                         dict(p=p, rank=1, threshold=0.005, significant=True, ci=ci), 1)
        self.assertFalse(c['C6']['holds'])
        c4 = run.criteria('H4', rep, rows, [rows[:200], rows[200:]],
                          dict(p=p, rank=1, threshold=0.005, significant=False, ci=ci), -1)
        self.assertFalse(c4['C2']['holds'])
        self.assertFalse(c4['C1']['applies'] or c4['C6']['applies'])

    def test_test_run_refuses_a_second_run(self):
        with tempfile.TemporaryDirectory() as d:
            lock = Path(d) / 'TEST_RUN.lock'
            lock.write_text('{}')
            with mock.patch.object(run, 'LOCK', lock), mock.patch.object(run, 'load_all') as la:
                with self.assertRaises(SystemExit):
                    run.main(['test', '--out', str(Path(d) / 'x.json')])
                la.assert_not_called()

    def test_test_phase_end_to_end_on_synthetic_data(self):
        rnd = random.Random(5)
        coins = ['bitcoin', 'aa', 'bb', 'cc', 'dd']
        kl, fund, mets = {}, {}, {}
        start = fx.ts('2025-05-01T00:00:00Z')
        end = fx.ts('2026-12-01T00:00:00Z')
        for c in coins:
            k = fx.Klines(run.N_SLOTS)
            p = 100.0
            t = start
            while t < end:
                p *= 1 + rnd.gauss(0.00002, 0.003)
                k.add(t, p)
                t += 300
            kl[c] = k
            fund[c] = fx.Funding([(fx.ts('2025-07-01T00:00:00Z') + j * 8 * 3600 + 1, 8.0,
                                   -0.001 if rnd.random() < 0.3 else 0.0001) for j in range(3 * 520)])
            mets[c] = {}
        uni = [dict(coin_id=c, symbol=c.upper() + 'USDT') for c in coins]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'r.json'
            with mock.patch.object(run, 'LOCK', Path(d) / 'TEST_RUN.lock'), \
                    mock.patch.object(run, 'OUTDIR', Path(d)), \
                    mock.patch.object(run.dc, 'load_universe', return_value=uni), \
                    mock.patch.object(run, 'load_all', return_value=(kl, fund, mets, {})):
                self.assertEqual(run.main(['test', '--out', str(out)]), 0)
                with self.assertRaises(SystemExit):
                    run.main(['test', '--out', str(out)])
            res = json.loads(out.read_text())
        self.assertEqual(set(res['results']), set(run.HYPS))
        self.assertEqual(res['results']['H3_large_taker_buy']['verdict'], 'NOT_TESTED')
        self.assertEqual(res['results']['H3_large_taker_buy']['holm']['p'], 1.0)
        for h in run.TESTED:
            self.assertIn(res['results'][h]['verdict'], ('PASS', 'FAIL', 'INCONCLUSIVE_REGIME'))
        self.assertEqual(res['preregistration']['sha256'], run.PLAN_SHA256)
        self.assertGreater(res['events']['H1_funding_neg_extreme']['events'], 100)

    def test_wrong_plan_hash_refuses(self):
        with mock.patch.object(run, 'PLAN_SHA256', '0' * 64):
            with self.assertRaises(SystemExit):
                run.verify_plan()


if __name__ == '__main__':
    unittest.main()
