import unittest

try:
    import numpy as np
    from research.fund_mix.core import block_index, largest_fund, shift_growth, simulate
    from research.fund_mix import run
except ImportError:  # numpy is not in the pinned requirements
    np = None


@unittest.skipIf(np is None, "numpy not installed")
class FundMix(unittest.TestCase):
    def test_blocks_are_consecutive_and_inside(self):
        i = block_index(60, 8, 50, 20, np.random.default_rng(1))
        self.assertEqual(i.shape, (50, 20))
        self.assertTrue(((i >= 0) & (i < 60)).all())
        self.assertTrue((np.diff(i[:, :8], axis=1) == 1).all())

    def test_buy_and_hold_and_fall(self):
        end, dd = simulate(np.array([[.1, -.5, .2]]), np.zeros((1, 3)), 1, 0, cost=0)
        self.assertAlmostEqual(end[0], 1.1 * .5 * 1.2)
        self.assertAlmostEqual(dd[0], .5)

    def test_rebalance_sells_the_winner(self):
        r = np.array([[1.0, 0, 0, 0, -.5]])
        end, _ = simulate(r, np.zeros((1, 5)), .5, 0, cost=0)
        self.assertAlmostEqual(end[0], 1.5 * .75)

    def test_tax_on_gain_only(self):
        up, down, z = np.array([[.5]]), np.array([[-.5]]), np.zeros((1, 1))
        self.assertAlmostEqual(simulate(up, z, 1, 0, cost=0, tax_fund=.35)[0][0], 1.325)
        self.assertAlmostEqual(simulate(down, z, 1, 0, cost=0, tax_fund=.35)[0][0], .5)
        self.assertAlmostEqual(simulate(down, up, .5, .5, cost=0, tax_fund=.35, tax_btc=.31)[0][0], .25 + .75 - .0775)

    def test_btc_losses_carry_forward(self):
        # 100 -> 50, rebalanced back to 50% (buys), then +100%: gain is net of nothing sold at a loss
        rb = np.array([[-.5, 0, 0, 0, 1.0]])
        end, _ = simulate(np.zeros((1, 5)), rb, 0, .5, cost=0, tax_btc=.31)
        value, basis = .75, .5 + .125
        self.assertAlmostEqual(end[0], .375 + value - .31 * (value - basis))

    def test_zero_growth(self):
        r = shift_growth(np.array([.1, -.02, .3]), to_zero=True)
        self.assertAlmostEqual(np.prod(1 + r), 1)

    def test_largest_fund_stops_at_first_break(self):
        self.assertEqual(largest_fund({(0, 5): True, (5, 5): True, (10, 5): False, (15, 5): True}, 5), 5)
        self.assertIsNone(largest_fund({(0, 5): False}, 5))

    def test_total_return_and_duplicate_dividends(self):
        tr = run.total_return({"2020-01-01": 100, "2020-01-02": 99}, {"2020-01-01": 0.0, "2020-01-02": 1.0, "2020-01-10": 1.0})
        self.assertAlmostEqual(tr["2020-01-02"], .9985)

    def test_weekly_uses_last_close_and_refuses_gaps(self):
        d, r = run.weekly({"2020-01-02": 10, "2020-01-10": 11}, "2020-01-03", "2020-01-10")
        self.assertEqual(d, ["2020-01-10"])
        self.assertAlmostEqual(r[0], .1)
        with self.assertRaises(ValueError):
            run.weekly({"2020-01-02": 10}, "2020-01-03", "2020-01-10")


if __name__ == "__main__":
    unittest.main()
