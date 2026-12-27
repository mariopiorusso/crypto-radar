"""DEV-039 tests (unittest). Synthetic tests always run; real-data tests run only when the
verified inputs are present in data/dev039/raw/."""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import random
import re
import unittest

from research.allocation import core as alloc
from research.stress import core
from research.stress import data as sdata
from research.stress import report, run

ROOT = pathlib.Path(__file__).resolve().parents[1]
D = dt.date


def flat_prices(start, end, value=100.0):
    return {d: value for d in alloc.daterange(start, end)}


class BootstrapTests(unittest.TestCase):
    def test_block_path_length_and_contiguity(self):
        rng = random.Random(1)
        idx = core.block_path(rng, 20, 8, 260)
        self.assertEqual(len(idx), 260)
        self.assertTrue(all(0 <= i < 20 for i in idx))
        for b in range(0, 256, 8):  # every full block is 8 consecutive weeks
            blk = idx[b:b + 8]
            self.assertEqual(blk, list(range(blk[0], blk[0] + 8)))

    def test_block_path_deterministic(self):
        a = core.block_path(random.Random(39), 465, 8, 260)
        b = core.block_path(random.Random(39), 465, 8, 260)
        self.assertEqual(a, b)

    def test_block_path_too_short(self):
        with self.assertRaises(ValueError):
            core.block_path(random.Random(1), 5, 8, 10)

    def test_flat_market_drawdown_is_entry_cost(self):
        rets = {"BTC": [0.0] * 10}
        dd, nav = core.path_drawdown(rets, list(range(10)), {"BTC": 0.2}, 0.0015, 4)
        self.assertAlmostEqual(nav, 1 / (1 + 0.0015 * 0.2))
        self.assertAlmostEqual(dd, 1 - nav)

    def test_crash_drawdown_scales_with_share(self):
        rets = {"BTC": [-0.5, 0.0, 0.0, 0.0]}
        dd, _ = core.path_drawdown(rets, [0, 1, 2, 3], {"BTC": 0.2}, 0.0, 4)
        self.assertAlmostEqual(dd, 0.10)

    def test_rebalance_restores_weights(self):
        rets = {"BTC": [1.0, 0.0, 0.0, 0.0, -0.5]}
        # after 4 weeks NAV = 0.8 + 0.4 = 1.2, rebalanced to 0.24 BTC; then -50% -> NAV 0.96 (dd 20%)
        dd, nav = core.path_drawdown(rets, [0, 1, 2, 3, 4], {"BTC": 0.2}, 0.0, 4)
        self.assertAlmostEqual(nav, 1.08)
        self.assertAlmostEqual(dd, 1 - 1.08 / 1.2)

    def test_joint_mix_uses_same_weeks(self):
        rets = {"BTC": [0.0, -0.4], "ETH": [0.0, -0.6]}
        dd, _ = core.path_drawdown(rets, [1], {"BTC": 0.7, "ETH": 0.3}, 0.0, 4)
        self.assertAlmostEqual(dd, 0.7 * 0.4 + 0.3 * 0.6)

    def test_summary_and_percentiles(self):
        dds = [i / 100 for i in range(1, 101)]
        s = core.summarize_dd(dds, [1.0] * 100, [0.20, 0.30, 0.40])
        self.assertAlmostEqual(s["p_dd_gt_30"], 0.70)
        self.assertAlmostEqual(s["p95_dd"], 0.95)
        self.assertAlmostEqual(s["median_dd"], 0.505)

    def test_largest_share_rule(self):
        rows = [{"share": 0.05, "p_dd_gt_30": 0.0}, {"share": 0.10, "p_dd_gt_30": 0.05},
                {"share": 0.15, "p_dd_gt_30": 0.051}]
        self.assertEqual(core.largest_share(rows), 0.10)
        self.assertEqual(core.largest_share([{"share": 0.05, "p_dd_gt_30": 0.2}]), "NONE")
        self.assertTrue(core.largest_share([{"share": 0.4, "p_dd_gt_30": 0.0}]).startswith("at least"))

    def test_run_bootstrap_common_paths(self):
        rets = {"BTC": [0.1, -0.2, 0.05, -0.1] * 10}
        res = core.run_bootstrap(rets, {"BTC_only": {"BTC": 1.0}}, [0.1, 0.2], paths=50, block=8, weeks=26,
                                 seed=3, cost=0.0, every=4, thresholds=[0.2, 0.3, 0.4])
        r1, r2 = res["BTC_only"]
        self.assertLessEqual(r1["median_dd"], r2["median_dd"])  # same paths: bigger share, deeper fall

    def test_sunday_closes(self):
        closes = {D(2018, 1, 7): 1.0, D(2018, 1, 14): 2.0}
        self.assertEqual(core.sunday_closes(closes, D(2018, 1, 7), D(2018, 1, 21)), [1.0, 2.0, 2.0])
        with self.assertRaises(ValueError):
            core.sunday_closes(closes, D(2018, 1, 8), D(2018, 1, 21))


