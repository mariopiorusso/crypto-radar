"""DEV-035: funding carry (plan hash, parsing, no-lookahead signal, P&L, costs, liquidation, statistics)."""
import datetime as dt
import hashlib
import json
import unittest
from pathlib import Path

from research.funding_carry import core, run

ROOT = Path(__file__).resolve().parents[1]
D = dt.date
DAY = core.DAY


def flat_prices(start, end, p=100.0, highs=None):
    out = {}
    for d in core.daterange(start, end):
        h = (highs or {}).get(d, p)
        out[d] = (p, h, p, p)
    return out


def funding_rows(start, end, rate):
    rows = []
    for d in core.daterange(start, end):
        for h in (0, 8, 16):
            rows.append((core.day_start_s(d) + h * 3600, rate if not callable(rate) else rate(d)))
    return rows


def setup(start=D(2023, 1, 1), end=D(2023, 3, 31), rate=0.0001, bill_pct=0.0, highs=None, prices=None):
    spot, perp, fund = {}, {}, {}
    for a in core.ASSETS:
        spot[a] = prices or flat_prices(start - 30 * DAY, end)
        perp[a] = prices or flat_prices(start - 30 * DAY, end, highs=highs)
        fund[a] = core.Funding(funding_rows(start - 30 * DAY, end, rate))
    bills = core.Bills([(d, bill_pct) for d in core.daterange(start - 30 * DAY, end)])
    return spot, perp, fund, bills


class PlanTests(unittest.TestCase):
    def test_plan_hash_is_the_recorded_one(self):
        plan, digest = run.verify_plan()
        recorded = (ROOT / "docs/prereg/dev-035-plan.sha256").read_text().split()[0]
        self.assertEqual(digest, recorded)
        self.assertEqual(digest, hashlib.sha256((ROOT / "docs/prereg/dev-035-plan.json").read_bytes()).hexdigest())
        self.assertEqual(plan["id"], "PR-DEV035-v1")
        self.assertEqual(set(plan["rules"]), {"C1", "C2"})

    def test_constants_match_plan(self):
        plan = json.loads((ROOT / "docs/prereg/dev-035-plan.json").read_text())
        self.assertEqual(run.COSTS["0.3%"], plan["costs"]["primary"]["per_unit_traded"])
        self.assertEqual(run.COSTS["0.6%"], plan["costs"]["secondary"]["per_unit_traded"])
        self.assertEqual(run.PERIODS["test"], (D(2023, 1, 1), D(2026, 11, 30)))
        self.assertEqual(run.PERIODS["development"], (D(2020, 1, 1), D(2022, 12, 31)))
        self.assertEqual([D.fromisoformat(x) for x in plan["periods"]["test_halves"]["H1"]], list(run.HALVES["H1"]))
        self.assertEqual(core.MARGIN_FRACTION, 0.5)
        self.assertEqual(core.C2_PREMIUM, 0.03)


class ParsingTests(unittest.TestCase):
    def test_microsecond_and_header_klines(self):
        lines = ["open_time,open,high,low,close", "1793491200000000,1,2,0.5,1.5", "1577836800000,3,4,2,3.5"]
        k = core.parse_klines_lines(lines)
        self.assertEqual(k[D(2026, 11, 1)], (1.0, 2.0, 0.5, 1.5))
        self.assertEqual(k[D(2020, 1, 1)][3], 3.5)

    def test_bills_by_header_name(self):
        txt = 'Date,"4 WEEKS COUPON EQUIVALENT","13 WEEKS COUPON EQUIVALENT"\n01/03/2023,4.0,4.5\n01/04/2023,4.1,\n'
        self.assertEqual(core.parse_bills_text(txt), [(D(2023, 1, 3), 4.5)])

    def test_bill_strictly_before(self):
        b = core.Bills([(D(2023, 1, 2), 1.0), (D(2023, 1, 3), 2.0)])
        self.assertEqual(b.before(D(2023, 1, 3)), 1.0)
        self.assertEqual(b.before(D(2023, 1, 9)), 2.0)
        with self.assertRaises(ValueError):
            b.before(D(2023, 1, 2))


class SignalTests(unittest.TestCase):
    def test_c2_excludes_funding_at_or_after_monday(self):
        mon = D(2023, 1, 9)
        rows = funding_rows(D(2022, 12, 1), D(2023, 1, 20), lambda d: 0.001 if d >= mon else 0.0)
        f = {a: core.Funding(rows) for a in core.ASSETS}
        bills = core.Bills([(D(2022, 12, 1), 0.0)])
        sig = core.c2_signal(f, bills, mon)
        self.assertEqual(sig["F"], 0.0)
        self.assertFalse(sig["on"])

    def test_c2_threshold(self):
        mon = D(2023, 1, 9)
        bills = core.Bills([(D(2022, 12, 1), 5.0)])
        # annualised = rate*3*365: 0.0001 -> 10.95% > 5%+3% -> ON ; 0.00007 -> 7.67% -> OFF
        for rate, on in ((0.0001, True), (0.00007, False)):
            f = {a: core.Funding(funding_rows(D(2022, 12, 1), D(2023, 1, 20), rate)) for a in core.ASSETS}
            self.assertEqual(core.c2_signal(f, bills, mon)["on"], on)

    def test_c2_off_when_too_few_events(self):
        f = {a: core.Funding([]) for a in core.ASSETS}
        self.assertFalse(core.c2_signal(f, core.Bills([(D(2022, 1, 1), 0.0)]), D(2023, 1, 9))["on"])


