"""DEV-013 validation bench tests. Synthetic data only; no network, no production state."""
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import pickle
import random
import subprocess
import sys
import tempfile
import unittest

from research.validation_bench import (FrozenSplit, PreregistrationError, PriceSource, RandomControl, SignalEvent,
                                       day_bootstrap, run_bench, simulate_trade)
from research.validation_bench import cli, snapshot002
from research.validation_bench.bench import STUDY_RULES, series_metrics, simulate_events

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / 'research' / 'cradar_snapshot_002'
H = 3600
T0 = datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp()


def flat_path(start, hours, step=300, price=100.0, moves=None):
    """5-minute path at `price`; moves = {offset_seconds_from_start: price} overrides from that time on."""
    out, p = [], price
    moves = moves or {}
    for k in range(int(hours * H / step) + 1):
        t = start + k * step
        if t - start in moves:
            p = moves[t - start]
        out.append((t, p))
    return out


# ---------------------------------------------------------------- no look-ahead entry

class NoLookaheadTest(unittest.TestCase):
    def test_entry_is_strictly_after_signal_even_on_an_observation(self):
        prices = PriceSource({'a': [(T0, 100.0), (T0 + 300, 110.0)] + flat_path(T0 + 600, 30, price=110.0)[0:]})
        r, why = simulate_trade(prices, 'a', T0, cutoff=math.inf)
        self.assertIsNone(why)
        self.assertEqual(r['entry_ts'], T0 + 300)   # not the observation at the signal time
        self.assertEqual(r['entry_px'], 110.0)

    def test_prices_at_or_before_signal_do_not_change_result(self):
        base = flat_path(T0, 30, moves={3 * H: 104.0, 9 * H: 96.0})
        sig = T0 + 2 * H + 1
        r1, _ = simulate_trade(PriceSource({'a': base}), 'a', sig)
        tampered = [(t, (1000.0 if t <= sig else p)) for t, p in base]
        r2, _ = simulate_trade(PriceSource({'a': tampered}), 'a', sig)
        self.assertEqual(r1, r2)

    def test_entry_gap_beyond_15_minutes_is_dropped(self):
        prices = PriceSource({'a': [(T0, 100.0)] + flat_path(T0 + 16 * 60, 30)})
        r, why = simulate_trade(prices, 'a', T0)
        self.assertIsNone(r)
        self.assertEqual(why, 'no_entry_price')
        r, why = simulate_trade(prices, 'missing', T0)
        self.assertEqual(why, 'no_price_series')

    def test_train_period_cannot_see_prices_after_train_end(self):
        # Exit price at 24 h is 30 min after train_end-aligned horizon: visible in 'all', invisible in 'train'.
        path = flat_path(T0, 48)
        split = FrozenSplit(train_end=T0 + 24 * H + 300 + 60, embargo_hours=24)
        ev = [SignalEvent('s', 'a', T0)]
        rep, rows = run_bench(ev, {'a': path}, cutoff=T0 + 48 * H, split=split, period='train', reps=50,
                              control_start=T0 - 1)
        self.assertEqual(len(rows), 1)
        self.assertLessEqual(max(t for t, _ in PriceSource({'a': path}).truncated(split.train_end).series('a')),
                             split.train_end)
        # Shift the signal so the horizon would end after train_end: it must be dropped, not peek ahead.
        rep, rows = run_bench([SignalEvent('s', 'a', T0 + 600)], {'a': path}, cutoff=T0 + 48 * H, split=split,
                              period='train', reps=50, control_start=T0 - 1)
        self.assertEqual(rows, [])
        self.assertEqual(rep['signals']['s']['dropped']['incomplete_horizon'], 1)


# ---------------------------------------------------------------- incomplete horizons

class HorizonTest(unittest.TestCase):
    def test_horizon_past_cutoff_is_dropped_and_exact_boundary_kept(self):
        prices = PriceSource({'a': flat_path(T0, 30)})
        entry = T0 + 300
        r, why = simulate_trade(prices, 'a', T0, cutoff=entry + 24 * H)
        self.assertIsNone(why)
        r, why = simulate_trade(prices, 'a', T0, cutoff=entry + 24 * H - 1)
        self.assertEqual(why, 'incomplete_horizon')

    def test_missing_24h_exit_price_is_dropped(self):
        path = [(t, p) for t, p in flat_path(T0, 30) if not (T0 + 24 * H <= t <= T0 + 25 * H)]
        r, why = simulate_trade(PriceSource({'a': path}), 'a', T0)
        self.assertEqual(why, 'no_exit_price')

    def test_dropped_counts_reported_per_signal(self):
        path = flat_path(T0, 30)
        ev = [SignalEvent('s', 'a', T0 + H), SignalEvent('s', 'a', T0 + 20 * H), SignalEvent('s', 'zz', T0 + H)]
        rep, rows = run_bench(ev, {'a': path}, cutoff=T0 + 30 * H, control_start=T0 - 1, reps=50)
        d = rep['signals']['s']['dropped']
        self.assertEqual((rep['signals']['s']['trades'], d['incomplete_horizon'], d['no_price_series']), (1, 1, 1))


