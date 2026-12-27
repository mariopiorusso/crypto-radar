"""DEV-038 allocation engine tests (synthetic prices only; stdlib unittest)."""
import datetime as dt
import hashlib
import json
import pathlib
import unittest

from research.allocation import core
from research.allocation.data import parse_ts

ROOT = pathlib.Path(__file__).resolve().parents[1]
D = dt.date


def series(start, values):
    return {start + dt.timedelta(days=i): v for i, v in enumerate(values)}


class TestBuyAndHold(unittest.TestCase):
    def setUp(self):
        self.e = D(2020, 1, 1)
        self.p = {"BTC": series(self.e, [100.0] * 10 + [200.0] * 10)}
        self.end = self.e + dt.timedelta(days=19)

    def test_costs_only(self):
        s = core.simulate(self.p, {"BTC": 1.0}, self.e, self.end, cost=0.0015, case="a")
        expected = (1 - 0.0015) / (1 + 0.0015) * 2  # buy and final sale
        self.assertAlmostEqual(s["final"], 2 * 1 / 1.0015 * 0.9985, places=12)
        self.assertAlmostEqual(s["final"], expected, places=12)

    def test_tax_b_equals_c_for_buy_and_hold(self):
        b = core.simulate(self.p, {"BTC": 1.0}, self.e, self.end, case="b", rate=0.26)
        c = core.simulate(self.p, {"BTC": 1.0}, self.e, self.end, case="c", rate=0.26)
        a = core.simulate(self.p, {"BTC": 1.0}, self.e, self.end, case="a")
        self.assertAlmostEqual(b["final"], c["final"], places=12)
        self.assertAlmostEqual(c["final"], a["final"] - 0.26 * (a["final"] - 1), places=12)

    def test_no_tax_on_loss(self):
        p = {"BTC": series(self.e, [100.0] * 10 + [50.0] * 10)}
        a = core.simulate(p, {"BTC": 1.0}, self.e, self.end, case="a")
        for k in ("b", "c"):
            self.assertAlmostEqual(core.simulate(p, {"BTC": 1.0}, self.e, self.end, case=k)["final"],
                                   a["final"], places=12)

    def test_no_actions_and_drawdown(self):
        p = {"BTC": series(self.e, [100.0, 120.0, 60.0] + [90.0] * 17)}
        s = core.simulate(p, {"BTC": 1.0}, self.e, self.end, cost=0.0)
        m = core.summarize({"a": s, "b": s, "c": s}, self.e, self.end)
        self.assertEqual(m["actions_per_year"], 0)
        self.assertAlmostEqual(m["max_drawdown"], -0.5)
        self.assertEqual(m["mdd_peak_day"], "2020-01-02")
        self.assertEqual(m["mdd_trough_day"], "2020-01-03")


