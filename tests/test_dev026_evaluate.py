"""DEV-026 evaluator: plan hash, point-in-time reads, dry run cannot emit a verdict."""
import importlib.util
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('dev026_evaluate', ROOT / 'scripts' / 'dev026_evaluate.py')
ev = importlib.util.module_from_spec(spec); spec.loader.exec_module(ev)

PLAN = json.loads((ROOT / 'docs' / 'prereg' / 'dev-026-plan.json').read_text(encoding='utf-8'))
COINS = sorted(PLAN['universe']['coins'])[:12]
if 'bitcoin' not in COINS:
    COINS[-1] = 'bitcoin'
MON = datetime(2026, 11, 16, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 18, 12, tzinfo=timezone.utc)


def build_db(path, weeks=3, growth=None, late=None):
    """Synthetic DB: a complete ApeWisdom run 1 h before each Monday, prices 5 min before."""
    db = sqlite3.connect(path)
    db.executescript('''CREATE TABLE attention_runs(id TEXT, provider TEXT, observed_ts TEXT, status TEXT,
                            complete INTEGER, error TEXT);
        CREATE TABLE apewisdom_snapshots(run_id TEXT, ticker TEXT, coin_id TEXT, observed_ts TEXT,
            mentions INTEGER, mentions_24h_ago INTEGER, rank INTEGER, rank_24h_ago INTEGER);
        CREATE TABLE market_observations(ts TEXT, coin_id TEXT, price REAL);''')
    for w in range(weeks + 1):
        t = MON + timedelta(days=7 * w)
        run, obs = f'r{w}', (t - timedelta(hours=1)).isoformat()
        db.execute("INSERT INTO attention_runs VALUES (?,?,?,?,?,?)", (run, 'apewisdom', obs, 'available', 1, None))
        for i, c in enumerate(COINS):
            m = (growth or {}).get(c, 10 + i)
            db.execute("INSERT INTO apewisdom_snapshots VALUES (?,?,?,?,?,?,?,?)",
                       (run, PLAN['universe']['coins'][c], None, obs, m, 10, i + 1, i + 2))
            db.execute("INSERT INTO market_observations VALUES (?,?,?)",
                       ((t - timedelta(minutes=5)).isoformat(), c, 100.0 * (1 + 0.01 * w * (i % 3))))
        if late:   # data received exactly at t must never be used for the decision at t
            db.execute("INSERT INTO attention_runs VALUES (?,?,?,?,?,?)", (f'late{w}', 'apewisdom', t.isoformat(), 'available', 1, None))
            for i, c in enumerate(COINS):
                db.execute("INSERT INTO apewisdom_snapshots VALUES (?,?,?,?,?,?,?,?)",
                           (f'late{w}', PLAN['universe']['coins'][c], None, t.isoformat(),
                            late.get(c, 1), 10, i + 1, i + 2))
            db.execute("INSERT INTO market_observations VALUES (?,?,?)", (t.isoformat(), COINS[0], 1e9))
    db.commit(); db.close()


class EvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name); self.db = str(self.dir / 'x.db')

    def run_main(self, *extra, now=NOW):
        return ev.main(['--db', self.db, '--out-dir', str(self.dir / 'out'), '--skip-db-hash',
                        '--binance-dir', str(self.dir / 'bn'), *extra], now=now)

    def test_plan_hash_recorded_and_verified(self):
        recorded = (ROOT / 'docs' / 'prereg' / 'dev-026-plan.sha256').read_text().split()[0]
        self.assertEqual(ev.plan_digest(), recorded)
        self.assertEqual(recorded, ev.PLAN_SHA256)
        self.assertEqual(ev.verify_plan()['id'], 'dev-026-social-forward-v1')

    def test_tampered_plan_is_refused(self):
        bad = self.dir / 'dev-026-plan.json'
        bad.write_text(json.dumps(dict(PLAN, verdict='changed')), encoding='utf-8')
        with self.assertRaises(SystemExit):
            ev.verify_plan(bad)

    def test_dry_run_cannot_emit_verdict(self):
        build_db(self.db)
        res = self.run_main('--dry-run', '--window-start', '2026-11-16', '--window-end', '2026-12-07')
        self.assertTrue(res['dry_run']); self.assertEqual(res['weeks'], 3)
        self.assertNotIn('overall_verdict', res)
        for s in res['strategies'].values():
            self.assertNotIn('verdict', s)
            self.assertEqual(s['valid_weeks'], 3)
        out = json.loads((self.dir / 'out' / 'dev-026-dryrun.json').read_text())
        self.assertNotIn('overall_verdict', out)
        self.assertIn('DRY RUN (no verdict)', (self.dir / 'out' / 'dev-026-dryrun.md').read_text())
        self.assertFalse((self.dir / 'out' / 'dev-026-results.json').exists())
        self.assertTrue(res['point_in_time_check'])

    def test_dry_run_cannot_reach_forward_window_or_docs(self):
        build_db(self.db)
        with self.assertRaises(SystemExit):
            self.run_main('--dry-run', '--window-start', '2026-11-16', '--window-end', '2027-01-04')
        with self.assertRaises(SystemExit):
            ev.main(['--db', self.db, '--dry-run', '--window-start', '2026-11-16', '--window-end',
                     '2026-12-07', '--out-dir', str(ROOT / 'docs'), '--skip-db-hash'], now=NOW)

    def test_judging_run_refused_before_judge_date_and_dry_flags(self):
        build_db(self.db)
        with self.assertRaises(SystemExit):
            ev.main(['--db', self.db, '--window-start', '2026-11-16'], now=NOW)
        with self.assertRaises(SystemExit):
            ev.main(['--db', self.db, '--window-start', '2026-12-21', '--window-end', '2027-01-04'],
                    now=datetime(2027, 2, 16, tzinfo=timezone.utc))

    def test_point_in_time_ignores_data_received_at_decision_time(self):
        target = COINS[0] if COINS[0] != 'bitcoin' else COINS[1]
        build_db(self.db, late={target: 10 ** 6})
        res = self.run_main('--dry-run', '--window-start', '2026-11-16', '--window-end', '2026-12-07')
        for w in res['strategies']['S1_mention_growth']['weeks_detail']:
            self.assertNotIn(target, w['holdings'])
            self.assertLess(w['social_run'], w['t'])
        self.assertLess(abs(res['benchmarks']['EW_basket']['net_return']), 0.5)   # 1e9 price at t unused
        self.assertTrue(res['point_in_time_check'])

    def test_selection_top_quintile_by_growth(self):
        growth = {c: 10 + 50 * (c in COINS[2:5]) for c in COINS}
        build_db(self.db, growth=growth)
        res = self.run_main('--dry-run', '--window-start', '2026-11-16', '--window-end', '2026-11-30')
        weeks = res['strategies']['S1_mention_growth']['weeks_detail']
        self.assertEqual([w['holdings'] for w in weeks], [sorted(COINS[2:5])] * 2)   # ceil(12/5)=3

    def test_too_few_eligible_is_invalid_week(self):
        rows, _ = {c: dict(mentions=5, mentions_24h_ago=1, rank=1, rank_24h_ago=2) for c in COINS[:9]}, None
        sel, n = ev.select('S1_mention_growth', rows, {c: 1.0 for c in COINS})
        self.assertIsNone(sel); self.assertEqual(n, 9)

    def test_costs_round_trip(self):
        times = [MON, MON + ev.WEEK, MON + 2 * ev.WEEK]
        flat = lambda t: {'bitcoin': 100.0}
        res = ev.simulate(times, [{'bitcoin': 1.0}, 'hold'], flat, lambda *a: {}, ev.COST)
        self.assertAlmostEqual(res['net_return'], (1 - 0.0025) ** 2 - 1)
        res = ev.simulate(times, [{'bitcoin': 1.0}, {}], flat, lambda *a: {}, ev.COST)
        self.assertAlmostEqual(res['weekly'][1], -0.0025)

    def test_verdict_rules(self):
        bench = dict(PB1_official=dict(net_return=0.01, sharpe=0.5), EW_basket=dict(net_return=0.02, sharpe=0.4))
        good = dict(valid_weeks=6, net_return=0.05, sharpe=1.0)
        self.assertEqual(ev.verdict(good, bench), 'PASS')
        self.assertEqual(ev.verdict(dict(good, valid_weeks=5), bench), 'INCONCLUSIVE')
        self.assertEqual(ev.verdict(dict(good, sharpe=0.45), bench), 'FAIL')
        self.assertEqual(ev.verdict(dict(good, net_return=0.02), bench), 'FAIL')       # strict inequality
        self.assertEqual(ev.verdict(good, dict(EW_basket=bench['EW_basket'])), 'FAIL')  # missing PB1

    def test_window_helpers(self):
        self.assertEqual(ev.next_monday(datetime(2026, 12, 18, 9, tzinfo=timezone.utc)).date().isoformat(), '2026-12-21')
        self.assertEqual(ev.next_monday(datetime(2026, 12, 21, tzinfo=timezone.utc)).date().isoformat(), '2026-12-28')
        times = ev.decision_times(datetime(2026, 12, 21, tzinfo=timezone.utc), ev.WINDOW_END)
        self.assertEqual(len(times) - 1, 8)
        with self.assertRaises(SystemExit):
            ev.decision_times(datetime(2026, 12, 22, tzinfo=timezone.utc), ev.WINDOW_END)

    def test_bootstrap_deterministic(self):
        x = [0.01, -0.02, 0.03, 0.0, 0.01, 0.02]
        self.assertEqual(ev.bootstrap_p(x), ev.bootstrap_p(x))
        self.assertGreater(ev.bootstrap_p([-0.01] * 6), 0.99)


def _snap_db():
    w = os.environ.get('CRADAR_SNAP002_WORKDIR')
    db = Path(w).parent / 'snap002.db' if w else None
    return db if db and db.is_file() else None


@unittest.skipUnless(_snap_db(), 'needs the CRADAR-SNAPSHOT-002 extract (snap002.db next to CRADAR_SNAP002_WORKDIR)')
class RealSnapshotDryRun(unittest.TestCase):
    def test_pre_window_dry_run_on_snapshot002(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = ev.main(['--db', str(_snap_db()), '--dry-run', '--window-start', '2026-11-16',
                           '--window-end', '2026-12-07', '--skip-db-hash', '--out-dir', tmp,
                           '--binance-dir', str(Path(tmp) / 'bn')], now=NOW)
        self.assertNotIn('overall_verdict', res)
        self.assertTrue(res['point_in_time_check'])
        self.assertEqual(res['weeks'], 3)
        self.assertEqual(res['strategies']['S1_mention_growth']['valid_weeks'], 3)


if __name__ == '__main__':
    unittest.main()
