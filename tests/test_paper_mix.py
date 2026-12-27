import datetime as dt
import json
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from research.paper_mix import tracker as T

PLAN = json.loads(T.PLAN.read_text("utf-8"))


def rows(fund, btc, start="2026-12-31", fx=None):
    out, days = [], T.sessions(dt.date.fromisoformat(start), dt.date.fromisoformat(start) + dt.timedelta(200))
    for i, (f, b) in enumerate(zip(fund, btc)):
        out.append({"date": days[i], "fund_close": f, "fund_dividend": 0, "btc_close": b, "eur_per_usd": (fx or [1] * 999)[i], "recorded_utc": ""})
    return out


def free(**kw):
    return {**PLAN, "cash_interest": 0, "cost_per_side": 0, **kw}


class Ledger(unittest.TestCase):
    mix = PLAN["portfolios"]["mix_30_10_60"]

    def test_entry_cost(self):
        r = T.run_book(rows([100], [50]), PLAN, self.mix, False)
        self.assertAlmostEqual(r["navs"][0][1], 10000 - 4000 * .0015)
        r = T.run_book(rows([100], [50]), PLAN, PLAN["portfolios"]["fund_only"], False)
        self.assertAlmostEqual(r["navs"][0][1], 10000 / 1.0015)

    def test_value_in_euro_with_dividend(self):
        rs = rows([100, 110], [50, 25], fx=[1.0, 0.9])
        rs[1]["fund_dividend"] = 1
        r = T.run_book(rs, free(), self.mix, False)
        self.assertAlmostEqual(r["navs"][-1][1], 3000 * 1.1085 * .9 + 1000 * .5 * .9 + 6000)

    def test_no_trade_inside_band(self):
        r = T.run_book(rows([100] * 60, [50] + [60] * 59), free(), self.mix, False)
        self.assertEqual(r["trades"], [])
        self.assertEqual([c["date"] for c in r["checks"]], ["2027-01-29", "2027-02-26", "2027-03-25"])

    def test_trade_comes_one_session_after_the_check(self):
        # BTC doubles (18% of the total), then jumps again the day after the check
        btc = [50] + [100] * 19 + [120] * 5
        r = T.run_book(rows([100] * 25, btc), free(), self.mix, False)
        self.assertEqual(r["checks"][0]["date"], "2027-01-29")
        self.assertTrue(r["checks"][0]["trade"])
        self.assertEqual(r["trades"][0]["date"], "2027-02-01")
        self.assertAlmostEqual(r["btc"], .10)
        self.assertAlmostEqual(r["trades"][0]["moves"][1]["eur"], 1140 - 2400, places=2)

    def test_tax_if_sold(self):
        r = T.run_book(rows([100, 110], [50, 60]), free(), self.mix, True)
        self.assertAlmostEqual(r["if_sold"], 10500 - 300 * .35 - 200 * .31)
        r = T.run_book(rows([100, 90], [50, 40]), free(), self.mix, True)
        self.assertAlmostEqual(r["if_sold"], 10000 - 300 - 200)

    def test_btc_loss_carries_forward(self):
        b = T.Book(free(), self.mix, True)
        b.v["btc"] = 600.0
        b.trade({"btc": 0.0})
        self.assertAlmostEqual(b.btc_loss, 400)
        b.trade({"btc": 1000.0})
        b.v["btc"] = 1500.0
        b.trade({"btc": 0.0})
        self.assertAlmostEqual(b.taxes, 100 * .31)

    def test_cash_interest(self):
        r = T.run_book(rows([1] * 10, [1] * 10), PLAN, PLAN["portfolios"]["cash_only"], False)
        days = (dt.date(2027, 1, 14) - dt.date(2026, 12, 31)).days
        self.assertAlmostEqual(r["navs"][-1][1], 10000 * 1.02 ** (days / 365.25))

    def test_largest_fall(self):
        r = T.run_book(rows([100, 120, 60, 90], [1] * 4), free(), PLAN["portfolios"]["fund_only"], False)
        self.assertAlmostEqual(r["worst"], .5)


class Prices(unittest.TestCase):
    days = T.sessions(dt.date(2026, 12, 31), dt.date(2027, 1, 8))

    def service(self, status="Success", drop=(), fund=700.0):
        def fetch(url):
            if url == T.FX:
                return ("Date,Country,Exchange rate\n" + "".join(f"{d},Euro,0.93\n" for d in self.days)).encode()
            sql = urllib.parse.parse_qs(url.split("?")[1])["q"][0]
            got = [] if "dividend" in sql else [
                {"date": d, "act_symbol": s, "close": str(p)} for d in self.days for s, p in (("SPY", fund), ("IBIT", 28.0))
                if d in sql and d not in drop]
            return json.dumps({"query_execution_status": status, "rows": got}).encode()
        return fetch

    def new(self, rec=(), **kw):
        return T.new_rows(list(rec), "2026-12-31", PLAN, dt.date(2027, 1, 20), self.service(**kw))

    def test_holiday_is_skipped(self):
        self.assertNotIn("2027-01-01", self.days)
        self.assertEqual([r["date"] for r in self.new()[0]], self.days)

    def test_partial_answer_is_refused(self):
        with self.assertRaises(T.DataProblem):
            self.new(status="Error")

    def test_gap_in_the_middle_is_refused_but_a_late_tail_waits(self):
        with self.assertRaises(T.DataProblem):
            self.new(drop=("2027-01-05",))
        self.assertEqual(self.new(drop=(self.days[-1],))[0][-1]["date"], self.days[-2])

    def test_revised_price_warns(self):
        add, warn = self.new(rec=self.new()[0], fund=701.0)
        self.assertEqual(add, [])
        self.assertEqual(len(warn), 5)

    def test_impossible_move_is_refused(self):
        with self.assertRaises(T.DataProblem):
            self.new(rec=self.new(drop=(self.days[-1],))[0], fund=350.0)

    def test_rerun_adds_nothing_and_rebuilds_the_same_report(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(T, "new_rows", side_effect=[self.new(), ([], [])]), \
                mock.patch("builtins.print"):
            T.main(["--dir", d])
            one = [(Path(d) / n).read_bytes() for n in ("prices.csv", "report.md")]
            T.main(["--dir", d])
            self.assertEqual(one, [(Path(d) / n).read_bytes() for n in ("prices.csv", "report.md")])


if __name__ == "__main__":
    unittest.main()
