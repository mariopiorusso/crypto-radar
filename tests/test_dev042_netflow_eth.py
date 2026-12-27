"""DEV-042 (R4 netflow rule on ETH): synthetic-only unittest tests (no network, no data/ files)."""
import datetime as dt
import json
import math
import random
import unittest

from research.netflow_eth import core, fetch, run
from research.netflow_regime import core as nf
from research.regime_filter import core as rf

DAY = dt.timedelta(days=1)


def synth_flows(start, end, seed=1, spikes=()):
    rng = random.Random(seed)
    fin, fout = {}, {}
    d = start
    while d <= end:
        fin[d] = 1000 + rng.gauss(0, 50)
        fout[d] = 1000 + rng.gauss(0, 50)
        if d in spikes:
            fin[d] += 5000
        d += DAY
    return fin, fout


def synth_close(start, end, seed=2, p0=100.0):
    rng = random.Random(seed)
    out, p, d = {}, p0, start
    while d <= end:
        p *= math.exp(rng.gauss(0.0005, 0.04))
        out[d] = p
        d += DAY
    return out


class TestRuleUnchanged(unittest.TestCase):
    def test_dev032_constants_reused(self):
        self.assertEqual((nf.Z_THRESHOLD, nf.WINDOW, nf.HISTORY, nf.MIN_HISTORY), (2.0, 7, 365, 330))
        self.assertEqual(run.LAGS, {"lag2_primary": 2, "lag9_robustness": 9})
        self.assertEqual(run.COSTS, {"primary_0.2pct": 0.002, "secondary_0.5pct": 0.005})
        self.assertEqual(run.SIM_START, dt.date(2018, 3, 1))

    def test_constants_match_plan(self):
        plan = json.loads(run.PLAN.read_text("utf-8"))
        w = plan["windows"]
        self.assertEqual(run.WINDOWS["deciding"][0].isoformat(), w["deciding"]["from"])
        self.assertEqual(run.WINDOWS["deciding"][1].isoformat(), w["deciding"]["to_inclusive"])
        self.assertEqual(run.WINDOWS["replication"][0].isoformat(), w["replication"]["from"])
        self.assertEqual(run.WINDOWS["replication"][1].isoformat(), w["replication"]["to_inclusive"])
        for win in ("deciding", "replication"):
            self.assertEqual({y: [a.isoformat(), b.isoformat()] for y, (a, b) in run.YEARS[win].items()},
                             w[win]["years"])
        self.assertIn(run.API_SHA, plan["step1_access_findings"]["community_api"])
        self.assertIn(run.CSV_SHA, plan["step1_access_findings"]["csv_file"])
        self.assertEqual(plan["returns_and_costs"]["costs"], {"primary": 0.002, "secondary": 0.005})

    def test_plan_hash_recorded_and_crlf_safe(self):
        b = run.PLAN.read_bytes()
        rec = run.PLAN_SHA.read_text().split()[0]
        self.assertEqual(run.plan_digest(b), rec)
        self.assertEqual(run.plan_digest(b.replace(b"\n", b"\r\n")), rec)

    def test_no_lookahead_spike_acts_at_lag(self):
        s, e = dt.date(2016, 1, 1), dt.date(2018, 12, 31)
        spike = dt.date(2018, 6, 1)
        fin, fout = synth_flows(s, e, seed=11, spikes={spike})
        z = nf.z_series(nf.s7_series(fin, fout))
        self.assertGreater(z[spike], 2)
        for lag in (2, 9):
            raw = nf.raw_r4(z, lag)
            self.assertEqual(raw(spike + lag * DAY), rf.OFF)
            # one day earlier the decision sees Z(spike - 1), which carries no spike
            self.assertLessEqual(z[spike - DAY], 2)
            self.assertEqual(raw(spike + (lag - 1) * DAY), rf.ON)
        # truncating the flows after day t does not change Z up to t
        cut = {d: v for d, v in fin.items() if d <= spike}
        z2 = nf.z_series(nf.s7_series(cut, {d: v for d, v in fout.items() if d <= spike}))
        self.assertAlmostEqual(z2[spike], z[spike], places=12)

    def test_deciding_start_rule(self):
        fin, fout = synth_flows(dt.date(2015, 7, 30), dt.date(2019, 1, 31))
        self.assertEqual(run.deciding_start(nf.s7_series(fin, fout)), dt.date(2018, 9, 1))
        fin, fout = synth_flows(dt.date(2017, 10, 1), dt.date(2019, 1, 31))
        st = run.deciding_start(nf.s7_series(fin, fout))
        self.assertGreater(st, dt.date(2018, 9, 1))
        self.assertEqual(core.full_history_count(nf.s7_series(fin, fout), st - 9 * DAY), 365)