class RealHistoryEngineTests(unittest.TestCase):
    entry, end = D(2018, 12, 31), D(2020, 12, 31)

    def test_bill_interest_on_flat_prices(self):
        p = {"BTC": flat_prices(self.entry, self.end)}
        sims = {k: core.simulate(p, {"BTC": 0.2}, self.entry, self.end, rule="monthly", cost=0.0, case=k,
                                 rate=0.31, bill_before=lambda d: 3.65) for k in ("a", "b")}
        a, b = sims["a"], sims["b"]
        self.assertAlmostEqual(a["final"] - 1, a["interest_net"], places=12)  # all gain is cash
        self.assertAlmostEqual(b["tax_paid_interest"], 0.31 * b["interest_gross"], places=12)
        self.assertGreater(a["interest_gross"], 0.8 * 0.0001 * 730 * 0.99)
        self.assertLess(b["final"], a["final"])

    def test_zero_cash_no_interest(self):
        p = {"BTC": flat_prices(self.entry, self.end)}
        s = core.simulate(p, {"BTC": 0.2}, self.entry, self.end, rule="none", cost=0.0, case="a", rate=0.31)
        self.assertEqual(s["interest_gross"], 0.0)
        self.assertAlmostEqual(s["final"], 1.0)

    def test_rule_schedules(self):
        p = {"BTC": flat_prices(self.entry, self.end)}
        for rule, n in (("monthly", 23), ("yearly", 1), ("none", 0)):
            s = core.simulate(p, {"BTC": 0.2}, self.entry, self.end, rule=rule, cost=0.0015, case="a", rate=0.31)
            reb = {d for d, k in s["trade_dates"] if k == "rebalance"}
            # flat prices: only the cost drift makes a trade; count scheduled days with a trade <= n
            self.assertLessEqual(len(reb), n)

    def test_drift_rule_triggers_only_outside_band(self):
        px = {d: 100.0 for d in alloc.daterange(self.entry, self.end)}
        for d in alloc.daterange(D(2019, 6, 1), self.end):
            px[d] = 130.0  # crypto share 0.2 -> about 0.245 < 0.25: no trade
        s = core.simulate({"BTC": px}, {"BTC": 0.2}, self.entry, self.end, rule="drift_quarter", cost=0.0,
                          case="a", rate=0.31)
        self.assertEqual([k for _, k in s["trade_dates"] if k == "rebalance"], [])
        for d in alloc.daterange(D(2019, 9, 1), self.end):
            px[d] = 140.0  # share 28/108 = 0.259 > 0.25: one trade back
        s = core.simulate({"BTC": px}, {"BTC": 0.2}, self.entry, self.end, rule="drift_quarter", cost=0.0,
                          case="a", rate=0.31)
        reb = [d for d, k in s["trade_dates"] if k == "rebalance"]
        self.assertEqual(reb, [D(2019, 9, 1)])
        self.assertLessEqual(s["max_crypto_share"], 0.26)

    def test_tax_on_gain_and_loss_carry_forward(self):
        px = {d: 100.0 for d in alloc.daterange(self.entry, self.end)}
        for d in alloc.daterange(D(2019, 3, 1), self.end):
            px[d] = 200.0
        p = {"BTC": px}
        a = core.simulate(p, {"BTC": 0.2}, self.entry, self.end, rule="none", cost=0.0, case="a", rate=0.31)
        b = core.simulate(p, {"BTC": 0.2}, self.entry, self.end, rule="none", cost=0.0, case="b", rate=0.31)
        self.assertAlmostEqual(a["final"], 1.2)
        self.assertAlmostEqual(b["final"], 1.2 - 0.31 * 0.2)

    def test_row_metrics_split(self):
        p = {"BTC": flat_prices(self.entry, self.end)}
        sims = {k: core.simulate(p, {"BTC": 0.1}, self.entry, self.end, rule="quarterly", cost=0.0015, case=k,
                                 rate=0.31, bill_before=lambda d: 2.0) for k in ("a", "b")}
        m = core.row_metrics(sims, self.entry, self.end)
        for k in ("before_tax", "after_tax"):
            self.assertAlmostEqual(m[k]["cash_part"] + m[k]["crypto_part"], m[k]["final_nav"] - 1, places=12)
        self.assertLess(m["after_tax"]["cagr"], m["before_tax"]["cagr"])