class TestMixes(unittest.TestCase):
    def test_cash_mix_monthly_keeps_weight(self):
        e = D(2020, 1, 15)
        n = 60
        p = {"BTC": series(e, [100.0 * (1.01 ** i) for i in range(n)])}
        end = e + dt.timedelta(days=n - 1)
        s = core.simulate(p, {"BTC": 0.4}, e, end, rule="monthly", cost=0.0)
        self.assertEqual([d for d, k in s["trade_dates"] if k == "rebalance"], [D(2020, 1, 31), D(2020, 2, 29)])

    def test_rebalance_weights_after_cost_and_tax(self):
        e = D(2020, 1, 1)
        p = {"BTC": series(e, [100.0] * 5 + [300.0] * 30), "ETH": series(e, [10.0] * 35)}
        book = core.Book(["BTC", "ETH"], 0.0015, "b", 0.26)
        book.trade_to({"BTC": 0.5, "ETH": 0.5}, {"BTC": 100.0, "ETH": 10.0}, e, "entry")
        px = {"BTC": 300.0, "ETH": 10.0}
        book.trade_to({"BTC": 0.5, "ETH": 0.5}, px, e + dt.timedelta(days=10))
        nav = book.value(px)
        self.assertGreater(book.tax_paid, 0)
        self.assertAlmostEqual(book.units["BTC"] * 300 / nav, 0.5, places=10)
        self.assertAlmostEqual(book.cash, 0.0, places=10)

    def test_loss_carry_forward_offsets_later_gain(self):
        e = D(2020, 1, 1)
        book = core.Book(["BTC", "ETH"], 0.0, "b", 0.5)
        book.trade_to({"BTC": 0.5, "ETH": 0.5}, {"BTC": 100.0, "ETH": 100.0}, e, "entry")
        # sell both: BTC at a 0.25 loss, ETH at no gain -> pool 0.25, no tax
        book.trade_to({"BTC": 0.0, "ETH": 0.0}, {"BTC": 50.0, "ETH": 100.0}, e, "rebalance")
        self.assertEqual(book.tax_paid, 0.0)
        self.assertAlmostEqual(book.loss_pool, 0.25)
        book.trade_to({"BTC": 1.0}, {"BTC": 1.0, "ETH": 1.0}, e, "rebalance")  # all 0.75 cash into BTC
        book.trade_to({}, {"BTC": 2.0, "ETH": 1.0}, e, "final")  # gain 0.75 - pool 0.25 = 0.5 taxed
        self.assertAlmostEqual(book.tax_paid, 0.25)

    def test_threshold_triggers_only_outside_band(self):
        e = D(2020, 1, 5)  # Sunday
        n = 30
        btc = [100.0] * n
        eth = [100.0] * 8 + [40.0] * (n - 8)  # BTC weight -> 0.7/(0.7+0.12)=0.85
        p = {"BTC": series(e, btc), "ETH": series(e, eth)}
        end = e + dt.timedelta(days=n - 1)
        s = core.simulate(p, {"BTC": 0.7, "ETH": 0.3}, e, end, rule="threshold", band=(0.6, 0.8), cost=0.0)
        reb = [d for d, k in s["trade_dates"] if k == "rebalance"]
        self.assertEqual(reb, [D(2020, 1, 19)])  # first Sunday after the drop (Jan 13)

    def test_quarter_check_dates(self):
        self.assertTrue(core.is_quarter_check(D(2018, 4, 1)))    # Sunday before Monday 2018-04-02
        self.assertTrue(core.is_quarter_check(D(2019, 1, 6)))    # Sunday before Monday 2019-01-07
        self.assertFalse(core.is_quarter_check(D(2018, 3, 31)))  # Saturday
        self.assertFalse(core.is_quarter_check(D(2018, 4, 8)))   # Monday 04-09 is not the first

    def test_p4_exit_and_reentry(self):
        e = D(2020, 1, 5)  # Sunday
        vals = [100.0] * 7 + [60.0] * 7 + [50.0] * 7 + [61.0] * 7 + [61.0] * 3
        p = {"BTC": series(e, vals)}
        end = e + dt.timedelta(days=len(vals) - 1)
        s = core.simulate(p, {"BTC": 1.0}, e, end, cost=0.0,
                          p4={"exit_frac": 0.7, "reentry_mult": 1.2, "shadow": "BTC"})
        ev = [(x["event"], x["date"]) for x in s["p4_events"]]
        self.assertEqual(ev, [("exit", "2020-01-12"), ("re-entry", "2020-01-26")])

    def test_cash_p5(self):
        e, end = D(2020, 1, 1), D(2020, 3, 1)
        s = core.simulate({}, {}, e, end)
        m = core.summarize({"a": s, "b": s, "c": s}, e, end)
        self.assertEqual((m["cagr_a"], m["sharpe"], m["max_drawdown"]), (0.0, 0.0, 0.0))


