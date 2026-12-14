"""Tests for DEV-024 (research/slow_strategies). Synthetic data only, no network."""
import datetime as dt
import hashlib
import io
import pathlib
import zipfile

import math
import unittest

from research.slow_strategies import core, run

D = dt.date
ROOT = pathlib.Path(__file__).resolve().parents[1]


def approx(a, b, tol=1e-9):
    if isinstance(b, dict):
        return a.keys() == b.keys() and all(math.isclose(a[k], b[k], rel_tol=tol, abs_tol=tol) for k in b)
    return math.isclose(a, b, rel_tol=tol, abs_tol=tol)


def series(start, prices, vols=None):
    vols = vols or [1.0] * len(prices)
    return {start + dt.timedelta(days=i): (p, v) for i, (p, v) in enumerate(zip(prices, vols))}


def asset(name, start, prices, vols=None, data_end=None):
    c = series(start, prices, vols)
    end = data_end or max(c)
    segs = core.build_segments(name, c, end)
    assert len(segs) == 1
    return segs[0]


def test_plan_hash_recorded_and_matches(self=None):
    digest = hashlib.sha256((ROOT / "docs/prereg/dev-024-plan.json").read_bytes()).hexdigest()
    assert (ROOT / "docs/prereg/dev-024-plan.sha256").read_text().split()[0] == digest
    plan, d2 = run.verify_plan()
    assert d2 == digest and plan["id"] == "PR-DEV024-v1"
    assert "(d) Holm-adjusted p < 0.05" in plan["pass_fail_verbatim"]


def test_exclusions(self=None):
    assert core.exclusion_reason("USDCUSDT", "2018-12") == "stablecoin"
    assert core.exclusion_reason("EURUSDT", "2020-01") == "fiat"
    assert core.exclusion_reason("BTCUPUSDT", "2020-05") == "leveraged_token"
    assert core.exclusion_reason("JUPUSDT", "2024-01") is None
    assert core.exclusion_reason("SYRUPUSDT", "2025-05") is None
    assert core.exclusion_reason("AAPLBUSDT", "2026-07") == "tokenized_equity"
    assert core.exclusion_reason("YBUSDT", "2025-10") is None
    assert core.exclusion_reason("BTCUSDT", "2017-08") is None


def test_segments_split_on_7_day_gap_and_mark_ended(self=None):
    c = series(D(2020, 1, 1), [1.0] * 10)
    c.update(series(D(2020, 1, 17), [5.0] * 10))       # Jan 11..16 missing = 6 days -> same segment
    c.update(series(D(2020, 2, 3), [9.0] * 5))          # Jan 27..Feb 2 missing = 7 days -> new segment
    segs = core.build_segments("XUSDT", c, D(2020, 3, 1))
    assert [s.name for s in segs] == ["XUSDT", "XUSDT#2"]
    assert segs[0].last == D(2020, 1, 26) and segs[0].price(D(2020, 1, 14)) == 1.0  # forward fill
    assert segs[0].ended and segs[1].ended
    assert not core.build_segments("XUSDT", c, D(2020, 2, 7))[1].ended


def test_universe_point_in_time_history_and_volume_rank(self=None):
    t = D(2020, 6, 1)  # Monday
    old_lo = asset("AUSDT", D(2020, 1, 1), [1.0] * 200, [10.0] * 200)
    old_hi = asset("BUSDT", D(2020, 1, 1), [1.0] * 200, [20.0] * 200)
    young = asset("CUSDT", t - dt.timedelta(days=89), [1.0] * 120, [1e9] * 120)
    u = core.universe([old_lo, old_hi, young], t, top_n=1)
    assert [a.name for a in u] == ["BUSDT"]
    # volumes on/after t must not matter
    k = (t - old_lo.first).days
    old_lo.qvol[k:] = [1e12] * (len(old_lo.qvol) - k)
    assert [a.name for a in core.universe([old_lo, old_hi, young], t, top_n=1)] == ["BUSDT"]
    # needs a candle on t-1
    gone = asset("DUSDT", D(2020, 1, 1), [1.0] * 140, [1e9] * 140, data_end=D(2020, 12, 1))
    assert gone.last < t - core.DAY
    assert "DUSDT" not in [a.name for a in core.universe([gone, old_hi], t)]


def test_m1_m2_rank_windows(self=None):
    t = D(2020, 6, 1)
    start = D(2020, 1, 1)
    n = (t - start).days + 10

    def mk(name, r_mom, r_rev):
        p = [100.0] * n
        i28, i7 = (t - dt.timedelta(days=29) - start).days, (t - dt.timedelta(days=8) - start).days
        i0 = (t - dt.timedelta(days=1) - start).days
        for i in range(i28 + 1, n):
            p[i] = 100 * (1 + r_mom)
        for i in range(i7 + 1, n):
            p[i] = 100 * (1 + r_mom) * (1 + r_rev)
        p[i0 + 1:] = [999.0] * (n - i0 - 1)  # future prices must be ignored
        return asset(name, start, p)

    univ = [mk(f"S{i}USDT", r_mom=i / 100, r_rev=-i / 100) for i in range(10)]
    assert set(core.m1_target(univ, t)) == {"S9USDT", "S8USDT"}          # k = 10 // 5 = 2
    assert set(core.m2_target(univ, t)) == {"S9USDT", "S8USDT"}          # biggest 7d losers
    assert approx(core.ew_target(univ, t)["S0USDT"], 0.1)
    assert core.quintile_k(3) == 1 and core.quintile_k(50) == 10