class TestStatistics(unittest.TestCase):
    def test_boot_matches_dev023_bootstrap_p(self):
        rng = random.Random(5)
        a = [rng.gauss(0.001, 0.03) for _ in range(400)]
        b = [x + rng.gauss(-0.0005, 0.01) for x in a]
        res = core.boot_sharpe_diff(a, b, b=300)
        self.assertEqual(res["p_one_sided"], rf.bootstrap_p(a, b, b=300))
        self.assertLessEqual(res["ci95"][0], res["ci95"][1])
        self.assertAlmostEqual(res["observed"], rf.sharpe(a) - rf.sharpe(b))

    def test_c4_needs_ceil_75pct_of_years(self):
        good = {"sharpe": 1.0, "max_drawdown": -0.1, "net_return": 0.5}
        bad = {"sharpe": 0.5, "max_drawdown": -0.1, "net_return": 0.5}
        bh = {"sharpe": 0.8, "max_drawdown": -0.2, "net_return": 0.5}
        five = {str(y): (good if y < 2022 else bad, bh) for y in range(2018, 2023)}  # 4 of 5
        self.assertTrue(core.criteria_c1_c5(good, bh, five, 0.01)["C4_years"])
        five["2021"] = (bad, bh)  # 3 of 5
        c = core.criteria_c1_c5(good, bh, five, 0.01)
        self.assertFalse(c["C4_years"])
        self.assertEqual(c["years_sharpe_needed"], 4)
        four = {str(y): (good if y < 2026 else bad, bh) for y in range(2023, 2027)}  # 3 of 4
        self.assertTrue(core.criteria_c1_c5(good, bh, four, 0.01)["C4_years"])
        self.assertFalse(core.criteria_c1_c5(good, bh, four, 0.05)["C5_p"])

    def test_window_and_overall_verdicts(self):
        ok = {k: True for k in ("C1_sharpe", "C2_drawdown", "C3_return", "C4_years", "C5_p")}
        self.assertEqual(core.window_result(ok, True, True, 5), "PASS")
        self.assertEqual(core.window_result(ok, True, True, 4), "INCONCLUSIVE")
        self.assertEqual(core.window_result(ok, False, True, 9), "FAIL")
        self.assertEqual(core.window_result(ok, True, False, 9), "FAIL")
        self.assertEqual(core.window_result({**ok, "C2_drawdown": False}, True, True, 9), "FAIL")
        self.assertEqual(core.overall_verdict("PASS", "PASS"), "PASS")
        self.assertEqual(core.overall_verdict("PASS", "FAIL"), "INCONCLUSIVE")
        self.assertEqual(core.overall_verdict("FAIL", "PASS"), "INCONCLUSIVE")
        self.assertEqual(core.overall_verdict("FAIL", "INCONCLUSIVE"), "INCONCLUSIVE")
        self.assertEqual(core.overall_verdict("FAIL", "FAIL"), "FAIL")


