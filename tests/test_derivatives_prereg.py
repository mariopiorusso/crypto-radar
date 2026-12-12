"""DEV-020: frozen pre-registration plan and development-period feature checks."""
import csv
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

from research.derivatives_prereg import dev_checks as dc
from research.derivatives_prereg import fetch_dev_sample
from research.validation_bench.bench import FrozenSplit, PreregistrationError, parse_ts, verify_preregistration

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / 'docs' / 'prereg' / 'dev-020-plan.json'
SHA_FILE = ROOT / 'docs' / 'prereg' / 'dev-020-plan.sha256'


def ts(s):
    return datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()


def zip_csv(rows, name='x.csv'):
    buf = io.StringIO()
    csv.writer(buf, lineterminator='\n').writerows(rows)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr(name, buf.getvalue())
    return out.getvalue()


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(PLAN.read_text(encoding='utf-8'))

    def test_recorded_sha256_matches_committed_plan_bytes(self):
        recorded = SHA_FILE.read_text(encoding='ascii').split()[0]
        self.assertEqual(hashlib.sha256(PLAN.read_bytes()).hexdigest(), recorded)

    def test_bench_gate_accepts_plan_and_rejects_tampering(self):
        sha = SHA_FILE.read_text(encoding='ascii').split()[0]
        split = FrozenSplit(parse_ts('2025-07-01T00:00:00Z'), 168)
        plan = verify_preregistration(PLAN, sha, split, self.plan['signals'])
        self.assertEqual(plan['id'], 'PR-DEV020-v1')
        with self.assertRaises(PreregistrationError):
            verify_preregistration(PLAN, '0' * 64, split, self.plan['signals'])
        with self.assertRaises(PreregistrationError):
            verify_preregistration(PLAN, sha, FrozenSplit(parse_ts('2025-07-01T00:00:00Z'), 24), self.plan['signals'])

    def test_at_most_five_hypotheses_all_registered(self):
        self.assertLessEqual(len(self.plan['hypotheses']), 5)
        self.assertEqual(sorted(self.plan['hypotheses']), sorted(self.plan['signals']))
        for h in self.plan['hypotheses'].values():
            self.assertTrue(h['mechanism'] and h['condition'] and h['expected_edge_sign'] in '+-')

    def test_periods_ordered_with_embargo_and_halves(self):
        p = self.plan['periods']
        dev_end, test_start = ts(p['development']['signals_before']), ts(p['test']['signals_from'])
        self.assertEqual(dev_end, dc.DEV_END)
        self.assertEqual(test_start - dev_end, self.plan['split']['embargo_hours'] * 3600)
        first, second = p['test_halves']['first'], p['test_halves']['second']
        self.assertEqual(ts(first[0]), test_start)
        self.assertEqual(first[1], second[0])
        self.assertEqual(ts(second[1]), ts(p['test']['bench_cutoff']))
        h4 = p['H4_test_window']
        self.assertEqual(ts(h4['halves']['first'][0]), test_start)
        self.assertEqual(h4['halves']['second'][1], h4['signals_before'])

    def test_frozen_parameters_match_feature_code(self):
        h = self.plan['hypotheses']
        self.assertIn('-0.0005', h['H1_funding_neg_extreme']['condition'])
        self.assertEqual(dc.H1_FUNDING_8H_MAX, -0.0005)
        self.assertIn('dOI24(s,t) >= 0.10', h['H2_oi_price_up']['condition'])
        self.assertIn('dPm24(s,t) >= 0.03', h['H2_oi_price_up']['condition'])
        self.assertEqual((dc.H2_OI_CHANGE_MIN, dc.H2_PRICE_CHANGE_MIN), (0.10, 0.03))
        self.assertIn('N >= 20 AND LTP24(s,t) >= 0.20', h['H3_large_taker_buy']['condition'])
        self.assertEqual((dc.H3_MIN_LARGE_TRADES, dc.H3_LTP_MIN), (20, 0.20))
        thr = self.plan['features']['large_trade_threshold']
        self.assertIn('max(10,000 USDT, Q99)', thr)
        self.assertIn('d-7 .. d-1', thr)
        self.assertEqual((dc.H3_FLOOR_USD, dc.H3_QUANTILE, dc.H3_LOOKBACK_DAYS), (10_000.0, 0.99, 7))

    def test_universe_is_73_non_stable_binance_perps(self):
        u = dc.load_universe()
        self.assertEqual(len(u), 73)
        self.assertNotIn('usd-coin', {x['coin_id'] for x in u})
        self.assertIn('73 coins', self.plan['universe']['rule'])

    def test_dev_fetch_requests_only_development_files(self):
        for _, start, end, _ in fetch_dev_sample.JOBS:
            self.assertLessEqual(date.fromisoformat(end), dc.DEV_LAST_FILE)
            self.assertLessEqual(date.fromisoformat(start), date.fromisoformat(end))
        self.assertLess(datetime(2025, 6, 30, 23, 59, 59, tzinfo=timezone.utc).timestamp(), dc.DEV_END)