def test_f1_trend_rule_uses_prior_close_only(self=None):
    start = D(2019, 1, 1)
    t = D(2019, 9, 2)
    k = (t - start).days
    up = asset("BTCUSDT", start, [float(i + 1) for i in range(k + 30)])
    assert core.f1_risk_on(up, t)
    down = [float(1000 - i) for i in range(k + 30)]
    down[k:] = [1e6] * 30                                 # day t onward is future
    assert not core.f1_risk_on(asset("BTCUSDT", start, down), t)
    assert not core.f1_risk_on(up, start + dt.timedelta(days=150))  # < 200 closes -> cash


def test_simulate_costs_and_forced_exit(self=None):
    start = D(2020, 1, 1)
    flat = asset("AUSDT", start, [10.0] * 60)
    dying = asset("BUSDT", start, [10.0] * 17, data_end=start + dt.timedelta(days=59))
    by = {a.name: a for a in (flat, dying)}
    ms = [D(2020, 1, 6), D(2020, 1, 13)]
    # all-in A: entry costs c/2, then flat
    r = core.simulate(ms, lambda t: {"AUSDT": 1.0}, by, 0.01)
    assert approx(r.weekly[0][1], -0.005)
    assert approx(r.weekly[1][1], 0.0) and approx(r.turnover[1], 0.0)
    # rotate A -> B in week 2: turnover 2, cost = 0.005 * 2; B ends Jan 17 (sold at that close)
    tg = {ms[0]: {"AUSDT": 1.0}, ms[1]: {"BUSDT": 1.0}}
    r = core.simulate(ms, lambda t: tg[t], by, 0.01)
    nav1 = 0.995
    assert approx(r.turnover[1], 2.0 + 0.99)
    assert approx(r.daily_nav[-1][1], nav1 * 0.99 * 0.995)
    assert r.cash_week == [False, False]
    # buy-and-hold: target None keeps holdings
    r = core.simulate(ms, lambda t: {"AUSDT": 1.0} if t == ms[0] else None, by, 0.01)
    assert r.turnover == [1.0, 0.0]
    # cash
    r = core.simulate(ms, lambda t: {}, by, 0.01)
    assert r.cash_week == [True, True] and r.daily_nav[-1][1] == 1.0


def test_metrics_and_stats(self=None):
    assert approx(core.max_drawdown([1, 2, 1, 3]), -0.5)
    assert core.sharpe([0.0, 0.0, 0.0]) == 0.0
    assert core.sortino([0.01, 0.02]) is None
    assert approx(core.compound([0.1, -0.1]), -0.01)
    assert core.block_bootstrap_p([0.01] * 50 + [-0.005] * 10, b=500) < 0.01
    assert core.block_bootstrap_p([-0.01] * 60, b=200) > 0.99
    assert approx(core.holm({"a": 0.01, "b": 0.04, "c": 0.03, "d": 0.5}),
        {"a": 0.04, "c": 0.09, "b": 0.09, "d": 0.5})


def test_criteria(self=None):
    yrs = lambda s: {y: {"sharpe": s} for y in core.TEST_YEARS}
    btc = {"cagr": 0.1, "sharpe": 0.5, "max_drawdown": -0.7, "net_total_return": 0.5, "years": yrs(0.5)}
    ew = {"cagr": 0.0, "sharpe": 0.2, "max_drawdown": -0.8, "net_total_return": 0.0, "years": yrs(0.2)}
    good = {"cagr": 0.2, "sharpe": 0.9, "max_drawdown": -0.5, "net_total_return": 0.9, "years": yrs(0.9)}
    assert core.criteria_m(good, btc, ew, 0.01)["verdict"] == "PASS"
    assert core.criteria_m(good, btc, ew, 0.06)["verdict"] == "FAIL"
    f1 = {"sharpe": 0.6, "max_drawdown": -0.5, "net_total_return": 0.35, "years": yrs(0.6)}
    assert core.criteria_f1(f1, btc)["verdict"] == "PASS"
    assert core.criteria_f1(dict(f1, net_total_return=0.34), btc)["verdict"] == "FAIL"
    neg = dict(btc, net_total_return=-0.3)
    assert core.criteria_f1(dict(f1, net_total_return=-0.31), neg)["verdict"] == "FAIL"


def test_mondays_and_zip_parsing(self=None):
    ms = run.mondays(*run.PERIODS["test"])
    assert ms[0] == D(2022, 1, 3) and ms[-1] == D(2026, 11, 23)
    ms = run.mondays(*run.PERIODS["in_sample"])
    assert ms[0] == D(2018, 1, 1) and ms[-1] == D(2021, 12, 20)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("x.csv", "open_time,o,h,l,c,v,ct,qv\n"
                            "1514764800000,1,1,1,2.5,1,0,7.0\n1735689600000000,1,1,1,3.5,1,0,8.0\n")
    rows = run.parse_zip(buf.getvalue())
    assert rows == {D(2018, 1, 1): (2.5, 7.0), D(2025, 1, 1): (3.5, 8.0)}


def load_tests(loader, tests, pattern):
    """Module-level test functions run as unittest FunctionTestCases (no pytest needed)."""
    suite = unittest.TestSuite()
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            suite.addTest(unittest.FunctionTestCase(fn, description=name))
    return suite

if __name__ == "__main__":
    unittest.main()
