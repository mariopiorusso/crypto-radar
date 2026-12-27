import datetime as dt
import unittest

from research.stocks_dip import insiders

CAL = [d for d in (dt.date(2024, 1, 1) + dt.timedelta(days=i) for i in range(400)) if d.weekday() < 5]


def day(n):
    return dt.date(2024, 1, 1) + dt.timedelta(n)


class Stk002(unittest.TestCase):
    def test_three_different_insiders_within_30_days(self):
        self.assertEqual(insiders.signals([(day(0), "a"), (day(10), "b"), (day(29), "c")]), [day(29)])
        self.assertEqual(insiders.signals([(day(0), "a"), (day(10), "b"), (day(30), "c")]), [])
        self.assertEqual(insiders.signals([(day(0), "a"), (day(1), "a"), (day(2), "b")]), [])

    def test_signal_does_not_use_later_filings(self):
        self.assertEqual(insiders.signals([(day(0), "a"), (day(1), "b"), (day(5), "c"), (day(6), "d")]), [day(5), day(6)])

    def test_follow_ticker_change(self):
        old = (CAL[:50], [1.0] * 50, [10.0] * 50)
        new = (CAL[50:200], [1.0] * 150, [11.0] * 150)
        far = (CAL[50:200], [1.0] * 150, [30.0] * 150)
        d, g, c = insiders.follow({"OLD": old, "NEW": new}, "OLD", ["NEW", "OLD"], CAL, CAL[100])
        self.assertEqual((len(d), c[50]), (200, 11.0))
        self.assertAlmostEqual(g[50], 1.1)
        self.assertEqual(insiders.follow({"OLD": old, "NEW": far}, "OLD", ["NEW"], CAL, CAL[100]), old)

    def test_trade_enters_the_day_after_and_blocks_overlap(self):
        n = len(CAL)
        flat = (CAL, [1.0] + [1.001] * (n - 1), [10.0] * n)
        bars = {"SPY": flat, "IWM": flat, "X": flat}
        sig = [(CAL[70], "1", "X"), (CAL[75], "1", "X")]
        t, skipped = insiders.make_trades(CAL, bars, {"1": []}, {"1": {"X"}}, sig, (CAL[0], CAL[-1]))
        self.assertEqual(len(t), 1)
        self.assertEqual((t[0]["entry"], t[0]["exit"]), (CAL[71], CAL[191]))
        self.assertAlmostEqual(t[0]["ret"], t[0]["spy"])
        self.assertEqual(skipped, {"already held": 1})

    def test_verdict(self):
        s = {"sharpe": 1, "mix_sharpe": 0.5, "drawdown": 0.1, "spy_drawdown": 0.2}
        r = {"trades": 150, "excess": 0.05, "p": 0.01, "excess_ci95": (0.01, 0.1), "excess_half1": 0.1,
             "excess_half2": 0.1, "excess_stress": 0.04, "excess_without_best": 0.03, "sleeve": s}
        good = {"deciding": r, "later_1": {"excess": 0.01}, "later_2": {"excess": 0.01}}
        self.assertEqual(insiders.verdict(good)[0], "PASS")
        self.assertEqual(insiders.verdict({**good, "later_2": {"excess": -0.01}})[0], "FAIL")
        self.assertEqual(insiders.verdict({**good, "deciding": {**r, "trades": 99}})[0], "INCONCLUSIVE")


if __name__ == "__main__":
    unittest.main()
