"""DEV-022 tests: plan hash and constants, parsers, as-of signals, portfolio maths and criteria (synthetic data)."""
import hashlib
import io
import json
import math
import unittest
import zipfile
from pathlib import Path

from research.derivatives_ranks import portfolio as pf
from research.derivatives_ranks import run
from research.derivatives_ranks import signals as sg

ROOT = Path(__file__).resolve().parents[1]
PLAN = json.loads((ROOT / 'docs' / 'prereg' / 'dev-022-plan.json').read_text(encoding='utf-8'))
T = sg.ts('2025-03-03T00:00:00Z')   # a Monday


class PlanTests(unittest.TestCase):
    def test_hash_matches_recorded(self):
        digest = hashlib.sha256((ROOT / 'docs' / 'prereg' / 'dev-022-plan.json').read_bytes()).hexdigest()
        rec = (ROOT / 'docs' / 'prereg' / 'dev-022-plan.sha256').read_text().split()[0]
        self.assertEqual(digest, rec)
        self.assertEqual(digest, run.PLAN_SHA256)

    def test_constants_equal_plan(self):
        s = PLAN['signals']
        self.assertEqual(list(s), sg.SIGNALS)
        for k in sg.SIGNALS:
            self.assertEqual(sg.HIGH_IS_GOOD[k], s[k]['rank_key'] == 'descending')
        self.assertEqual(s['S1_funding7']['min_obs'], sg.S1_MIN_OBS)
        self.assertEqual(s['S2_taker7']['min_obs'], sg.S2_MIN_OBS)
        self.assertEqual(PLAN['universe']['min_eligible'], pf.MIN_ELIGIBLE)
        self.assertEqual(PLAN['costs']['base_round_trip'], pf.BASE_RT)
        self.assertEqual(sorted(PLAN['costs']['sensitivities_round_trip'] + [pf.BASE_RT]), pf.COSTS)
        self.assertIn('block length 4 weeks, 2000 replicates', PLAN['statistics']['ci'])
        self.assertIn('seed=7', PLAN['statistics']['ci'])
        self.assertEqual((pf.BLOCK, pf.REPS, pf.SEED, pf.M, pf.HOLM_ALPHA), (4, 2000, 7, 4, 0.05))

    def test_period_weeks(self):
        p = PLAN['periods']
        self.assertEqual(len(sg.mondays(p['test']['first_rebalance'], p['test']['last_rebalance'])), 73)
        self.assertEqual(len(sg.mondays(p['forward_holdout']['first_rebalance'],
                                        p['forward_holdout']['last_rebalance'])), 12)
        dev = sg.mondays(p['development']['first_rebalance'], p['development']['last_rebalance'])
        self.assertLessEqual(dev[-1] + sg.WEEK + 3600, sg.ts(p['development']['data_before']))
        times = sg.mondays(p['test']['first_rebalance'], p['test']['last_rebalance'])
        h = run.halves_ts(PLAN)
        self.assertEqual([sum(lo <= t <= hi for t in times) for lo, hi in h], [37, 36])

    def test_file_filter_excludes_test_files_in_dev(self):
        self.assertTrue(sg.period_before('2025-06', '2025-07-01T00:00:00Z'))
        self.assertFalse(sg.period_before('2025-07', '2025-07-01T00:00:00Z'))
        self.assertTrue(sg.period_before('2025-06-30', '2025-07-01T00:00:00Z'))
        self.assertFalse(sg.period_before('2025-07-01', '2025-07-01T00:00:00Z'))
        self.assertTrue(sg.period_before('2027-03', '2027-03-02T00:00:00Z'))


def kline_text(start, n, price=lambda i: 100.0):
    rows = []
    for i in range(n):
        o = int((start + i * 300) * 1000)
        p = price(i)
        rows.append(f'{o},{p},{p},{p},{p},1,{o + 299999},1,1,1,1,0')
    return '\n'.join(rows)


