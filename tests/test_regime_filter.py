"""DEV-023: market regime filter (features, timing, state machine, costs, statistics, guards)."""
import datetime as dt
import hashlib
import statistics
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from research.regime_filter import core
from research.regime_filter import run

ROOT = Path(__file__).resolve().parents[1]
D = dt.date
DAY = core.DAY


class PlanTests(unittest.TestCase):
    def test_plan_hash_is_the_recorded_one(self):
        plan, digest = run.verify_plan()
        recorded = (ROOT / 'docs' / 'prereg' / 'dev-023-plan.sha256').read_text().split()[0]
        self.assertEqual(digest, recorded)
        self.assertEqual(digest, hashlib.sha256((ROOT / 'docs/prereg/dev-023-plan.json').read_bytes()).hexdigest())
        self.assertEqual(plan['id'], 'PR-DEV023-v1')
        self.assertEqual(plan['returns_and_costs']['costs'], {'primary': 0.002, 'secondary': 0.005})

    def test_periods_match_plan(self):
        plan, _ = run.verify_plan()
        p = plan['periods']
        self.assertEqual(run.PERIODS['development'], (D(2019, 1, 1), D(2022, 12, 31)))
        self.assertEqual(run.PERIODS['test'][0].isoformat(), p['test']['from'])
        self.assertEqual(run.PERIODS['test'][1].isoformat(), p['test']['to_inclusive'])
        self.assertEqual({k: [a.isoformat(), b.isoformat()] for k, (a, b) in run.TEST_YEARS.items()},
                         p['test']['years'])


class FeatureTimingTests(unittest.TestCase):
    def test_g30_uses_only_days_before_d(self):
        d = D(2021, 5, 1)
        stable = {d - DAY: 110.0, d - 31 * DAY: 100.0, d: 1.0}
        self.assertAlmostEqual(core.g30(stable, d), 0.10)
        stable[d] = 10**9  # same-day value must not matter
        self.assertAlmostEqual(core.g30(stable, d), 0.10)
        self.assertIsNone(core.g30({d - DAY: 1.0}, d))

    def test_m7_window_is_half_open_and_needs_18_events(self):
        d = D(2021, 5, 8)
        end = core._ts(d)
        ev = [(end - 7 * 86400 + 8 * 3600 * k, 0.001) for k in range(21)]
        self.assertAlmostEqual(core.m7(ev, d), 0.001)
        ev2 = ev + [(end, 1.0)]  # event at exactly D 00:00 excluded
        self.assertAlmostEqual(core.m7(ev2, d, core.funding_window_index(ev2)), 0.001)
        self.assertIsNone(core.m7(ev[:17], d))

    def test_percentile_matches_numpy_linear(self):
        vals = [3.0, 1.0, 4.0, 1.5, 9.0, 2.6, 5.0, 3.5]
        expect = statistics.quantiles(vals, n=10, method='inclusive')[8]
        self.assertAlmostEqual(core.percentile_linear(vals, 0.9), expect)

    def test_q90_needs_330_values_and_excludes_d(self):
        d = D(2022, 1, 1)
        vals = {d - j * DAY: float(j) for j in range(1, 366)}
        vals[d] = 10**6
        q = core.q90(vals.get, d)
        self.assertAlmostEqual(q, core.percentile_linear([float(j) for j in range(1, 366)], 0.9))
        few = {d - j * DAY: 1.0 for j in range(1, 330)}
        self.assertIsNone(core.q90(few.get, d))

    def test_fg7_uses_previous_seven_days(self):
        d = D(2021, 1, 10)
        fng = {d - j * DAY: 90 for j in range(1, 8)}
        fng[d] = 0
        self.assertEqual(core.fg7(fng, d), 90)
        self.assertEqual(core.raw_r3(fng)(d), core.OFF)
        fng = {d - j * DAY: 80 for j in range(1, 8)}
        self.assertEqual(core.raw_r3(fng)(d), core.ON)  # > 80 strictly
        self.assertIsNone(core.raw_r3({d - DAY: 90})(d))

    def test_r2_off_when_funding_in_top_decile(self):
        start = D(2020, 1, 1)
        ev = []
        t0 = core._ts(start)
        for k in range(3 * 420):
            t = t0 + k * 8 * 3600
            day = (t - t0) // 86400
            ev.append((t, 0.01 if day >= 410 else 0.0001 * (1 + (day % 5))))
        f = core.raw_r2(ev)
        self.assertIsNone(f(start + 300 * DAY))  # not enough history
        self.assertEqual(f(start + 405 * DAY), core.ON)
        self.assertEqual(f(start + 412 * DAY), core.OFF)