class FeatureTests(unittest.TestCase):
    def test_guard_refuses_test_period_rows(self):
        g = dc.Guard()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'f.zip'
            ms = int(dc.DEV_END * 1000)
            p.write_bytes(zip_csv([['calc_time', 'funding_interval_hours', 'last_funding_rate'],
                                   [ms - 8 * 3600 * 1000, 8, '-0.001'], [ms, 8, '-0.001']]))
            with self.assertRaises(dc.TestPeriodAccess):
                dc.read_funding([p], g)

    def test_funding_strictly_before_t_normalized_and_staleness(self):
        t = ts('2025-06-10T08:00:00Z')
        f = [(t - 8 * 3600 + 0.005, 8.0, -0.0004), (t + 0.005, 8.0, -0.01)]
        self.assertAlmostEqual(dc.funding_8h(f, t), -0.0004)  # the settlement at t+5 ms is not yet known
        self.assertFalse(dc.h1_flag(f, t))
        f4 = [(t - 3600, 4.0, -0.0003)]
        self.assertAlmostEqual(dc.funding_8h(f4, t), -0.0006)  # 4 h interval scaled to 8 h
        self.assertTrue(dc.h1_flag(f4, t))
        self.assertIsNone(dc.funding_8h([(t - 10 * 3600, 8.0, -0.01)], t))  # older than interval + 1 h

    def test_metrics_asof_uses_window_ending_at_t(self):
        t = ts('2025-06-20T12:00:00Z')
        m = {t - 300: (110.0, 110.0 * 1.03), t - 86400 - 300: (100.0, 100.0), t: (1e9, 1e9)}
        oi, pm = dc.h2_values(m, t)
        self.assertAlmostEqual(oi, 0.10)
        self.assertAlmostEqual(pm, 0.03)
        self.assertTrue(dc.h2_flag(m, t))
        del m[t - 86400 - 300]
        self.assertIsNone(dc.h2_values(m, t))  # missing lookback row -> undefined, not zero
        self.assertFalse(dc.h2_flag(m, t))

    def test_quantile_matches_numpy_linear(self):
        self.assertEqual(dc.quantile_linear([1, 2, 3, 4], 0.5), 2.5)
        self.assertAlmostEqual(dc.quantile_linear(list(range(101)), 0.99), 99.0)

    def test_large_threshold_needs_seven_days_and_floor(self):
        day = [(0, 100.0, True)]
        self.assertIsNone(dc.large_threshold([day] * 6))
        self.assertIsNone(dc.large_threshold([day] * 6 + [None]))
        self.assertEqual(dc.large_threshold([day] * 7), 10_000.0)
        big = [(0, float(x), True) for x in range(0, 100_001, 1000)]
        self.assertAlmostEqual(dc.large_threshold([big] * 7), 99_000.0)

    def test_ltp_window_and_sides(self):
        d0 = ts('2025-06-30T00:00:00Z')
        t = d0 + 86400
        thr = {d0: 50_000.0}
        trades = [(d0 + 10, 60_000.0, True), (d0 + 20, 20_000.0, False), (d0 + 30, 50_000.0, False),
                  (d0 + 40, 90_000.0, True)]
        v = dc.ltp(trades + [(t, 1e9, False)], thr, t)  # trade at t is outside [t-24h, t)
        self.assertEqual(v[1], 3)
        self.assertAlmostEqual(v[0], (150_000 - 50_000) / 200_000)
        self.assertIsNone(dc.ltp([(d0 - 5, 1e6, True)] + trades, thr, t - 3600))  # day without threshold
        self.assertFalse(dc.h3_flag(v))  # fewer than 20 large trades
        self.assertTrue(dc.h3_flag((0.2, 20)))

    def test_cooldown_one_event_per_asset_per_24h(self):
        H = 3600
        flags = [(0, 'a', True), (H, 'a', True), (23 * H, 'a', True), (24 * H, 'a', True), (H, 'b', True),
                 (2 * H, 'c', False)]
        self.assertEqual(dc.events_with_cooldown(flags), [(0, 'a'), (H, 'b'), (24 * H, 'a')])


if __name__ == '__main__':
    unittest.main()
