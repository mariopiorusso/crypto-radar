import datetime as dt
import unittest

from research.stocks_dip import core, run

CAL = [d for d in (dt.date(2024, 1, 1) + dt.timedelta(days=i) for i in range(200)) if d.weekday() < 5]


def series(n, r=1.0, price=10.0):
    closes = [price * r ** i for i in range(n)]
    return CAL[:n], [1.0] + [r] * (n - 1), closes


class Stk001(unittest.TestCase):
    def test_factor(self):
        self.assertEqual(core.pick_factor(1.0, 10.0, 8), (10.0, True))
        self.assertEqual(core.pick_factor(1.0, 10.0, 3), (1.0, False))
        self.assertEqual(core.pick_factor(4.0, 4.01, 10), (4.0, False))
        self.assertEqual(core.pick_factor(1.0, None, 0), (1.0, False))

    def test_spacing_uses_kept_events(self):
        d = dt.date(2024, 1, 1)
        got = core.space_events([d, d + dt.timedelta(40), d + dt.timedelta(70), d + dt.timedelta(130)])
        self.assertEqual(got, [d, d + dt.timedelta(70)])

    def test_cause_and_titles(self):
        self.assertEqual(core.classify([]), "no filing")
        self.assertEqual(core.classify(["9.01", "2.02"]), "earnings")
        self.assertEqual(core.classify(["8.01"]), "other filing")
        self.assertTrue(core.is_officer_or_director("Director, 10% owner"))
        self.assertFalse(core.is_officer_or_director("10% owner, Other"))
        self.assertFalse(core.is_officer_or_director(None))

    def test_trade_hold_and_no_lookahead(self):
        dates, gross, closes = series(100, 1.01)
        t = core.simulate(dates, gross, closes, CAL[5], CAL, 60, lambda d: (False, False))
        self.assertEqual((t["entry"], t["exit"]), (CAL[5], CAL[65]))
        self.assertAlmostEqual(t["ret"], 1.01 ** 60 - 1)
        gross[5] = 0.5  # the entry day's own move is not earned
        self.assertAlmostEqual(core.simulate(dates, gross, closes, CAL[5], CAL, 60, None)["ret"], 1.01 ** 60 - 1)

    def test_trade_too_close_to_the_end_is_not_judged(self):
        dates, gross, closes = series(len(CAL))
        self.assertIsNone(core.simulate(dates, gross, closes, CAL[-10], CAL, 60, None))

    def test_delisting(self):
        dates, gross, closes = series(30)
        for info, want in (((False, True), 0.0), ((False, False), -0.3)):
            t = core.simulate(dates, gross, closes, CAL[5], CAL, 60, lambda d, i=info: i)
            self.assertTrue(t["delisted"])
            self.assertAlmostEqual(t["ret"], want)
            self.assertEqual(t["exit"], CAL[65])
        self.assertEqual(core.delisting_return(4.0, 0.3, True, True), -1.0)
        self.assertEqual(core.delisting_return(0.5, 0.9, False, True), -1.0)

    def test_bootstrap_direction_and_holm(self):
        up = [(CAL[i], 0.02 + 0.001 * (i % 3)) for i in range(140)]
        noise = [(CAL[i], 0.05 * (-1) ** i) for i in range(140)]
        self.assertLess(core.month_bootstrap(up, 500)[0], 0.01)
        self.assertGreater(core.month_bootstrap(noise, 500)[0], 0.1)
        self.assertGreater(core.month_bootstrap([(d, -x) for d, x in up], 500)[0], 0.9)
        h = core.holm({"a": 0.01, "b": 0.04, "c": 0.03})
        self.assertAlmostEqual(h["a"], 0.03)
        self.assertAlmostEqual(h["b"], 0.06)

    def test_sleeve_accounting(self):
        dates, gross, closes = series(100, 1.01)
        t = core.simulate(dates, gross, closes, CAL[5], CAL, 60, None)
        t["s"] = "X"
        rets, expo, n = core.sleeve([t], CAL, 0.0)
        nav = 1.0
        for r in rets:
            nav *= 1 + r
        self.assertEqual(n, 1)
        self.assertAlmostEqual(nav, 0.95 + 0.05 * 1.01 ** 60)
        self.assertEqual(expo[4], 0)
        self.assertEqual(expo[70], 0)

    def test_sleeve_slot_limit(self):
        dates, gross, closes = series(100)
        ts = [dict(core.simulate(dates, gross, closes, CAL[5], CAL, 60, None), s=str(i)) for i in range(30)]
        rets, expo, n = core.sleeve(ts, CAL, 0.0)
        self.assertEqual(n, 20)
        self.assertLessEqual(max(expo), 1.0 + 1e-9)

    def test_costs_tax_drawdown(self):
        self.assertAlmostEqual(core.net(0.0, 0.01), 0.995 ** 2 - 1)
        days = [dt.date(2024, 12, 31), dt.date(2025, 1, 2)]
        self.assertAlmostEqual(core.after_tax([0.1, 0.0], days, 0.31, True), 1.069)
        self.assertAlmostEqual(core.after_tax([-0.1, 0.1 / 0.9], days, 0.31, True), 1.0)
        self.assertAlmostEqual(core.max_drawdown([0.1, -0.5, 0.2]), 0.5)
        self.assertEqual(len(core.drop_best(list(range(200)))), 198)


    def test_verdict_needs_interval_above_zero(self):
        r = {"trades": 150, "excess": 0.05, "excess_ci95": (0.01, 0.1), "excess_half1": 0.1, "excess_half2": 0.1,
             "excess_stress": 0.04, "excess_without_best": 0.03,
             "sleeve": {"sharpe": 1, "mix_sharpe": 0.5, "drawdown": 0.1, "spy_drawdown": 0.2}}
        self.assertEqual(run.verdict(r, 0.01)[0], "PASS")
        self.assertEqual(run.verdict({**r, "excess_ci95": (-0.01, 0.1)}, 0.01)[0], "FAIL")
        self.assertEqual(run.verdict({**r, "trades": 99}, 0.01)[0], "INCONCLUSIVE")

    def test_plan_is_unchanged(self):
        self.assertEqual(len(run.check_plan()), 64)


if __name__ == "__main__":
    unittest.main()