def metrics_text(start, n, oi=lambda i: 1000.0, ls=lambda i: 1.0, tk=lambda i: 1.0):
    from datetime import datetime, timezone
    rows = ['create_time,symbol,sum_open_interest,sum_open_interest_value,count_toptrader_long_short_ratio,'
            'sum_toptrader_long_short_ratio,count_long_short_ratio,sum_taker_long_short_vol_ratio']
    for i in range(n):
        t = datetime.fromtimestamp(start + i * 300, timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
        rows.append(f'{t},XUSDT,{oi(i)},1,1,{ls(i)},1,{tk(i)}')
    return '\n'.join(rows)


class ParserSignalTests(unittest.TestCase):
    def setUp(self):
        self.start = T - 40 * sg.DAY
        n = int((T + 8 * sg.DAY - self.start) // 300)
        idx_t = int((T - self.start) // 300)
        # price 100 until t - 7d, then 110 (P(t)/P(t-7d)-1 = 0.10); after t a jump to 1000 (must not leak)
        self.k = sg.parse_klines([kline_text(self.start, n, lambda i: 1000.0 if i >= idx_t else
                                             (110.0 if i >= idx_t - 2016 else 100.0))], float('inf'))
        self.mets = sg.parse_metrics([metrics_text(
            self.start, n, oi=lambda i: 1300.0 if i >= idx_t - 2017 else 1000.0,
            ls=lambda i: 9.0 if i >= idx_t else (1.5 if i >= idx_t - 2017 else 1.0),
            tk=lambda i: 50.0 if i >= idx_t - 1 else 2.0)], float('inf'))

    def test_price_points(self):
        self.assertEqual(sg.price_P(self.k, T), 110.0)       # kline closing at t, not the jump after t
        self.assertEqual(sg.price_E(self.k, T), 1000.0)      # first close after t
        self.assertEqual(sg.price_P(self.k, T - sg.WEEK), 100.0)

    def test_s3_s4_use_only_known_rows(self):
        # OI(t) = row at t-5m = 1300, OI(t-7d) = row at t-7d-5m = 1300? index idx_t-2017 is t-7d-5m -> 1300
        self.assertAlmostEqual(sg.s4(self.mets, T), 1.5 / 1.5 - 1)
        self.assertAlmostEqual(sg.s3(self.mets, self.k, T), (1300 / 1300 - 1) - 0.10)

    def test_s2_excludes_row_known_after_t(self):
        # row at t-5m (taker 50) is known at t and included; row at t (50) is not
        v = sg.s2(self.mets, T)
        self.assertAlmostEqual(v, (2015 * 2.0 + 50.0) / 2016)

    def test_max_ts_drops_late_rows(self):
        m = sg.parse_metrics([metrics_text(T - 600, 4)], T)
        self.assertEqual(sorted(m), [T - 600, T - 300])
        k = sg.parse_klines([kline_text(T - 600, 4)], T)
        self.assertIsNotNone(k.price(T))
        self.assertIsNone(k.price(T + 300))

    def test_missing_rows_undefined_and_fallback(self):
        m = {T - 3600: (5.0, 2.0, 1.0)}
        self.assertEqual(sg.metric_point(m, T, 0), 5.0)       # within 65 min
        self.assertIsNone(sg.metric_point({T - 3900 - 300: (5.0, 2.0, 1.0)}, T, 0))
        self.assertIsNone(sg.metric_point({T - 300: (float('nan'), 2.0, 1.0)}, T, 0))
        self.assertIsNone(sg.s2({T - 300: (1, 1, 1.0)}, T))   # too few rows

    def test_s1_funding(self):
        rows = sg.parse_funding(['calc_time,funding_interval_hours,last_funding_rate\n' + '\n'.join(
            f'{int((T - sg.WEEK + i * 4 * 3600) * 1000)},4,0.0001' for i in range(43))], float('inf'))
        f = sg.FundingIndex(rows)
        # rows at t-7d .. t-4h (42 rows) in window; the row at exactly t excluded; F8 = 0.0002
        self.assertAlmostEqual(sg.s1(f, T), 0.0002)
        self.assertIsNone(sg.s1(sg.FundingIndex(rows[:5]), T))

    def test_read_verified_rejects_bad_hash(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w') as z:
                z.writestr('a.csv', 'x')
            (Path(d) / 'a.zip').write_bytes(buf.getvalue())
            rec = dict(dataset='um_metrics', symbol='X', period='2025-01-01', path='a.zip', sha256='0' * 64)
            with self.assertRaises(sg.HashMismatch):
                sg.read_verified(d, rec, [])
            rec['sha256'] = hashlib.sha256(buf.getvalue()).hexdigest()
            used = []
            self.assertEqual(sg.read_verified(d, rec, used), 'x')
            self.assertEqual(len(used), 1)


def rec(t, sig, e=100.0, x=110.0, aged=True):
    return dict(t=t, aged=aged, P=e, E=e, X=x, X_fallback=False, S1_funding7=sig, S2_taker7=sig,
                S3_oi_minus_price7=sig, S4_toptrader_ls7=sig)


class PortfolioTests(unittest.TestCase):
    def test_top_quintile_ties_and_direction(self):
        v = {'b': 1.0, 'a': 1.0, 'c': 0.5, 'd': 0.1, 'e': 0.2, 'f': 0.3}
        self.assertEqual(pf.top_quintile(v, True), ['a', 'b'])      # ceil(6/5) = 2, tie by coin_id
        self.assertEqual(pf.top_quintile(v, False), ['d', 'e'])

    def test_simulate_costs(self):
        weeks = [dict(t=0, selected=['a', 'b'], ret={'a': 0.10, 'b': -0.10}),
                 dict(t=1, selected=['a', 'b'], ret={'a': 0.0, 'b': 0.0})]
        out = pf.simulate(weeks, 0.01)
        self.assertAlmostEqual(out[0]['turnover'], 1.0)
        self.assertAlmostEqual(out[0]['net'], (1 + 0.0) * (1 - 0.005) - 1)
        # drift: a 0.55, b 0.45 -> back to 0.5/0.5: turnover 0.1; last week also liquidates
        self.assertAlmostEqual(out[1]['turnover'], 0.1)
        self.assertAlmostEqual(out[1]['net'], (1 - 0.1 * 0.005) * (1 - 0.005) - 1)

    def test_cash_week_liquidates(self):
        weeks = [dict(t=0, selected=['a'], ret={'a': 0.0}), dict(t=1, selected=None, ret={}),
                 dict(t=2, selected=['a'], ret={'a': 0.0})]
        out = pf.simulate(weeks, 0.01)
        self.assertEqual([w['turnover'] for w in out], [1.0, 1.0, 1.0])
        self.assertAlmostEqual(out[1]['net'], -0.005)

    def test_weekly_selection_and_min_eligible(self):
        times = [0, 1]
        recs = {f'c{i:02d}': [rec(0, i), rec(1, i, aged=(i < 5))] for i in range(12)}
        top = pf.weekly_selections(recs, times, 'S2_taker7')
        self.assertEqual(top[0]['selected'], ['c11', 'c10', 'c09'])   # ceil(12/5) = 3, high is good
        self.assertIsNone(top[1]['selected'])                         # only 5 eligible -> cash
        low = pf.weekly_selections(recs, times, 'S1_funding7')
        self.assertEqual(low[0]['selected'], ['c00', 'c01', 'c02'])
        uni = pf.weekly_selections(recs, times, None)
        self.assertEqual(len(uni[0]['selected']), 12)

    def test_bootstrap_deterministic_and_p(self):
        x = [0.01] * 20
        ci, p = pf.ci_and_p(x)
        self.assertAlmostEqual(ci[0], 0.01)
        self.assertAlmostEqual(p, 1 / 2001)
        ci2, p2 = pf.ci_and_p([-0.01] * 20)
        self.assertAlmostEqual(p2, 1.0)
        self.assertEqual(pf.block_boot_means([1, 2, 3, 4, 5], 10), pf.block_boot_means([1, 2, 3, 4, 5], 10))

    def test_holm(self):
        adj = pf.holm_adjusted({'a': 0.01, 'b': 0.04, 'c': 0.03, 'd': 0.5})
        self.assertAlmostEqual(adj['a'], 0.04)
        self.assertAlmostEqual(adj['c'], 0.09)
        self.assertAlmostEqual(adj['b'], 0.09)
        self.assertAlmostEqual(adj['d'], 0.5)

    def test_sharpe_dd(self):
        self.assertAlmostEqual(pf.max_drawdown([0.1, -0.5, 0.2]), -0.5)
        self.assertIsNone(pf.sharpe([0.01, 0.01]))
        self.assertTrue(pf.sharpe([0.01, 0.02, 0.03]) > 0)

    def test_criteria_and_verdicts(self):
        good = {'by_cost': {'0.5%': dict(mean_weekly_spread=0.01, spread_ci95=[0.001, 0.02], halves=[0.01, 0.02],
                                         top_sharpe=1.0, universe_sharpe=0.5, btc_sharpe=0.2,
                                         top_max_dd=-0.2, universe_max_dd=-0.3)}}
        c, h, f = pf.criteria(good, 0.01)
        self.assertEqual((h, f, c['C6']), ('PASS', 'PASS_HISTORY_HOLDOUT_PENDING', 'PENDING'))
        self.assertEqual(pf.criteria(good, 0.01, holdout_spread=-0.001)[2], 'FAIL')
        self.assertEqual(pf.criteria(good, 0.01, holdout_spread=0.001)[2], 'PASS')
        self.assertEqual(pf.criteria(good, 0.05)[1], 'FAIL')
        bad = json.loads(json.dumps(good))
        bad['by_cost']['0.5%']['top_max_dd'] = -0.4
        self.assertEqual(pf.criteria(bad, 0.01)[1], 'FAIL')

    def test_evaluate_signal_runs(self):
        times = [T + i * sg.WEEK for i in range(6)]
        recs = {f'c{i:02d}': [rec(t, i, x=100 * (1 + 0.01 * (i - 5))) for t in times] for i in range(11)}
        recs['bitcoin'] = [rec(t, 0) for t in times]
        res, wk = pf.evaluate_signal(recs, recs['bitcoin'], times, 'S2_taker7',
                                     [(times[0], times[2]), (times[3], times[5])])
        b = res['by_cost']['0.5%']
        self.assertGreater(b['mean_weekly_spread'], 0)
        self.assertEqual(len(wk), 6)
        self.assertEqual(b['halves_weeks'], [3, 3])


if __name__ == '__main__':
    unittest.main()