# ---------------------------------------------------------------- cost accounting

class CostTest(unittest.TestCase):
    def setUp(self):
        self.tp = flat_path(T0, 30, moves={5 * H: 106.0})          # +6% -> take profit at +6% gross
        self.sl = flat_path(T0, 30, moves={5 * H: 93.0})           # -7% gap -> stop at -7% gross (overshoot)
        self.time = flat_path(T0, 30, moves={5 * H: 102.0})        # +2% -> time exit
        self.prices = PriceSource({'tp': self.tp, 'sl': self.sl, 'tm': self.time})

    def test_exit_reasons_and_gross_returns(self):
        cases = {'tp': ('tp', 0.06), 'sl': ('sl', -0.07), 'tm': ('time', 0.02)}
        for a, (why, gross) in cases.items():
            r, _ = simulate_trade(self.prices, a, T0)
            self.assertEqual(r['exit'], why)
            self.assertAlmostEqual(r['tpsl'], gross, places=12)

    def test_short_direction_mirrors_returns(self):
        r, _ = simulate_trade(self.prices, 'sl', T0, direction=-1)
        self.assertEqual(r['exit'], 'tp')
        self.assertAlmostEqual(r['tpsl'], 0.07, places=12)
        self.assertTrue(r['down5'])

    def test_round_trip_cost_deducted_once_per_trade_at_each_level(self):
        ev = [SignalEvent('s', a, T0) for a in ('tp', 'sl', 'tm')]
        rep, rows = run_bench(ev, self.prices, cutoff=T0 + 30 * H, control_start=T0 - 1, reps=50)
        s = rep['signals']['s']
        gross = (0.06 - 0.07 + 0.02) / 3
        for key, c in STUDY_RULES.costs.items():
            self.assertAlmostEqual(s['net_per_trade_pct'][key], round(100 * (gross - c), 2))
        self.assertEqual(s['net_per_trade_pct'], {'low_0.2pct': 0.13, 'base_0.5pct': -0.17, 'stressed_1.0pct': -0.67})
        # Control is the same three assets at the same hour, so the edge is exactly zero.
        self.assertEqual(s['edge_vs_random_pct'], 0.0)
        self.assertEqual(s['exits'], {'tp': 1, 'sl': 1, 'time': 1})
        self.assertEqual((s['hit_plus5_pct'], s['hit_minus5_pct']), (33.3, 33.3))

    def test_portfolio_cash_and_btc_hold(self):
        btc = [(T0 + k * H, 100.0 * (1.01 ** k)) for k in range(0, 24 * 4)]
        prices = PriceSource({'tm': self.time, 'bitcoin': btc})
        rep, rows = run_bench([SignalEvent('s', 'tm', T0)], prices, cutoff=T0 + 30 * H, control_start=T0 - 1,
                              universe=['tm'], reps=50)
        p = rep['signals']['s']['portfolio']
        self.assertEqual(p['cash'], dict(net_return_pct=0.0, ann_volatility_pct=0.0, sharpe=None, max_drawdown_pct=0.0, days=1))
        self.assertEqual(p['strategy']['base_0.5pct']['net_return_pct'], 1.5)
        # BTC: 00:00 day 1 -> 00:00 day 2 = 1.01**24 - 1, then one round-trip cost.
        self.assertEqual(p['buy_and_hold']['base_0.5pct']['net_return_pct'], round(100 * ((1.01 ** 24) * 0.995 - 1), 2))

    def test_series_metrics(self):
        m = series_metrics([0.1, -0.5, 0.2])
        self.assertEqual(m['max_drawdown_pct'], -50.0)
        self.assertEqual(m['net_return_pct'], round(100 * (1.1 * 0.5 * 1.2 - 1), 2))


# ---------------------------------------------------------------- day-level bootstrap

