"""Synthetic checks for research/scanner_scores/score_study.py (no snapshot data)."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from research.scanner_scores import score_study as s


def make_db(path, signal=True, seed=1):
    rng = np.random.default_rng(seed)
    times = pd.date_range('2026-10-01T00:00Z', '2026-12-09T16:00Z', freq='10min')
    coins = ['bitcoin'] + [f'c{i}' for i in range(24)]
    m, ce = [], []
    for c in coins:
        px = 100.0
        score = rng.uniform(0, 100, len(times))
        # score persists for 6 h blocks so it can be sampled hourly
        score = np.repeat(score[::36], 36)[:len(times)]
        for i, t in enumerate(times):
            drift = (score[i] - 50) * 2e-5 if signal else 0.0
            px *= 1 + drift + rng.normal(0, 0.002)
            iso = t.isoformat()
            m.append((iso, c, px))
            if c != 'bitcoin':
                ce.append((iso, c, float(score[i]), 'candidate' if score[i] >= 45 else 'rejected'))
    con = sqlite3.connect(path)
    con.execute('CREATE TABLE market_observations (ts TEXT, coin_id TEXT, price REAL)')
    con.execute('CREATE TABLE candidate_evaluations (market_ts TEXT, coin_id TEXT, pre_score REAL, decision TEXT)')
    con.execute('CREATE TABLE assessments (ts TEXT, coin_id TEXT, surge_score INTEGER, confidence REAL, assessment_kind TEXT)')
    con.executemany('INSERT INTO market_observations VALUES (?,?,?)', m)
    con.executemany('INSERT INTO candidate_evaluations VALUES (?,?,?,?)', ce)
    a = [(times[i].isoformat(), f'c{i % 24}', int(rng.integers(0, 100)), 0.5, 'ai') for i in range(0, len(times), 50)]
    con.executemany('INSERT INTO assessments VALUES (?,?,?,?,?)', a)
    con.commit()
    con.close()


class ScoreStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.sig, cls.null = Path(cls.tmp.name, 'sig.db'), Path(cls.tmp.name, 'null.db')
        make_db(cls.sig, True)
        make_db(cls.null, False, seed=2)
        cls.r_sig = s.run(str(cls.sig), None)
        cls.r_null = s.run(str(cls.null), None)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_planted_signal_is_found(self):
        te = self.r_sig['periods']['test']
        self.assertGreater(te['ic'][24]['ic'], 0.2)
        q = te['quintiles_24h']
        self.assertGreater(q['Q5']['mean_excess_pct'], q['Q1']['mean_excess_pct'])
        self.assertEqual(self.r_sig['verdict']['result'], 'PASS')

    def test_no_signal_fails(self):
        self.assertLess(abs(self.r_null['periods']['test']['ic'][24]['ic']), 0.1)
        self.assertEqual(self.r_null['verdict']['result'], 'FAIL')

    def test_costs_reduce_net(self):
        b = self.r_null['periods']['test']['daily_books']
        lo = b['net_low_0.2pct']['top_quintile']['mean_daily_pct']
        hi = b['net_stressed_1.0pct']['top_quintile']['mean_daily_pct']
        self.assertAlmostEqual(lo - hi, 0.8, places=2)

    def test_train_trades_finish_before_train_end(self):
        t = np.array([(s.TRAIN_END - pd.Timedelta(hours=23)).value])
        self.assertFalse(s.period_mask(t, 24, 'train')[0])
        self.assertTrue(s.period_mask(t - pd.Timedelta(hours=2).value, 24, 'train')[0])

    def test_entry_strictly_after(self):
        ts = np.array([0, 10, 20], dtype='int64')
        self.assertEqual(s.first_after(ts, np.array([10]), 15)[0], 2)

    def test_plan_hash(self):
        plan = Path(s.__file__).resolve().parents[2] / 'docs/prereg/scanner-scores-plan.json'
        self.assertEqual(s.check_plan(plan), s.PLAN_SHA)

    def test_ai_surge_reported(self):
        self.assertGreater(self.r_sig['periods']['all']['ai_surge']['assessments'], 100)


if __name__ == '__main__':
    unittest.main()
