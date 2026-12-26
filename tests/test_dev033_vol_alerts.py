"""DEV-033 tests: synthetic checks of alert counting, outage handling, RV, no-lookahead exposures,
forecast comparison, and the forward evaluator's plan-hash refusal and dry-run mode."""
import json
import math
import os
import pathlib
import pickle
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from research.vol_alerts import core, series  # noqa: E402

EVAL = ROOT / 'scripts' / 'dev033_evaluate.py'
T0 = datetime(2026, 9, 1, tzinfo=timezone.utc).timestamp()


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def synthetic_workdir(root, n_days=60, outage_day=None, seed=1):
    """bitcoin + 4 coins observed every 30 min; episodes on most days."""
    rnd = random.Random(seed)
    paths = {c: [] for c in ('bitcoin', 'eth', 'sol', 'ada', 'tether')}
    px = {c: 100.0 for c in paths}
    for k in range(n_days * 48):
        t = T0 + k * 1800
        if outage_day is not None and outage_day * 86400 <= k * 1800 < (outage_day + 1) * 86400:
            continue
        for c in paths:
            px[c] *= math.exp(rnd.gauss(0, 0.004))
            paths[c].append((t, px[c]))
    eps = []
    for d in range(2, n_days):
        for j in range(rnd.randint(1, 6)):
            t = T0 + d * 86400 + 3600 * (j + 1)
            eps.append({'id': len(eps) + 1, 'coin_id': 'eth', 'first_market_anomaly_ts': iso(t),
                        'first_news_event_ts': iso(t + 60) if j % 2 else None})
    (root / 'episodes.json').write_text(json.dumps(eps), encoding='utf-8')
    with (root / 'paths.pkl').open('wb') as f:
        pickle.dump(paths, f)
    return root


class CoreTests(unittest.TestCase):
    def test_alert_counts_one_per_kind_per_episode(self):
        eps = [{'first_market_anomaly_ts': '2026-10-01T23:59:00+00:00', 'first_news_event_ts': '2026-10-02T00:01:00+00:00'},
               {'first_market_anomaly_ts': '2026-10-01T05:00:00+00:00', 'first_news_event_ts': None}]
        c = core.alert_counts(eps)
        self.assertEqual(c['2026-10-01'], {'market': 2, 'news': 0, 'total': 2})
        self.assertEqual(c['2026-10-02'], {'market': 0, 'news': 1, 'total': 1})

    def test_outage_day_is_missing_not_zero(self):
        days = ['2026-10-01', '2026-10-02']
        t = core.day_start('2026-10-01')
        cov = core.scan_coverage([t + h * 3600 for h in range(24)] + [core.day_start('2026-10-02') + 60])
        st = core.classify_days(days, cov, 20)
        self.assertEqual(st, {'2026-10-01': 'up', '2026-10-02': 'outage'})
        a = core.alert_series(days, {}, st)
        self.assertEqual(a, {'2026-10-01': 0.0, '2026-10-02': None})

    def test_daily_rv_constant_returns(self):
        t = core.day_start('2026-10-01')
        path = [(t - 3600 + h * 3600 + 10, 100 * math.exp(0.01 * h)) for h in range(25)]
        rv = core.daily_rv(core.hourly_returns(core.hourly_closes(path)), ['2026-10-01'], 20)
        self.assertAlmostEqual(rv['2026-10-01'], math.sqrt(24) * 0.01, places=9)

    def test_daily_rv_missing_when_too_few_hours(self):
        t = core.day_start('2026-10-01')
        path = [(t + h * 3600, 100 + h) for h in range(10)]
        rv = core.daily_rv(core.hourly_returns(core.hourly_closes(path)), ['2026-10-01'], 20)
        self.assertIsNone(rv['2026-10-01'])

    def test_exposures_use_only_past(self):
        days = core.day_range('2026-10-01', '2026-12-31')
        sig = {d: 1.0 for d in days}
        spike = days[70]
        sig[spike] = 100.0
        w = core.exposures(days, sig, 60, 0.9, 40)
        self.assertEqual(w[days[70]], 1.0)          # same-day spike is not used
        self.assertEqual(w[days[71]], 0.5)          # used the next day
        self.assertTrue(all(w[d] == 1.0 for d in days if d != days[71]))
        sig2 = dict(sig, **{days[70]: None})        # outage -> default exposure
        self.assertEqual(core.exposures(days, sig2, 60, 0.9, 40)[days[71]], 1.0)

    def test_percentile_linear(self):
        self.assertAlmostEqual(core.percentile(list(range(11)), 0.9), 9.0)
        self.assertAlmostEqual(core.percentile([1, 2], 0.5), 1.5)

    def test_backtest_costs_and_perf(self):
        days = ['a', 'b', 'c']
        r = core.backtest(days, {'a': 0.1, 'b': -0.1, 'c': 0.0}, {'a': 1.0, 'b': 0.5, 'c': 1.0}, 0.002)
        self.assertAlmostEqual(r[0], 0.1)
        self.assertAlmostEqual(r[1], -0.05 - 0.001)
        self.assertAlmostEqual(r[2], -0.001)
        p = core.perf([0.1, -0.5, 0.2])
        self.assertAlmostEqual(p['max_drawdown'], -0.5)

    def test_ols_recovers_coefficients(self):
        rnd = random.Random(3)
        X = [[1.0, rnd.random(), rnd.random()] for _ in range(200)]
        y = [2 + 3 * a - b for _, a, b in X]
        beta = core.ols(X, y)
        for got, want in zip(beta, [2, 3, -1]):
            self.assertAlmostEqual(got, want, places=6)

    def test_forecast_comparison_detects_informative_signal(self):
        rnd = random.Random(5)
        rows = []
        for i in range(150):
            a = rnd.random() * 3
            b = [1.0, rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1)]
            rows.append({'day': f'd{i:03d}', 'base': b, 'alert': a,
                         'y': 0.5 * b[1] + 1.0 * a + rnd.gauss(0, 0.1)})
        res = core.forecast_comparison(rows, 1 / 3, 5, 500, 1)
        self.assertTrue(res['improves'])
        for r in rows:
            r['alert'] = rnd.random()
            r['y'] = 0.5 * r['base'][1] + rnd.gauss(0, 0.1)
        self.assertFalse(core.forecast_comparison(rows, 1 / 3, 5, 500, 1)['improves'])

    def test_build_rows_features_precede_target(self):
        days = core.day_range('2026-10-01', '2026-11-15')
        rv = {d: 0.02 + 0.001 * i for i, d in enumerate(days)}
        alerts = {d: float(i) for i, d in enumerate(days)}
        rows = core.build_rows(days, rv, alerts)
        r = rows[0]
        i = days.index(r['day'])
        self.assertAlmostEqual(r['alert'], math.log1p(alerts[days[i - 1]]))
        self.assertAlmostEqual(r['base'][1], math.log(rv[days[i - 1]]))
        self.assertGreaterEqual(i, 20)  # needs 20 days of RV30 history


class PlanAndEvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_eval(self, *args):
        return subprocess.run([sys.executable, str(EVAL), *map(str, args)], capture_output=True, text=True, cwd=ROOT)

    def test_committed_plan_hash_matches(self):
        self.assertEqual(series.check_plan(), series.PLAN_SHA256)
        rec = (ROOT / 'docs' / 'prereg' / 'dev-033-plan.sha256').read_text().split()[0]
        self.assertEqual(rec, series.PLAN_SHA256)

    def test_crlf_copy_has_same_hash(self):
        p = self.tmp / 'plan.json'
        p.write_bytes(series.PLAN.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
        self.assertEqual(core.plan_sha256(p), series.PLAN_SHA256)

    def test_evaluator_refuses_changed_plan(self):
        (self.tmp / 'w').mkdir()
        wd = synthetic_workdir(self.tmp / 'w')
        bad = self.tmp / 'plan.json'
        bad.write_bytes(series.PLAN.read_bytes().replace(b'"verbatim_pass_fail": "PASS', b'"verbatim_pass_fail": "PASS!'))
        r = self.run_eval(wd, '--dry-run', '--plan', bad)
        self.assertEqual(r.returncode, 2)
        self.assertIn('REFUSED', r.stderr)
        self.assertEqual(r.stdout, '')

    def test_start_override_refused_outside_dry_run(self):
        (self.tmp / 'w').mkdir()
        wd = synthetic_workdir(self.tmp / 'w')
        r = self.run_eval(wd, '--start', '2026-09-10')
        self.assertEqual(r.returncode, 2)

    def test_dry_run_gives_no_verdict(self):
        (self.tmp / 'w').mkdir()
        wd = synthetic_workdir(self.tmp / 'w', n_days=120, outage_day=50)
        r = self.run_eval(wd, '--dry-run', '--start', '2026-11-01')
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertTrue(out['mode'].startswith('DRY_RUN'))
        self.assertIsNone(out['verdict'])
        self.assertIn('primary_0.2pct', out['results'])
        self.assertEqual(set(out['results']['primary_0.2pct']['criteria']),
                         {'C1_sharpe_above_hold', 'C2_mdd_10pct_shallower', 'C3_beats_vol_rule'})

    def test_real_mode_short_data_is_insufficient(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        import dev033_evaluate as ev
        (self.tmp / 'w').mkdir()
        s = series.build(*series.load_workdir(synthetic_workdir(self.tmp / 'w', n_days=120)))
        res = ev.evaluate(s, '2026-11-01', dry_run=False)
        self.assertEqual(res['verdict'], 'INSUFFICIENT_DATA')

    def test_synthetic_outage_day_detected(self):
        (self.tmp / 'w').mkdir()
        s = series.build(*series.load_workdir(synthetic_workdir(self.tmp / 'w', n_days=60, outage_day=30)))
        d = core.day_of(T0 + 30 * 86400)
        self.assertEqual(s['status'][d], 'outage')
        self.assertIsNone(s['alerts'][d])
        self.assertNotIn('tether', s['ew_members'])


@unittest.skipUnless(os.environ.get('CRADAR_SNAP002_WORKDIR'), 'needs the CRADAR-SNAPSHOT-002 extract')
class Snapshot002Tests(unittest.TestCase):
    def test_reproduces_committed_descriptive_result(self):
        from research.vol_alerts import run
        s = series.build(*series.load_workdir(os.environ['CRADAR_SNAP002_WORKDIR']))
        got = run.describe(s, 'rv_btc')
        want = json.loads((ROOT / 'docs' / 'dev-033-descriptive.json').read_text(encoding='utf-8'))['BTC']
        self.assertEqual(got, want)
        self.assertEqual(s['status']['2026-09-29'], 'outage')


if __name__ == '__main__':
    unittest.main()