class PnLTests(unittest.TestCase):
    def test_c1_flat_prices_earns_funding_on_two_thirds_of_capital(self):
        s, p, f, b = setup(rate=0.0001)
        sim = core.simulate(s, p, f, b, D(2023, 1, 1), D(2023, 3, 31), "C1", 0.0)
        n = len(sim["days"])
        expected = (1 + 0.0003 / 1.5) ** n  # equity compounds weekly via resets; daily approx
        self.assertAlmostEqual(sim["days"][-1]["equity"], expected, delta=2e-4)
        self.assertEqual(sim["liquidations"], [])

    def test_negative_funding_loses(self):
        s, p, f, b = setup(rate=-0.0001)
        sim = core.simulate(s, p, f, b, D(2023, 1, 1), D(2023, 3, 31), "C1", 0.0)
        self.assertLess(sim["days"][-1]["equity"], 1.0)

    def test_hedge_cancels_equal_moves(self):
        prices = {d: (100 + i, 100 + i, 100 + i, 100 + i)
                  for i, d in enumerate(core.daterange(D(2022, 12, 1), D(2023, 3, 31)))}
        s, p, f, b = setup(rate=0.0, prices=prices)
        sim = core.simulate(s, p, f, b, D(2023, 1, 1), D(2023, 3, 31), "C1", 0.0)
        self.assertAlmostEqual(sim["days"][-1]["equity"], 1.0, places=12)

    def test_entry_and_exit_cost(self):
        s, p, f, b = setup(rate=0.0)
        sim = core.simulate(s, p, f, b, D(2023, 1, 1), D(2023, 1, 8), "C1", 0.003 / 4)
        # entry trades 2N with N = 2/3 of capital (both assets together), exit the same: 4N * 0.00075 = 0.3% * N
        self.assertAlmostEqual(sim["days"][-1]["equity"], 1 - 0.003 * (2 / 3), places=6)

    def test_cash_earns_bill(self):
        s, p, f, b = setup(rate=0.0, bill_pct=3.65)
        sim = core.simulate(s, p, f, b, D(2023, 1, 1), D(2023, 1, 31), "C2", 0.00075)
        self.assertEqual(sim["weeks_on"], 0)
        self.assertAlmostEqual(sim["days"][-1]["equity"], 1.0001 ** len(sim["days"]), places=10)
        self.assertAlmostEqual(core.ann_excess(sim["days"]), 0.0, places=12)

    def test_liquidation_on_large_rise(self):
        highs = {D(2023, 1, 4): 150.0}
        s, p, f, b = setup(rate=0.0, highs=highs)
        sim = core.simulate(s, p, f, b, D(2023, 1, 1), D(2023, 1, 31), "C1", 0.0)
        self.assertEqual(len(sim["liquidations"]), 2)
        self.assertAlmostEqual(sim["worst"]["BTCUSDT"]["rise"], 0.5)
        highs = {D(2023, 1, 4): 140.0}
        s, p, f, b = setup(rate=0.0, highs=highs)
        sim = core.simulate(s, p, f, b, D(2023, 1, 1), D(2023, 1, 31), "C1", 0.0)
        self.assertEqual(sim["liquidations"], [])

    def test_missing_kline_aborts(self):
        s, p, f, b = setup()
        del s["BTCUSDT"][D(2023, 2, 1)]
        with self.assertRaises(ValueError):
            core.simulate(s, p, f, b, D(2023, 1, 1), D(2023, 3, 31), "C1", 0.0)


class RecordedResultsTests(unittest.TestCase):
    def test_results_use_the_committed_plan_and_match_summary(self):
        p = ROOT / "docs/dev-035-test-results.json"
        if not p.exists():
            self.skipTest("test run not recorded")
        _, digest = run.verify_plan()
        test = json.loads(p.read_text())
        dev = json.loads((ROOT / "docs/dev-035-development-results.json").read_text())
        self.assertEqual(test["plan_sha256"], digest)
        self.assertEqual(dev["plan_sha256"], digest)
        summary = json.loads((ROOT / "docs/dev-035-results.json").read_text())
        for r in ("C1", "C2"):
            self.assertEqual(summary["rules"][r]["verdict"], test["criteria"][r]["verdict"])
            self.assertEqual(test["rules"][r]["0.3%"]["first_day"], "2023-01-02")
            self.assertEqual(test["rules"][r]["0.3%"]["last_day"], "2026-11-30")


class StatsTests(unittest.TestCase):
    def test_holm(self):
        self.assertEqual(core.holm({"C1": 0.01, "C2": 0.04}), {"C1": 0.02, "C2": 0.04})
        self.assertEqual(core.holm({"C1": 0.03, "C2": 0.02}), {"C2": 0.04, "C1": 0.04})

    def test_bootstrap_positive_constant(self):
        bs = core.block_bootstrap([0.001] * 100, n_boot=200)
        self.assertAlmostEqual(bs["lo95"], 0.365)
        self.assertLess(bs["p_one_sided"], 0.01)

    def test_drawdown(self):
        self.assertAlmostEqual(core.max_drawdown([1.1, 0.99, 1.2]), 0.99 / 1.1 - 1)


if __name__ == "__main__":
    unittest.main()
