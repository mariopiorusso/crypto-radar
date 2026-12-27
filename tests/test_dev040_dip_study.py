"""DEV-040 buy-the-dip engine: synthetic-data unit tests (standard library unittest)."""
import datetime as dt
import json
import pathlib
import struct
import unittest

from research.dip_study import core
from research.dip_study.gpr import read_dta118

D = dt.date
DAY = dt.timedelta(days=1)
ROOT = pathlib.Path(__file__).resolve().parents[1]


def flat_prices(start, end, value=100.0):
    return {d: value for d in core.daterange(start, end)}


class SignalTests(unittest.TestCase):
    def test_dip_threshold_inclusive(self):
        p = flat_prices(D(2022, 1, 1), D(2022, 2, 1))
        p[D(2022, 1, 15)] = 90.0  # exactly -10% vs 2022-01-08
        p[D(2022, 1, 20)] = 90.01
        self.assertTrue(core.is_dip(p, D(2022, 1, 15)))
        self.assertFalse(core.is_dip(p, D(2022, 1, 20)))
        self.assertFalse(core.is_dip(p, D(2022, 1, 3)))  # no price 7 days earlier

    def test_fear_greed_uses_same_day_value(self):
        fng = {D(2022, 1, 10): 20, D(2022, 1, 11): 50}
        self.assertTrue(core.fg_ok(fng, D(2022, 1, 10)))
        self.assertFalse(core.fg_ok(fng, D(2022, 1, 11)))
        self.assertFalse(core.fg_ok(fng, D(2022, 1, 12)))  # missing -> false

    def test_funding_window_excludes_settlement_at_close(self):
        d = D(2022, 1, 10)
        close = core.close_ms(d)
        h8 = 8 * 3600 * 1000
        times = [close - k * h8 for k in range(9, 0, -1)] + [close]
        rates = [0.0001] * 9 + [-1.0]  # the settlement at the close must not count
        self.assertAlmostEqual(core.funding_mean(times, rates, d), 0.0001)
        rates2 = [-0.0001] * 9 + [1.0]
        self.assertTrue(core.funding_negative(times, rates2, d))
        self.assertIsNone(core.funding_mean(times[-4:], rates[-4:], d))  # too few settlements

    def test_gpr_lag(self):
        # 2026-12-21 is a Monday
        self.assertEqual(core.gpr_latest_day(D(2026, 12, 21)), D(2026, 12, 13))  # M = 12-14
        self.assertEqual(core.gpr_latest_day(D(2026, 12, 22)), D(2026, 12, 20))  # M = 12-21
        self.assertEqual(core.gpr_latest_day(D(2026, 12, 27)), D(2026, 12, 20))
        for d in core.daterange(D(2020, 1, 1), D(2020, 3, 1)):
            lag = (d - core.gpr_latest_day(d)).days
            self.assertTrue(2 <= lag <= 8, (d, lag))

    def test_gpr_high_uses_only_past(self):
        gpr = {d: 100.0 for d in core.daterange(D(2020, 1, 1), D(2021, 6, 30))}
        for d in core.daterange(D(2021, 6, 1), D(2021, 6, 7)):
            gpr[d] = 300.0
        g7 = core.g7_series(gpr)
        self.assertTrue(core.gpr_high(g7, D(2021, 6, 9)))   # A = 2021-06-06 (Sunday before Mon 06-07)
        self.assertFalse(core.gpr_high(g7, D(2021, 6, 7)))  # A = 2021-05-30, before the spike
        late = dict(gpr)
        late[D(2021, 6, 8)] = 1e9  # a value after A must not change the decision
        self.assertTrue(core.gpr_high(core.g7_series(late), D(2021, 6, 9)))

    def test_year_end(self):
        self.assertFalse(core.in_year_end(D(2022, 11, 14)))
        self.assertTrue(core.in_year_end(D(2022, 11, 15)))
        self.assertTrue(core.in_year_end(D(2022, 12, 31)))
        self.assertFalse(core.in_year_end(D(2023, 1, 1)))

    def test_percentile_linear(self):
        self.assertAlmostEqual(core.percentile_linear([1, 2, 3, 4, 5], 0.95), 4.8)


