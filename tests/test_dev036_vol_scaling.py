"""DEV-036 tests on synthetic prices (no network, no real data needed)."""
import datetime as dt
import math
import random
import statistics

import pytest

from research.vol_scaling import core, run

D = dt.date
DAY = dt.timedelta(days=1)


def synth(start=D(2010, 1, 1), n=900, seed=1, vol_shift_day=600):
    rng = random.Random(seed)
    p, x = {}, 100.0
    for i in range(n):
        d = start + i * DAY
        s = 0.02 if i < vol_shift_day else 0.06
        x *= math.exp(rng.gauss(0, s))
        p[d] = x
    return p


def test_V_and_M_match_definitions():
    p = synth()
    sig = core.Signal(p)
    d = D(2011, 6, 1)
    rs = [math.log(p[d - k * DAY] / p[d - (k + 1) * DAY]) for k in range(30)]
    assert sig.V(d) == pytest.approx(statistics.stdev(rs) * math.sqrt(365))
    vs = [sig.V(d - j * DAY) for j in range(1, 366)]
    assert sig.M(d) == pytest.approx(statistics.median(vs))
    assert sig.target(d) == pytest.approx(min(1.0, sig.M(d) / sig.V(d)))


def test_undefined_before_warmup():
    p = synth()
    sig = core.Signal(p)
    assert sig.V(D(2010, 1, 20)) is None
    assert sig.target(D(2010, 12, 1)) is None


def test_target_uses_no_future_prices():
    p = synth()
    s = D(2011, 9, 4)  # a Sunday
    t0 = core.Signal(p).target(s)
    q = dict(p)
    for d in list(q):
        if d > s:
            q[d] *= 3.0 if d.day % 2 else 0.2
    assert core.Signal(q).target(s) == t0


def test_high_vol_lowers_exposure():
    p = synth(n=900, vol_shift_day=600)
    sig = core.Signal(p)
    assert sig.target(D(2010, 1, 1) + 640 * DAY) < 0.6


def test_hold_is_single_trade_buy_and_hold():
    p = synth()
    start, end = D(2011, 8, 1), D(2011, 12, 31)
    assert start.weekday() == 0
    sim = core.simulate(p, start, end, 0.002, lambda s: 1.0)
    assert len(sim["trades"]) == 1
    assert core.net_return(sim["rets"]) == pytest.approx(p[end] / p[start - DAY] * 0.998 - 1)
    assert all(w == pytest.approx(1.0) for w in sim["weights"])


def test_cash_zero_and_band():
    p = synth()
    start, end = D(2011, 8, 1), D(2011, 10, 31)
    sim = core.simulate(p, start, end, 0.002, lambda s: 0.05)  # below the 10pp band from cash
    assert sim["trades"] == [] and all(r == 0 for r in sim["rets"])
    sim = core.simulate(p, start, end, 0.005, lambda s: 0.5)
    first = sim["trades"][0]
    assert first["traded"] == pytest.approx(0.5)
    r0 = p[start] / p[start - DAY] - 1
    assert sim["rets"][0] == pytest.approx((1 + 0.5 * r0) * (1 - 0.005 * 0.5) - 1)
    for t in sim["trades"][1:]:
        assert t["traded"] >= 0.10 - 1e-12


def test_weight_drift():
    p = {D(2011, 1, 2): 100.0, D(2011, 1, 3): 100.0, D(2011, 1, 4): 200.0, D(2011, 1, 5): 200.0}
    sim = core.simulate(p, D(2011, 1, 3), D(2011, 1, 5), 0.0, lambda s: 0.5)
    assert sim["weights"][1] == pytest.approx(0.5)
    assert sim["weights"][2] == pytest.approx(2 / 3)
    assert sim["end_weight"] == pytest.approx(2 / 3)


def test_rejects_non_monday_start():
    with pytest.raises(ValueError):
        core.simulate(synth(), D(2011, 8, 2), D(2011, 9, 1), 0.002, lambda s: 1.0)


def test_metrics_and_bootstrap():
    rets = [0.01, -0.02, 0.03, -0.01]
    assert core.max_drawdown(rets) == pytest.approx(-0.02)
    m = statistics.fmean(rets)
    assert core.sharpe(rets) == pytest.approx(m / statistics.stdev(rets) * math.sqrt(365))
    rng = random.Random(3)
    a = [rng.gauss(0.001, 0.02) for _ in range(300)]
    assert core.bootstrap_p(a, a, nb=50) == 1.0
    b = [x - 0.01 for x in a]
    assert core.bootstrap_p(a, b, nb=50) < 0.05


def test_verdict_logic():
    r = {"sharpe": 1.0, "max_drawdown": -0.3}
    h = {"sharpe": 0.8, "max_drawdown": -0.6}
    c = {"sharpe": 0.9, "max_drawdown": -0.34}
    ok = core.window_checks(r, h, c, 0.01, True)
    assert ok["window_pass"]
    assert not core.window_checks(r, h, {"sharpe": 0.9, "max_drawdown": -0.32}, 0.01, True)["window_pass"]
    assert not core.window_checks(r, h, c, 0.06, True)["window_pass"]
    assert core.window_checks(r, h, c, 0.06, False)["window_pass"]
    assert core.overall_verdict(True, True) == "PASS"
    assert core.overall_verdict(True, False) == "INCONCLUSIVE"
    assert core.overall_verdict(False, True) == "INCONCLUSIVE"
    assert core.overall_verdict(False, False) == "FAIL"


def test_beat_rule_runs():
    p = synth(n=1100)
    start, end = D(2011, 8, 1), D(2012, 9, 30)
    sim = core.simulate(p, start, end, 0.002, core.Signal(p).target)
    out = core.beat_rule(sim, p, {"2012": (D(2012, 1, 1), end)}, 0.002, 1)
    assert set(out["checks"]) == {"a_cagr", "b_sharpe", "c_drawdown", "d_years"}


def test_plan_hash_matches_record():
    assert run.plan_digest() == run.PLAN_SHA.read_text().split()[0]


def test_windows_start_on_monday():
    for s, _ in run.WINDOWS.values():
        assert s.weekday() == 0


def test_run_refuses_existing_output(tmp_path):
    f = tmp_path / "x.json"
    f.write_text("{}")
    with pytest.raises(SystemExit):
        run.evaluate("deciding", out_path=f)
