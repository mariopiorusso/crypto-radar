"""DEV-041 calendar study: unit tests on synthetic data only (python -m unittest)."""
import datetime as dt
import math
import random
import unittest

from research.calendar_study import core

D = dt.date


def flat_prices(start, end, p=100.0):
    return {d: p for d in core.days(start, end)}


class CasesTest(unittest.TestCase):
    def test_s1_s2_cases_use_exact_closes(self):
        pr = flat_prices(D(2019, 12, 1), D(2020, 5, 31))
        pr[D(2020, 1, 31)] = 110.0
        pr[D(2020, 4, 29)] = 120.0
        pr[D(2020, 4, 1)] = 80.0
        self.assertAlmostEqual(core.s1_case(pr, 2020), 0.10)
        after, before = core.s2_parts(pr, 2020)
        self.assertAlmostEqual(after, 0.20)
        self.assertAlmostEqual(before, 0.25)

    def test_overlapping_mean_constant_growth(self):
        g = 0.001
        start = D(2020, 1, 1)
        pr = {start - core.DAY + dt.timedelta(days=i): math.exp(g * i) for i in range(400)}
        m = core.overlapping_mean(pr, start, D(2020, 12, 31), 31)
        self.assertAlmostEqual(m, math.exp(31 * g) - 1, places=12)

    def test_log_returns_labels_by_day(self):
        pr = {D(2021, 3, 1): 1.0, D(2021, 3, 2): math.e}
        self.assertEqual(core.log_returns(pr, D(2021, 3, 2), D(2021, 3, 2)), [(D(2021, 3, 2), 1.0)])


