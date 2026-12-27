"""DEV-037 exposure-mix engine: synthetic tests only (no network).

Gated real-data check: runs only if data/dev037/raw/coinmetrics_api_priceusd.json exists.
"""
import datetime as dt
import hashlib
import pathlib
import unittest

from research.exposure_mix import core, run

D = dt.date
ROOT = pathlib.Path(__file__).resolve().parents[1]


def flat_prices(start, n, p=100.0):
    return {start + dt.timedelta(days=i): p for i in range(n)}


class TestSimulate(unittest.TestCase):
    def test_flat_price_only_costs(self):
        pr = flat_prices(D(2020, 1, 1), 100)
        sim = core.simulate(pr, 0.5, D(2020, 1, 1), D(2020, 4, 9), cost=0.002)
        # buy 0.5 and sell 0.5 at the end; month-end rebalances trade ~0 on flat prices
        # entry buy 0.5 and exit sell ~0.5 cost about 0.002 in total; month-end trades are tiny
        self.assertAlmostEqual(sim["navs"][-1][1], 0.998, places=4)
        self.assertLess(sim["navs"][-1][1], 1.0)

    def test_full_weight_matches_buy_and_hold(self):
        pr = {D(2020, 1, 1) + dt.timedelta(days=i): 100.0 * (1.01 ** i) for i in range(90)}
        sim = core.simulate(pr, 1.0, D(2020, 1, 1), D(2020, 3, 30), cost=0.0)
        self.assertAlmostEqual(sim["navs"][-1][1], pr[D(2020, 3, 30)] / 100.0, places=9)

    def test_rebalance_restores_weight_after_cost(self):
        start = D(2021, 1, 1)
        pr = {start + dt.timedelta(days=i): 100.0 * (1 + 0.02 * i) for i in range(60)}
        w = 0.3
        sim = core.simulate(pr, w, start, D(2021, 3, 1), cost=0.002)
        # reconstruct the weight right after the Jan-31 rebalance from the NAV path is indirect;
        # instead re-run to Jan-31 and check the post-trade weight via a tiny next-day move
        navs = dict(sim["navs"])
        p31, p_feb1 = pr[D(2021, 1, 31)], pr[D(2021, 2, 1)]
        r_btc = p_feb1 / p31 - 1
        r_nav = navs[D(2021, 2, 1)] / navs[D(2021, 1, 31)] - 1
        self.assertAlmostEqual(r_nav, w * r_btc, places=9)

    def test_constant_weight_no_lookahead(self):
        start = D(2020, 1, 1)
        pr = {start + dt.timedelta(days=i): 100.0 + (i % 7) for i in range(120)}
        a = core.simulate(pr, 0.4, start, D(2020, 4, 29))["navs"]
        pr2 = dict(pr)
        pr2[D(2020, 4, 29)] = 1000.0  # change only the last price
        b = core.simulate(pr2, 0.4, start, D(2020, 4, 29))["navs"]
        self.assertEqual(a[:-1], b[:-1])

    def test_missing_day_refused(self):
        pr = flat_prices(D(2020, 1, 1), 40)
        del pr[D(2020, 1, 15)]
        with self.assertRaises(ValueError):
            core.simulate(pr, 0.5, D(2020, 1, 1), D(2020, 2, 9))


class TestMetrics(unittest.TestCase):
    def test_drawdown_and_worst_12m(self):
        start = D(2018, 1, 1)
        navs = []
        for i in range(800):
            d = start + dt.timedelta(days=i)
            v = 1.0 if i < 100 else (0.5 if i < 500 else 1.5)
            navs.append((d, v))
        m = core.metrics(navs)
        self.assertAlmostEqual(m["max_drawdown"], -0.5)
        self.assertEqual(m["mdd_trough_day"], (start + dt.timedelta(days=100)).isoformat())
        self.assertAlmostEqual(m["worst_12m"], -0.5)

    def test_largest_within(self):
        rows = [{"w": 0.1, "max_drawdown": -0.1}, {"w": 0.2, "max_drawdown": -0.19},
                {"w": 0.3, "max_drawdown": -0.29}, {"w": 0.4, "max_drawdown": -0.41}]
        self.assertEqual(core.largest_within(rows, 0.20), 0.2)
        self.assertEqual(core.largest_within(rows, 0.30), 0.3)
        self.assertEqual(core.largest_within(rows, 0.40), 0.3)
        self.assertIsNone(core.largest_within(rows, 0.05))

    def test_mix_drawdown_shallower_than_full(self):
        start = D(2019, 1, 1)
        pr = {start + dt.timedelta(days=i): 100.0 * (0.995 ** i if i < 200 else 0.995 ** 200) for i in range(400)}
        dd = {w: core.metrics(core.simulate(pr, w, start, start + dt.timedelta(days=399))["navs"])["max_drawdown"]
              for w in (0.2, 0.5, 1.0)}
        self.assertGreater(dd[0.2], dd[0.5])
        self.assertGreater(dd[0.5], dd[1.0])


class TestPlan(unittest.TestCase):
    def test_plan_hash_matches_record(self):
        self.assertEqual(run.plan_digest(), (ROOT / "docs/prereg/dev-037-plan.sha256").read_text().split()[0])

    def test_plan_grid(self):
        plan, _ = run.verify_plan()
        self.assertEqual(plan["portfolios"]["weights"], [round(0.1 * k, 1) for k in range(1, 11)])
        self.assertEqual(plan["limits"]["drawdown_limits"], [0.2, 0.3, 0.4])


@unittest.skipUnless(run.RAW.exists(), "real price file not downloaded")
class TestRealData(unittest.TestCase):
    def test_output_matches_recomputation(self):
        out = run.OUT
        if not out.exists():
            self.skipTest("exposure JSON not produced yet")
        import json
        res = json.loads(out.read_text("utf-8"))
        self.assertEqual(res["price_file_sha256"], hashlib.sha256(run.RAW.read_bytes()).hexdigest())
        prices = run.load_prices(run.RAW)
        row = res["windows"]["primary_full"]["rows"][-1]
        sim = core.simulate(prices, 1.0, D(2010, 7, 31), D(2026, 11, 30))
        self.assertAlmostEqual(core.metrics(sim["navs"])["max_drawdown"], row["max_drawdown"], places=12)


if __name__ == "__main__":
    unittest.main()
