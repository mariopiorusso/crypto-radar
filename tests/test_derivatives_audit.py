"""DEV-021: the audit re-derives every verdict of the single test run and catches tampering."""
import copy
import json
import unittest

from research.derivatives_test import audit as au


def load():
    return (json.loads(au.RESULTS.read_text(encoding='utf-8')),
            json.loads(au.MANIFEST.read_text(encoding='utf-8')),
            au.PLAN.read_bytes())


class CommittedRunTests(unittest.TestCase):
    def test_committed_results_pass_audit(self):
        rep = au.audit(*load())
        self.assertTrue(rep['ok'], rep['problems'])
        self.assertEqual(rep['plan_sha256'], au.PLAN_SHA256)

    def test_scope_verdicts(self):
        v = au.audit(*load())['verdicts']
        self.assertEqual({h: v[h]['verdict'] for h in v},
                         {'H1_funding_neg_extreme': 'FAIL', 'H2_oi_price_up': 'FAIL', 'H4_top3_72h_gainer': 'FAIL',
                          'H3_large_taker_buy': 'DEFERRED', 'H5_flow_and_position': 'DEFERRED'})
        self.assertEqual(v['H3_large_taker_buy']['holm']['p'], 1.0)

    def test_data_budget(self):
        d = au.audit(*load())['data']
        self.assertTrue(d['within_cap'])
        self.assertLessEqual(d['downloaded_bytes'], 2 * 10 ** 9)
        self.assertEqual(d['datasets'], ['um_fundingRate', 'um_klines_5m', 'um_metrics'])


class TamperTests(unittest.TestCase):
    def test_wrong_plan_bytes(self):
        r, m, p = load()
        self.assertFalse(au.audit(r, m, p + b' ')['ok'])

    def test_flipped_verdict(self):
        r, m, p = load()
        r = copy.deepcopy(r)
        r['results']['H2_oi_price_up']['verdict'] = 'PASS'
        self.assertFalse(au.audit(r, m, p)['ok'])

    def test_changed_bench_call(self):
        r, m, p = load()
        r = copy.deepcopy(r)
        r['bench_call']['seed'] = 8
        self.assertFalse(au.audit(r, m, p)['ok'])

    def test_over_cap_or_aggtrades(self):
        r, m, p = load()
        m2 = copy.deepcopy(m)
        m2['total_downloaded_bytes'] = 2 * 10 ** 9 + 1
        self.assertFalse(au.audit(r, m2, p)['ok'])
        m3 = copy.deepcopy(m)
        m3['datasets']['um_aggTrades'] = {}
        self.assertFalse(au.audit(r, m3, p)['ok'])

    def test_criterion_value_inconsistent_with_holds(self):
        r, m, p = load()
        r = copy.deepcopy(r)
        r['results']['H1_funding_neg_extreme']['criteria']['C1']['raw'] = 0.01   # would make C1 hold
        self.assertFalse(au.audit(r, m, p)['ok'])


class HolmTests(unittest.TestCase):
    def test_thresholds_and_stop(self):
        h = au.holm({'a': 0.004, 'b': 0.006, 'c': 0.001, 'd': 1.0, 'e': 1.0})
        self.assertAlmostEqual(h['c']['threshold'], 0.005)
        self.assertTrue(h['c']['significant'])
        self.assertTrue(h['a']['significant'])        # 0.004 <= 0.025/4
        self.assertTrue(h['b']['significant'])        # 0.006 <= 0.025/3
        self.assertFalse(h['d']['significant'])

    def test_regime(self):
        self.assertTrue(au.regime_ok({'2025-08': 0.06, '2025-09': -0.05}, '2026-11'))
        self.assertFalse(au.regime_ok({'2025-08': 0.06, '2026-10': -0.2}, '2026-08'))


if __name__ == '__main__':
    unittest.main()