class StateMachineTests(unittest.TestCase):
    def test_minimum_stay_and_undefined(self):
        s = D(2020, 1, 1)
        raw = {s + k * DAY: core.OFF for k in range(3, 20)}
        st = core.run_states(lambda d: raw.get(d), s, s + 30 * DAY)
        self.assertEqual(st[s + 6 * DAY], core.ON)   # first switch not before 7 days after start
        self.assertEqual(st[s + 7 * DAY], core.OFF)
        self.assertEqual(st[s + 13 * DAY], core.OFF)
        self.assertEqual(st[s + 25 * DAY], core.OFF)  # undefined raw keeps state

    def test_switch_back_needs_7_days(self):
        s = D(2020, 1, 1)
        seq = {s + 7 * DAY: core.OFF, s + 8 * DAY: core.ON}
        st = core.run_states(lambda d: seq.get(d, core.ON if d > s + 8 * DAY else None), s, s + 20 * DAY)
        self.assertEqual(st[s + 13 * DAY], core.OFF)
        self.assertEqual(st[s + 14 * DAY], core.ON)

    def test_causal_path(self):
        s = D(2020, 1, 1)
        raw1 = lambda d: core.OFF if d >= s + 10 * DAY else core.ON
        raw2 = lambda d: core.OFF if d >= s + 10 * DAY else (core.ON if d < s + 20 * DAY else core.OFF)
        a = core.run_states(raw1, s, s + 19 * DAY)
        b = core.run_states(raw2, s, s + 40 * DAY)
        self.assertEqual(a, {d: b[d] for d in a})


class ReturnsCostMetricTests(unittest.TestCase):
    def test_costs_on_entry_and_switch(self):
        s = D(2020, 1, 1)
        days = [s + k * DAY for k in range(4)]
        r = dict(zip(days, [0.1, 0.1, 0.1, 0.1]))
        st = dict(zip(days, [core.ON, core.ON, core.OFF, core.ON]))
        x = core.strategy_returns(st, r, days[0], days[-1], 0.01)
        self.assertAlmostEqual(x[0], 1.1 * 0.99 - 1)
        self.assertAlmostEqual(x[1], 0.1)
        self.assertAlmostEqual(x[2], -0.01)
        self.assertAlmostEqual(x[3], 1.1 * 0.99 - 1)
        st0 = dict(zip(days, [core.OFF] * 4))
        self.assertEqual(core.strategy_returns(st0, r, days[0], days[-1], 0.01), [0.0] * 4)
        b = core.bh_returns(r, days[0], days[-1], 0.01)
        self.assertAlmostEqual(core.net_return(b), 1.1 ** 4 * 0.99 - 1)
        self.assertEqual(core.switches(st, days[0], days[-1]), 2)

    def test_btc_return_is_close_to_close(self):
        c = {D(2020, 1, 1): 100.0, D(2020, 1, 2): 110.0}
        self.assertAlmostEqual(core.btc_returns(c, D(2020, 1, 2), D(2020, 1, 2))[D(2020, 1, 2)], 0.1)
        with self.assertRaises(ValueError):
            core.btc_returns(c, D(2020, 1, 1), D(2020, 1, 2))

    def test_max_drawdown_counts_first_day(self):
        self.assertAlmostEqual(core.max_drawdown([-0.5, 1.0, -0.25]), -0.5)
        self.assertAlmostEqual(core.max_drawdown([0.1, 0.1]), 0.0)

    def test_sharpe(self):
        self.assertEqual(core.sharpe([0.01, 0.01]), 0.0)
        x = [0.01, -0.005, 0.02]
        self.assertAlmostEqual(core.sharpe(x), statistics.fmean(x) / statistics.stdev(x) * 365 ** 0.5)


class StatisticsVerdictTests(unittest.TestCase):
    def test_holm(self):
        adj = core.holm({'a': 0.01, 'b': 0.04, 'c': 0.03})
        self.assertAlmostEqual(adj['a'], 0.03)
        self.assertAlmostEqual(adj['c'], 0.06)
        self.assertAlmostEqual(adj['b'], 0.06)

    def test_bootstrap_p_direction_and_determinism(self):
        import random
        rng = random.Random(1)
        bh = [rng.gauss(0, 0.03) for _ in range(400)]
        good = [x if x > -0.02 else 0.0 for x in bh]
        p1 = core.bootstrap_p(good, bh, b=200)
        self.assertEqual(p1, core.bootstrap_p(good, bh, b=200))
        self.assertLess(p1, 0.5)
        self.assertGreater(core.bootstrap_p(bh, good, b=200), 0.5)

    def test_return_condition(self):
        self.assertTrue(core.return_ok(0.7, 1.0))
        self.assertFalse(core.return_ok(0.69, 1.0))
        self.assertTrue(core.return_ok(-0.2, -0.3))
        self.assertFalse(core.return_ok(-0.3, -0.3))

    def test_criteria(self):
        s = {'sharpe': 1.2, 'max_drawdown': -0.30, 'net_return': 0.8}
        b = {'sharpe': 1.0, 'max_drawdown': -0.50, 'net_return': 1.0}
        good = ({'sharpe': 1.0, 'max_drawdown': -0.1, 'net_return': 0.5},
                {'sharpe': 0.5, 'max_drawdown': -0.2, 'net_return': 0.5})
        years = {'2023': good, '2024': good, '2025': good,
                 '2026': ({'sharpe': 0.1, 'max_drawdown': -0.1, 'net_return': -0.05},
                          {'sharpe': 0.2, 'max_drawdown': -0.2, 'net_return': -0.1})}
        c = core.criteria(s, b, years, 0.01)
        self.assertEqual(c['history_verdict'], 'PASS')
        self.assertEqual(c['years_sharpe_better'], 3)
        self.assertEqual(core.criteria(s, b, years, 0.06)['history_verdict'], 'FAIL')
        s2 = dict(s, max_drawdown=-0.38)  # only 24% shallower
        self.assertFalse(core.criteria(s2, b, years, 0.01)['C2_drawdown'])