class TradeTests(unittest.TestCase):
    def setUp(self):
        self.start, self.end = D(2022, 1, 1), D(2022, 3, 31)
        self.p = {d: 100.0 * (1.01 ** i) for i, d in enumerate(core.daterange(D(2021, 12, 1), D(2022, 4, 30)))}

    def test_no_overlap_and_timing(self):
        tr = core.run_trades(self.p, lambda d: True, self.start, self.end)
        self.assertEqual(tr[0]["signal"], "2022-01-01")
        self.assertEqual(tr[0]["entry"], "2022-01-02")
        self.assertEqual(tr[0]["exit"], "2022-01-16")
        self.assertEqual(tr[1]["signal"], "2022-01-16")  # next signal considered is the exit day
        for a, b in zip(tr, tr[1:]):
            self.assertGreater(b["entry"], a["exit"])
        self.assertLessEqual(tr[-1]["exit"], "2022-03-31")
        self.assertAlmostEqual(tr[0]["gross"], 1.01 ** 14 - 1)
        self.assertAlmostEqual(tr[0]["net_0.3"], 0.9985 ** 2 * 1.01 ** 14 - 1)

    def test_daily_nav_matches_trades(self):
        tr = core.run_trades(self.p, lambda d: d == D(2022, 1, 5), self.start, self.end)
        rets, held = core.strategy_daily(self.p, tr, self.start, self.end, 0.003)
        self.assertEqual(len(held), 14)
        self.assertAlmostEqual(core.nav_path(rets)[-1], 1 + tr[0]["net_0.3"])
        self.assertAlmostEqual(len(held) / len(rets), 14 / 90)

    def test_signal_needing_exit_after_end_is_skipped(self):
        tr = core.run_trades(self.p, lambda d: d == D(2022, 3, 20), self.start, self.end)
        self.assertEqual(tr, [])

    def test_benchmark(self):
        b = core.benchmark_14d(self.p, self.start, self.end)
        self.assertAlmostEqual(b, 1.01 ** 14 - 1)

    def test_mix_constant_weight(self):
        rets = core.mix_daily(self.p, 0.5, self.start, self.end, side=0.0)
        self.assertAlmostEqual(rets[0], 0.5 * 0.01, places=9)
        self.assertAlmostEqual(rets[1], 0.505 * 0.01 / (0.505 + 0.5), places=9)

    def test_tax_with_loss_carry(self):
        p = {}
        d0 = D(2021, 12, 31)
        for i, d in enumerate(core.daterange(d0, D(2022, 3, 1))):
            p[d] = 100.0
        # trade 1 loses 10%, trade 2 gains 20%
        t1 = {"entry": "2022-01-02", "exit": "2022-01-16", "net_0.3": -0.1}
        t2 = {"entry": "2022-01-20", "exit": "2022-02-03", "net_0.3": 0.2}
        p[D(2022, 1, 16)] = 90.0
        for d in core.daterange(D(2022, 1, 17), D(2022, 2, 2)):
            p[d] = 90.0
        for d in core.daterange(D(2022, 2, 3), D(2022, 3, 1)):
            p[d] = 108.0
        rets = core.after_tax_daily(p, [t1, t2], D(2022, 1, 1), D(2022, 2, 28), 0.0, 0.31)
        nav = core.nav_path(rets)[-1]
        # gain on trade 2 = 0.9*0.2 = 0.18; carried loss 0.1 -> taxable 0.08 -> tax 0.0248
        self.assertAlmostEqual(nav, 0.9 * 1.2 - 0.31 * 0.08)
        pre, _ = core.strategy_daily(p, [t1, t2], D(2022, 1, 1), D(2022, 2, 28), 0.0)
        self.assertAlmostEqual(core.nav_path(pre)[-1], 0.9 * 1.2)