class PlanAndWordingTests(unittest.TestCase):
    def test_plan_hash_matches(self):
        plan, digest = run.verify_plan()
        self.assertEqual(plan["id"], "PR-DEV039-v1")
        sb = plan["stress_bootstrap"]
        self.assertEqual(sb["block_weeks"], 8)
        self.assertGreaterEqual(sb["paths"], 5000)
        self.assertEqual(sb["path_weeks"], 260)
        self.assertEqual([round(x, 2) for x in sb["crypto_shares"]], [0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4])
        self.assertEqual(plan["real_history"]["tax"]["rate_parameter"], 0.31)

    def test_tax_wording_only_parameter(self):
        banned = re.compile(r"\b(italy|italian|germany|german|france|french|spain|irs|exemption|"
                            r"allowance|resident|citizen)\b", re.I)
        files = [ROOT / "docs/prereg/dev-039-plan.json", ROOT / "research/stress/report.py",
                 ROOT / "research/stress/core.py", ROOT / "research/stress/run.py"]
        for name in ("docs/benchmarks/dev-039-stress.md", "docs/benchmarks/dev-039-stress.json"):
            if (ROOT / name).exists():
                files.append(ROOT / name)
        for f in files:
            txt = f.read_text("utf-8")
            self.assertIsNone(banned.search(txt), f"{f.name}: {banned.search(txt)}")
        md = ROOT / "docs/benchmarks/dev-039-stress.md"
        if md.exists():
            t = md.read_text("utf-8")
            self.assertIn("flat 31% tax parameter", t)
            self.assertIn("Weekly data hides falls inside the week", t)
            self.assertIn("Ranked next steps", t)
            self.assertIn("no weight is recommended", t.lower().replace("no weight, rule or timing is recommended", "no weight is recommended"))


HAVE_DATA = not sdata.verify_all(json.loads(run.PLAN.read_text("utf-8")))


@unittest.skipUnless(HAVE_DATA, "verified DEV-039 inputs not present in data/dev039/raw/")
class RealDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = ROOT / "data/dev039/test_run.json"
        run.main(["--skip-bootstrap", "--out", str(cls.out)])
        cls.fresh = json.loads(cls.out.read_text("utf-8"))
        cls.committed = json.loads(run.OUT.read_text("utf-8"))

    def test_real_history_reproduces_committed(self):
        self.assertEqual(self.fresh["real_history"]["rows"], self.committed["real_history"]["rows"])
        self.assertEqual(self.fresh["plan_sha256"], self.committed["plan_sha256"])

    def test_dev038_consistency_exact(self):
        for c in self.fresh["dev038_consistency"]:
            self.assertAlmostEqual(c["dev039_cagr_before_tax"], c["dev038_cagr_a"], places=12)
            self.assertAlmostEqual(c["dev039_mdd"], c["dev038_mdd"], places=12)

    def test_committed_bootstrap_complete(self):
        b = self.committed["bootstrap"]
        self.assertEqual(set(b), {"history_joint", "history_harsh"})
        for h in b.values():
            self.assertGreaterEqual(h["paths"], 5000)
            for m in h["mixes"].values():
                self.assertEqual(len(m["rows"]), 8)
                self.assertIn("largest_share_p_dd_gt_30_le_5pct", m)
        self.assertEqual(set(b["history_joint"]["mixes"]), {"BTC_only", "BTC70_ETH30"})

    def test_real_history_grid_complete(self):
        rows = self.committed["real_history"]["rows"]
        self.assertEqual(len(rows), 2 * 2 * 3 * 5)

    def test_report_renders_from_committed(self):
        self.assertEqual(report.render(self.committed), (ROOT / "docs/benchmarks/dev-039-stress.md").read_text("utf-8"))

    def test_small_bootstrap_deterministic(self):
        plan, _ = run.verify_plan()
        from research.allocation.data import load_closes
        binance = {k: load_closes(sdata.BINANCE, s) for k, s in run.SYM.items()}
        cm = run.load_prices(sdata.COINMETRICS)
        a = run.bootstrap_section(plan, binance, cm, 30)
        b = run.bootstrap_section(plan, binance, cm, 30)
        for h in a:
            self.assertEqual(a[h]["mixes"], b[h]["mixes"])


if __name__ == "__main__":
    unittest.main()