class LoaderGuardTests(unittest.TestCase):
    def test_timestamp_units(self):
        self.assertEqual(run._norm_seconds(1704067200000), 1704067200)
        self.assertEqual(run._norm_seconds(1735689600000000), 1735689600)

    def test_truncate_drops_later_data(self):
        inp = {'close': {D(2022, 12, 31): 1.0, D(2023, 1, 1): 2.0},
               'funding': [(core._ts(D(2022, 12, 31)) + 16 * 3600, 0.1), (core._ts(D(2023, 1, 1)), 0.2)],
               'fng': {D(2023, 1, 1): 5}, 'stable': {D(2023, 1, 2): 5.0}}
        t = run.truncate(inp, D(2022, 12, 31))
        self.assertEqual(list(t['close']), [D(2022, 12, 31)])
        self.assertEqual(len(t['funding']), 1)
        self.assertEqual(t['fng'], {})
        self.assertEqual(t['stable'], {})

    def test_test_period_refuses_rerun(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'results'
            out.mkdir()
            (out / 'test.lock').write_text('x')
            with mock.patch.object(run, 'OUT', out), \
                 mock.patch.object(run, 'load_btc_close', return_value={}), \
                 mock.patch.object(run, 'load_funding', return_value=[]), \
                 mock.patch.object(run, 'load_fng', return_value={}), \
                 mock.patch.object(run, 'load_stable', return_value={}), \
                 mock.patch.object(run, 'evaluate_rule') as ev:
                with self.assertRaises(SystemExit):
                    run.main(['--period', 'test'])
                ev.assert_not_called()

    def test_end_to_end_synthetic_test_run_then_refuses_rerun(self):
        import math
        import random
        rng = random.Random(7)
        s, e = run.SIM_START - 400 * DAY, D(2021, 3, 31)
        days = list(core.daterange(s, e))
        close, p = {}, 100.0
        for d in days:
            p *= 1 + rng.gauss(0.001, 0.03)
            close[d] = p
        fng = {d: int(50 + 45 * math.sin(i / 40)) for i, d in enumerate(days)}
        stable = {d: 1e9 * (1 + 0.2 * math.sin(i / 60)) for i, d in enumerate(days)}
        t0 = core._ts(s)
        funding = [(t0 + k * 8 * 3600, 0.0001 * (1 + math.sin(k / 50))) for k in range(3 * len(days))]
        periods = dict(run.PERIODS, test=(D(2019, 1, 1), D(2020, 12, 31)),
                       holdout=(D(2021, 1, 1), D(2021, 3, 31)))
        years = {str(y): (D(y, 1, 1), D(y, 12, 31)) for y in (2019, 2020)}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'docs').mkdir()
            with mock.patch.object(run, 'ROOT', root), mock.patch.object(run, 'OUT', root / 'res'), \
                 mock.patch.object(run, 'PERIODS', periods), mock.patch.object(run, 'TEST_YEARS', years), \
                 mock.patch.object(run, 'load_btc_close', return_value=close), \
                 mock.patch.object(run, 'load_funding', return_value=funding), \
                 mock.patch.object(run, 'load_fng', return_value=fng), \
                 mock.patch.object(run, 'load_stable', return_value=stable), \
                 mock.patch.object(core, 'bootstrap_p', return_value=0.5):
                run.main(['--period', 'test'])
                import json
                res = json.loads((root / 'docs' / 'dev-023-test-results.json').read_text())
                self.assertTrue(res['complete'])
                self.assertEqual(set(res['rules']), set(run.RULES))
                for v in res['rules'].values():
                    self.assertIn(v['history_verdict'], ('PASS', 'FAIL'))
                    self.assertAlmostEqual(v['by_cost']['primary_0.2pct']['holm_p'], 1.0)
                self.assertEqual(res['forward_holdout']['status'], 'AVAILABLE')
                with self.assertRaises(SystemExit):
                    run.main(['--period', 'test'])


if __name__ == '__main__':
    unittest.main()