class StatTests(unittest.TestCase):
    def test_holm(self):
        h = core.holm({"a": 0.01, "b": 0.04, "c": 0.03, "d": None})
        self.assertAlmostEqual(h["a"], 0.03)
        self.assertAlmostEqual(h["c"], 0.06)
        self.assertAlmostEqual(h["b"], 0.06)
        self.assertIsNone(h["d"])

    def test_bootstrap_p(self):
        pos = core.bootstrap_mean([0.05 + 0.001 * (i % 3) for i in range(30)], 3, 2000, 1)
        self.assertLess(pos["p"], 0.01)
        neg = core.bootstrap_mean([-0.05 + 0.01 * (i % 3) for i in range(30)], 3, 2000, 1)
        self.assertGreater(neg["p"], 0.5)
        self.assertIsNone(core.bootstrap_mean([0.1, 0.2], 3, 10, 1)["p"])

    def test_drawdown_sharpe(self):
        self.assertAlmostEqual(core.max_drawdown([0.1, -0.5, 0.2]), 0.5)
        self.assertEqual(core.longest_underwater([0.1, -0.1, 0.01, 0.2]), 2)
        self.assertEqual(core.max_losing_streak([{"net_0.3": x} for x in (-1, -1, 1, -1)]), 2)
        self.assertTrue(core.sharpe([0.01, 0.02, 0.0]) > 0)

    def test_yearly(self):
        y = core.yearly([0.1, 0.1, -0.5], D(2021, 12, 31))
        self.assertAlmostEqual(y["2021"], 0.1)
        self.assertAlmostEqual(y["2022"], 1.1 * 0.5 - 1)


class GprReaderTests(unittest.TestCase):
    def test_minimal_dta(self):
        k, n = 2, 2
        hdr = (b"<stata_dta><header><release>118</release><byteorder>LSF</byteorder><K>"
               + struct.pack("<H", k) + b"</K><N>" + struct.pack("<Q", n) + b"</N></header>")
        types = b"<variable_types>" + struct.pack("<2H", 8, 65527) + b"</variable_types>"
        names = b"<varnames>" + b"DAY".ljust(129, b"\x00") + b"GPRD".ljust(129, b"\x00") + b"</varnames>"
        data = (b"<data>" + b"20220101" + struct.pack("<f", 1.5) + b"20220102"
                + struct.pack("<f", 3e38) + b"</data>")
        nm, rows = read_dta118(hdr + types + names + data)
        self.assertEqual(nm, ["DAY", "GPRD"])
        self.assertEqual(rows[0], ["20220101", 1.5])
        self.assertIsNone(rows[1][1])


class PlanTests(unittest.TestCase):
    def test_plan_hash_and_rules(self):
        import hashlib
        b = (ROOT / "docs/prereg/dev-040-plan.json").read_bytes()
        want = (ROOT / "docs/prereg/dev-040-plan.sha256").read_text("utf-8").split()[0]
        self.assertEqual(hashlib.sha256(b).hexdigest(), want)
        plan = json.loads(b)
        self.assertEqual(plan["windows"]["test"]["rules"], ["D0", "D1", "D2", "D3", "D4"])
        self.assertIn("Fewer than 20 separate test trades means INCONCLUSIVE", plan["pass_criteria_verbatim"])

    def test_verdict_rules(self):
        from research.dip_study.run import criteria
        base = {"mean_excess_0.3": 0.02, "mean_excess_0.6": 0.01,
                "halves": [{"n": 10, "mean_net_0.3": 0.01}, {"n": 10, "mean_net_0.3": 0.02}],
                "rule_0.3": {"sharpe": 1.0, "max_drawdown": 0.2},
                "equal_exposure_mix": {"sharpe": 0.5, "max_drawdown": 0.3}}
        self.assertEqual(criteria(dict(base, n_trades=25), 0.01)["verdict"], "PASS")
        self.assertEqual(criteria(dict(base, n_trades=19), 0.01)["verdict"], "INCONCLUSIVE")
        self.assertEqual(criteria(dict(base, n_trades=25), 0.06)["verdict"], "FAIL")
        worse_dd = dict(base, n_trades=25, rule_0_3=None)
        worse_dd["rule_0.3"] = {"sharpe": 1.0, "max_drawdown": 0.31}
        self.assertEqual(criteria(worse_dd, 0.01)["verdict"], "FAIL")

    def test_no_country_named_in_tax_text(self):
        for rel in ("docs/prereg/dev-040-plan.json", "docs/dev-040-results.md"):
            if not (ROOT / rel).exists():
                continue
            txt = (ROOT / rel).read_text("utf-8").lower()
            self.assertIn("flat 31% tax parameter", txt)
            for word in ("italy", "italian", "germany", "usa ", "exemption"):
                self.assertNotIn(word, txt)


if __name__ == "__main__":
    unittest.main()