class TestHelpers(unittest.TestCase):
    def test_fill_forward(self):
        s = {D(2020, 1, 1): 1.0, D(2020, 1, 3): 3.0}
        f, n = core.fill_forward(s, D(2020, 1, 1), D(2020, 1, 4))
        self.assertEqual((f[D(2020, 1, 2)], f[D(2020, 1, 4)], n), (1.0, 3.0, 2))

    def test_parse_ts_ms_and_us(self):
        self.assertEqual(parse_ts("1514764800000"), D(2018, 1, 1))
        self.assertEqual(parse_ts("1735689600000000"), D(2025, 1, 1))

    def test_largest_within(self):
        rows = [{"share": 0.1, "max_drawdown": -0.1}, {"share": 0.2, "max_drawdown": -0.25}]
        self.assertEqual(core.largest_within(rows, 0.2), 0.1)
        self.assertIsNone(core.largest_within(rows, 0.05))

    def test_plan_hash_recorded(self):
        b = (ROOT / "docs/prereg/dev-038-plan.json").read_bytes().replace(b"\r\n", b"\n")
        rec = (ROOT / "docs/prereg/dev-038-plan.sha256").read_text().split()[0]
        self.assertEqual(hashlib.sha256(b).hexdigest(), rec)
        json.loads(b)

    def test_benchmark_file_unchanged_values(self):
        d = json.loads((ROOT / "docs/benchmarks/passive-default-v1.json").read_text("utf-8"))
        self.assertEqual(d["cost_model"]["total_cost_per_side"], 0.0015)
        self.assertEqual(d["tax_cases"]["flat_rate_placeholder"], 0.26)


class TestRunnerSpecs(unittest.TestCase):
    def test_table_a_specs(self):
        from research.allocation.run import table_a_specs
        plan = json.loads((ROOT / "docs/prereg/dev-038-plan.json").read_text("utf-8"))
        s = table_a_specs(plan)
        self.assertEqual(list(s), ["P1", "P2-N", "P2-Q", "P2-T", "P3-N", "P3-Q", "P3-T", "P4", "P5"])
        self.assertEqual(s["P2-T"]["band"], (0.6, 0.8))
        self.assertEqual(s["P3-T"]["band"], (0.4, 0.6))
        self.assertEqual(s["P2-Q"]["rule"], "quarterly")
        self.assertEqual(s["P3-N"]["rule"], "none")


RAWDIR = ROOT / "data/dev038/raw"


@unittest.skipUnless((RAWDIR / "BTCUSDT").exists(), "real DEV-024 files not present in data/dev038/raw")
class TestRealDataP1(unittest.TestCase):
    """Gated: runs only where the verified BTCUSDT zips are present."""

    def test_p1_in_sample_drawdown_and_fu2(self):
        from research.allocation.data import load_closes
        btc = load_closes(RAWDIR, "BTCUSDT")
        e, end = D(2017, 12, 31), D(2021, 12, 31)
        prices = {"BTC": core.fill_forward(btc, e, end)[0]}
        s = core.simulate(prices, {"BTC": 1.0}, e, end)
        dd = core.drawdown(s["navs"])
        self.assertAlmostEqual(dd["max_drawdown"], -0.8118, places=4)
        self.assertEqual((dd["mdd_peak_day"], dd["mdd_trough_day"]), ("2018-01-06", "2018-12-15"))
        # DEV-024 convention (last full week, entry cost only) reproduces DEV-025's +269.6%
        self.assertAlmostEqual(btc[D(2021, 12, 26)] / btc[e] * (1 - 0.0015) - 1, 2.696, places=3)

    def test_2025_peak_to_2026_11_30_close(self):
        """Report next step 3: in-data drawdown from the 2025 peak close (replaces a web figure)."""
        from research.allocation.data import load_closes
        btc = load_closes(RAWDIR, "BTCUSDT")
        peak_day = max((d for d in btc if d.year == 2025), key=btc.get)
        self.assertEqual(peak_day, D(2025, 10, 6))
        self.assertAlmostEqual(btc[peak_day], 124658.54, places=2)
        end = D(2026, 11, 30)
        self.assertAlmostEqual(btc[end], 59612.76, places=2)
        self.assertAlmostEqual(btc[end] / btc[peak_day] - 1, -0.5218, places=4)
        low_day = min((d for d in btc if peak_day <= d <= end), key=btc.get)
        self.assertEqual(low_day, D(2026, 6, 30))
        self.assertAlmostEqual(btc[low_day] / btc[peak_day] - 1, -0.5297, places=4)


if __name__ == "__main__":
    unittest.main()