class BootstrapTest(unittest.TestCase):
    def test_block_starts_cover_n(self):
        rng = random.Random(1)
        for n, b in ((8, 2), (7, 2), (100, 30), (31, 30)):
            bl = core.block_starts(n, b, rng)
            self.assertEqual(sum(k for _, k in bl), n)
            self.assertTrue(all(0 <= s and s + k <= n for s, k in bl))

    def test_mean_test_zero_and_strong(self):
        rng = random.Random(3)
        strong = [1.0 + rng.gauss(0, 0.01) for _ in range(8)]
        r = core.mean_test(strong, 2, 2000, 7)
        self.assertLess(r["p"], 0.01)
        self.assertAlmostEqual(r["mde80"], core.Z_MDE * r["se"])
        sym = [1.0, -1.0] * 4
        self.assertGreater(core.mean_test(sym, 2, 2000, 7)["p"], 0.5)

    def test_joint_test_detects_group_shift_and_not_noise(self):
        rng = random.Random(5)
        labels = [i % 7 for i in range(1400)]
        noise = [rng.gauss(0, 1) for _ in labels]
        self.assertGreater(core.joint_test(labels, noise, 7, 30, 500, 1)["p"], 0.01)
        shifted = [v + (2.0 if g == 3 else 0.0) for g, v in zip(labels, noise)]
        r = core.joint_test(labels, shifted, 7, 30, 500, 1)
        self.assertLess(r["p"], 0.01)
        self.assertEqual(max(range(7), key=lambda k: r["means"][k]), 3)

    def test_group_prefix_matches_direct(self):
        labels, vals = [0, 1, 2, 0, 1, 2, 0], [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
        gp = core.GroupPrefix(labels, vals, 3)
        s, c = gp.resample([(0, 7)])
        self.assertEqual(c, [3, 2, 2])
        self.assertEqual(s, [12.0, 7.0, 9.0])

    def test_holm(self):
        h = core.holm({"a": 0.01, "b": 0.04, "c": 0.03, "d": 0.5})
        self.assertAlmostEqual(h["a"], 0.04)
        self.assertAlmostEqual(h["c"], 0.09)
        self.assertAlmostEqual(h["b"], 0.09)
        self.assertAlmostEqual(h["d"], 0.5)


class RuleAndSimTest(unittest.TestCase):
    def test_held_days(self):
        s1 = core.held_fn("S1", 1.0)
        self.assertTrue(s1(D(2020, 1, 31)) and not s1(D(2019, 12, 31)) and not s1(D(2020, 2, 1)))
        self.assertTrue(core.held_fn("S1", -1.0)(D(2020, 2, 1)))
        s2p, s2n = core.held_fn("S2", 1.0), core.held_fn("S2", -1.0)
        self.assertTrue(s2p(D(2020, 4, 16)) and s2p(D(2020, 4, 29)) and not s2p(D(2020, 4, 15)))
        self.assertTrue(s2n(D(2020, 4, 2)) and s2n(D(2020, 4, 15)) and not s2n(D(2020, 4, 16)))
        self.assertEqual(sum(s2p(d) for d in core.days(D(2020, 1, 1), D(2020, 12, 31))), 14)
        self.assertTrue(core.held_fn("S3", 0)(D(2026, 12, 28)))  # a Monday

    def test_rule_return_and_cost_exact(self):
        pr = flat_prices(D(2019, 12, 1), D(2020, 3, 31))
        for d in core.days(D(2020, 1, 1), D(2020, 3, 31)):
            pr[d] = 110.0 if d >= D(2020, 1, 31) else 100.0
        pr[D(2020, 1, 31)] = 120.0
        sim = core.simulate(pr, D(2020, 1, 1), D(2020, 3, 31), held=core.held_fn("S1", 1.0))
        # buy at the 31 Dec close (100), sell at the 31 Jan close (120): one round trip
        expect = (1 - core.SIDE_COST) / (1 + core.SIDE_COST) * 1.2 - 1
        self.assertAlmostEqual(sim["navs"][-1][1] - 1, expect, places=12)
        self.assertEqual(sim["trades"], 2)
        self.assertAlmostEqual(sim["share_held"], 31 / 91)

    def test_tax_with_loss_carry(self):
        pr = flat_prices(D(2019, 12, 31), D(2021, 2, 28))
        pr[D(2020, 1, 31)] = 50.0     # first January: lose half
        pr[D(2021, 1, 31)] = 150.0    # second January: +50% from 100
        held = core.held_fn("S1", 1.0)
        pre = core.simulate(pr, D(2020, 1, 1), D(2021, 2, 28), held=held, side=0.0)
        post = core.simulate(pr, D(2020, 1, 1), D(2021, 2, 28), held=held, side=0.0, tax_rate=0.31)
        self.assertAlmostEqual(pre["navs"][-1][1], 0.75)
        # gain in year 2 = 0.25, fully offset by the 0.5 carried loss: no tax
        self.assertAlmostEqual(post["tax_paid"], 0.0)
        pr[D(2021, 1, 31)] = 300.0
        post = core.simulate(pr, D(2020, 1, 1), D(2021, 2, 28), held=held, side=0.0, tax_rate=0.31)
        # NAV 0.5 triples: realised gain 1.0, minus the 0.5 carried loss -> 0.5 taxable
        self.assertAlmostEqual(post["tax_paid"], 0.31 * (1.0 - 0.5))

    def test_mix_matches_weight_without_moves(self):
        pr = flat_prices(D(2019, 12, 31), D(2020, 6, 30))
        sim = core.simulate(pr, D(2020, 1, 1), D(2020, 6, 30), mix_w=0.25)
        self.assertAlmostEqual(sim["navs"][-1][1], 1 - 0.25 * core.SIDE_COST * 2, places=6)

    def test_drawdown_years_and_limit(self):
        self.assertAlmostEqual(core.max_drawdown([1, 2, 1, 3]), 0.5)
        navs = [(D(2019, 12, 31), 1.0), (D(2020, 12, 31), 1.1), (D(2021, 6, 1), 0.99)]
        y = core.year_returns(navs)
        self.assertAlmostEqual(y["2020"], 0.1)
        self.assertAlmostEqual(y["2021"], -0.1)
        self.assertEqual(core.chance_dd_over([0.0] * 100, 0.3, 200, 30, 50, 1), 0.0)
        self.assertEqual(core.chance_dd_over([-0.05] * 100, 0.3, 200, 30, 50, 1), 1.0)


class RunnerSmokeTest(unittest.TestCase):
    """The runner's window statistics, comparisons and verdicts on a synthetic random walk."""

    def test_runner_pipeline_on_synthetic_walk(self):
        from research.calendar_study import run
        old = (run.B_P, run.B_CI)
        run.B_P, run.B_CI = 200, 50
        try:
            rng = random.Random(11)
            p, pr = 100.0, {}
            for d in core.days(D(2011, 12, 1), D(2026, 12, 26)):
                p *= math.exp(rng.gauss(0.0005, 0.03))
                pr[d] = p
            s, e, ys = run.WINDOWS["discovery"]
            disc = run.window_stats(pr, s, e, ys, 1)
            self.assertEqual(disc["S1"]["n"], 7)
            self.assertEqual(disc["S2"]["n"], 7)
            self.assertIn(disc["S3"]["best"], run.WEEKDAYS)
            self.assertIn(disc["S4"]["best"], run.MONTHS)
            s, e, ys = run.WINDOWS["confirmation"]
            conf = run.window_stats(pr, s, e, ys, 2, ci=True)
            self.assertEqual(conf["S1"]["n"], 8)
            self.assertEqual(conf["n_daily_returns"], (e - s).days + 1)
            comp = {t: run.compare(pr, s, e, t, run.rule_param(t, disc), i, t == "S4")
                    for i, t in enumerate(run.TESTS)}
            self.assertGreater(comp["S3"]["rule_pre_tax"]["trades_per_year"], 100)  # 52 round trips
            self.assertIn("rule_after_tax", comp["S4"])
            v = run.verdicts(disc, conf, comp)
            self.assertEqual(set(v), set(run.TESTS))
            for t in run.TESTS:
                self.assertIn(v[t]["verdict"], ("PASS", "FAIL", "INCONCLUSIVE"))
        finally:
            run.B_P, run.B_CI = old


if __name__ == "__main__":
    unittest.main()