class TestEndToEndSynthetic(unittest.TestCase):
    def test_evaluate_and_comparisons_run(self):
        s, e = dt.date(2015, 7, 30), dt.date(2019, 6, 30)
        spikes = {dt.date(2018, 10, 1) + k * 37 * DAY for k in range(7)}
        fin, fout = synth_flows(s, e, spikes=spikes)
        close = synth_close(dt.date(2018, 1, 1), e)
        btc = synth_close(dt.date(2018, 1, 1), e, seed=3)
        z = nf.z_series(nf.s7_series(fin, fout))
        start, end = dt.date(2018, 9, 1), e
        years = {"2018": (start, dt.date(2018, 12, 31)), "2019": (dt.date(2019, 1, 1), e)}
        res, states = run.evaluate_lag(z, close, 2, start, end, years)
        self.assertGreaterEqual(res["n_risk_off_spells"], 5)
        self.assertIn("eth_return_during_spell", res["spells"][0])
        cmp_ = run.comparisons(states, close, btc, start, end, years)
        p = cmp_["by_cost"]["primary_0.2pct"]
        self.assertAlmostEqual(p["before_tax"]["constant_mix"]["share_held"], res["on_fraction"])
        self.assertIn("C6_r4_sharpe_above_mix", p)
        self.assertEqual(set(p["chance_dd_over_30pct_in_5y"]), {"r4_lag2", "constant_mix", "eth_hold", "btc_hold_pb1"})
        # tax never increases the final value; gains taxed only when realised
        for k in ("r4_lag2", "constant_mix", "eth_hold", "btc_hold_pb1"):
            self.assertLessEqual(p["after_flat_31pct_tax_parameter"][k]["total_return"],
                                 p["before_tax"][k]["total_return"] + 1e-12)
        # R4 simulate() before tax with no switches equals ETH hold
        always = {d: rf.ON for d in states}
        a = run.comparisons(always, close, btc, start, end, years)["by_cost"]["primary_0.2pct"]["before_tax"]
        self.assertAlmostEqual(a["r4_lag2"]["total_return"], a["eth_hold"]["total_return"])

    def test_pb1_beat_eligible_years(self):
        start, end = dt.date(2018, 9, 1), dt.date(2020, 12, 31)
        close = synth_close(dt.date(2018, 8, 1), end)
        r = rf.btc_returns(close, start, end)
        states = {d: rf.ON for d in rf.daterange(start, end)}
        years = {"2018": (start, dt.date(2018, 12, 31)), "2019": (dt.date(2019, 1, 1), dt.date(2019, 12, 31)),
                 "2020": (dt.date(2020, 1, 1), end)}
        b = core.pb1_beat(states, r, r, start, end, years, 0.002)
        self.assertFalse(b["per_year"]["2018"]["eligible_26_weeks"])
        self.assertTrue(b["per_year"]["2019"]["eligible_26_weeks"])
        self.assertEqual(b["years_needed"], 2)
        self.assertFalse(b["beats_pb1"])  # same asset, higher cost than PB1 -> cannot beat


class TestFetchHelpers(unittest.TestCase):
    def test_flow_days_and_gaps(self):
        rows = [{"time": "2020-01-01T00:00:00Z", "FlowInExNtv": "1", "FlowOutExNtv": "2"},
                {"time": "2020-01-02T00:00:00Z", "FlowInExNtv": "", "FlowOutExNtv": "2"},
                {"time": "2020-01-03T00:00:00Z", "FlowInExNtv": "1", "FlowOutExNtv": "2"}]
        f = fetch.flow_days(rows)
        self.assertEqual(f["flow_days"], 2)
        self.assertEqual(f["flow_gaps"], [["2020-01-01", "2020-01-03"]])

    def test_vintage_compare(self):
        c = [{"time": "2020-01-01", "FlowInExNtv": "10", "FlowOutExNtv": "5"},
             {"time": "2020-01-02", "FlowInExNtv": "10", "FlowOutExNtv": "5"}]
        a = [{"time": "2020-01-01", "FlowInExNtv": "10", "FlowOutExNtv": "5"},
             {"time": "2020-01-02", "FlowInExNtv": "12", "FlowOutExNtv": "5"}]
        v = fetch.vintage_compare(c, a)
        self.assertEqual((v["common_days"], v["days_any_value_differs"], v["max_abs_netflow_diff_eth"]), (2, 1, 2.0))

    def test_months(self):
        self.assertEqual(fetch.months("2018-11", "2019-02"), ["2018-11", "2018-12", "2019-01", "2019-02"])


if __name__ == "__main__":
    unittest.main()