class BootstrapTest(unittest.TestCase):
    def test_resamples_whole_days(self):
        rows = [dict(day='2026-11-01', x=1.0) for _ in range(100)] + [dict(day='2026-11-02', x=0.0)]
        mean = lambda s: sum(r['x'] for r in s) / len(s)
        lo, hi = day_bootstrap(rows, mean, reps=2000, seed=7)
        # Two days: a resample is {A,A}, {A,B} or {B,B}; with prob 1/4 both draws are day B -> mean 0.
        self.assertEqual(lo, 0.0)
        self.assertEqual(hi, 1.0)
        # Row-level resampling would essentially never produce 0.
        self.assertEqual(day_bootstrap(rows, mean, 2000, 7), (lo, hi))

    def test_deterministic_and_single_day_degenerate(self):
        rows = [dict(day='d', x=v) for v in (0.1, 0.2, 0.3)]
        mean = lambda s: sum(r['x'] for r in s) / len(s)
        self.assertEqual(day_bootstrap(rows, mean), (mean(rows), mean(rows)))

    def test_matches_study_boot_ci(self):
        rnd = random.Random(1)
        rows = [dict(day=f'2026-11-{1 + rnd.randrange(20):02d}', v=rnd.gauss(0, 0.05)) for _ in range(300)]
        fn = lambda s: sum(r['v'] for r in s) / len(s)

        def study_boot_ci(rows, fn, reps=2000, seed=7):   # copied from decision_value.py
            days = {}
            for r in rows:
                days.setdefault(r['day'], []).append(r)
            keys = sorted(days)
            rnd = random.Random(seed)
            vals = []
            for _ in range(reps):
                sample = [x for k in (rnd.choice(keys) for _ in keys) for x in days[k]]
                vals.append(fn(sample))
            vals.sort()
            return [round(vals[int(0.025 * reps)] * 100, 2), round(vals[int(0.975 * reps) - 1] * 100, 2)]
        lo, hi = day_bootstrap(rows, fn)
        self.assertEqual([round(lo * 100, 2), round(hi * 100, 2)], study_boot_ci(rows, fn))


# ---------------------------------------------------------------- frozen split / pre-registration gate

class PreregistrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.path = flat_path(T0, 24 * 6, moves={30 * H: 103.0, 80 * H: 99.0})
        self.split = FrozenSplit(train_end=T0 + 2 * 24 * H, embargo_hours=24)
        self.events = [SignalEvent('s', 'a', T0 + k * 6 * H) for k in range(20)]
        self.plan = self.dir / 'plan.json'
        self.plan.write_text(json.dumps(dict(id='PR-1', split=self.split.to_dict(), signals=['s'],
                                             hypothesis='edge > 0 net of 0.5%')))
        self.sha = hashlib.sha256(self.plan.read_bytes()).hexdigest()

    def tearDown(self):
        self.tmp.cleanup()

    def run_(self, period, **kw):
        return run_bench(self.events, {'a': self.path}, cutoff=T0 + 6 * 24 * H, split=self.split, period=period,
                         reps=50, **kw)

    def test_train_needs_no_plan_and_only_uses_train_events(self):
        rep, rows = self.run_('train')
        self.assertTrue(rows)
        self.assertTrue(all(r['alert_ts'] < self.split.train_end and r['entry_ts'] + 24 * H <= self.split.train_end
                            for r in rows))

    def test_test_period_refused_without_valid_plan(self):
        for kw in ({}, dict(prereg_path=str(self.plan)), dict(prereg_sha256=self.sha),
                   dict(prereg_path=str(self.plan), prereg_sha256='0' * 64),
                   dict(prereg_path=str(self.dir / 'nope.json'), prereg_sha256=self.sha)):
            with self.assertRaises(PreregistrationError):
                self.run_('test', **kw)
        with self.assertRaises(PreregistrationError):   # whole period overlaps test data too
            self.run_('all')

    def test_plan_must_match_split_and_signals(self):
        for plan in (dict(split=FrozenSplit(self.split.train_end + H).to_dict(), signals=['s']),
                     dict(split=self.split.to_dict(), signals=['other']), dict(signals=['s'])):
            p = self.dir / 'bad.json'
            p.write_text(json.dumps(plan))
            with self.assertRaises(PreregistrationError):
                self.run_('test', prereg_path=str(p), prereg_sha256=hashlib.sha256(p.read_bytes()).hexdigest())

    def test_valid_plan_unlocks_test_period(self):
        rep, rows = self.run_('test', prereg_path=str(self.plan), prereg_sha256=self.sha.upper())
        self.assertEqual(rep['preregistration']['sha256'], self.sha)
        self.assertTrue(rows and all(r['alert_ts'] >= self.split.test_start for r in rows))

    def test_cli_refuses_test_period(self):
        ev = self.dir / 'events.csv'
        ev.write_text('signal,asset,ts,direction,size\n' + ''.join(
            f'{e.signal},{e.asset},{datetime.fromtimestamp(e.ts, timezone.utc).isoformat()},long,1\n' for e in self.events))
        px = self.dir / 'prices.csv'
        px.write_text('ts,asset,price\n' + ''.join(f'{t},a,{p}\n' for t, p in self.path))
        sp = self.dir / 'split.json'
        sp.write_text(json.dumps(self.split.to_dict()))
        base = ['--events', str(ev), '--prices', str(px), '--cutoff', '2026-11-07T00:00:00Z', '--split', str(sp),
                '--reps', '20', '--out', str(self.dir / 'r.json')]
        self.assertEqual(cli.main(base + ['--period', 'test']), 2)
        self.assertEqual(cli.main(base + ['--period', 'test', '--prereg', str(self.plan), '--prereg-sha256', self.sha]), 0)
        self.assertEqual(json.loads((self.dir / 'r.json').read_text())['period'], 'test')


# ---------------------------------------------------------------- study reproduction

def synthetic_workdir(w, seed=11):
    """Synthetic episodes.json + paths.pkl in the load_prices.py format, spanning the 26 Nov split."""
    rnd = random.Random(seed)
    start = datetime(2026, 11, 14, tzinfo=timezone.utc).timestamp()
    cutoff = snapshot002.CUTOFF
    coins = ['bitcoin'] + [f'coin{k}' for k in range(7)]
    paths = {}
    for c in coins:
        p, t, rows = 100.0, start, []
        vol = 0.003 if c == 'bitcoin' else rnd.choice((0.004, 0.007, 0.01))
        while t <= cutoff:
            p *= math.exp(rnd.gauss(0, vol))
            if rnd.random() > 0.01:                       # occasional missing scans
                rows.append((t + rnd.uniform(-20, 20), p))
            t += 300 if rnd.random() > 0.002 else 3600    # rare long gaps
        rows.sort()
        paths[c] = rows
    iso_ = lambda x: datetime.fromtimestamp(x, timezone.utc).isoformat() if x is not None else None
    eps = []
    for i in range(90):
        s = rnd.uniform(start, cutoff - 6 * H)
        pick = lambda q: s + rnd.uniform(0, 30 * H) if rnd.random() < q else None
        eps.append(dict(id=i + 1, coin_id=rnd.choice(coins + ['not-priced']), started_ts=iso_(s),
                        first_market_anomaly_ts=iso_(pick(0.7)), first_news_event_ts=iso_(pick(0.5)),
                        first_v11_candidate_ts=iso_(pick(0.4)), significant_move_ts=iso_(pick(0.3))))
    (w / 'episodes.json').write_text(json.dumps(eps))
    with open(w / 'paths.pkl', 'wb') as f:
        pickle.dump(paths, f)
    return eps, paths


class StudyReproductionTest(unittest.TestCase):
    def test_bench_equals_original_study_script_on_synthetic_snapshot(self):
        """Runs the committed, unchanged decision_value.py and the bench on the same inputs; outputs must be identical."""
        with tempfile.TemporaryDirectory() as tmp:
            w = Path(tmp)
            eps, paths = synthetic_workdir(w)
            subprocess.run([sys.executable, '-I', str(STUDY / 'decision_value.py'), str(w)], check=True,
                           capture_output=True, timeout=600)
            expected = json.loads((w / 'results.json').read_text())
            got = json.loads(json.dumps(snapshot002.reproduce(eps, paths)))
        self.assertGreater(expected['signals']['market']['alerts'], 10)
        self.assertGreater(expected['signals_after_nov26']['market']['alerts'], 3)
        self.assertEqual(snapshot002.diff(got, expected), [])
        self.assertEqual(got, expected)

    def test_committed_readme_table_matches_committed_results(self):
        results = json.loads((STUDY / 'results.json').read_text())
        readme = (STUDY / 'README.md').read_text(encoding='utf-8')
        table = snapshot002.render_table(results)
        self.assertIn(table, readme)

    @unittest.skipUnless(os.environ.get('CRADAR_SNAP002_WORKDIR'),
                         'set CRADAR_SNAP002_WORKDIR to the load_prices.py output of CRADAR-SNAPSHOT-002')
    def test_reproduces_snapshot002_results_exactly(self):
        got = json.loads(json.dumps(snapshot002.reproduce(*snapshot002.load_workdir(os.environ['CRADAR_SNAP002_WORKDIR']))))
        expected = json.loads((STUDY / 'results.json').read_text())
        self.assertEqual(snapshot002.diff(got, expected), [])
        self.assertIn(snapshot002.render_table(got), (STUDY / 'README.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
