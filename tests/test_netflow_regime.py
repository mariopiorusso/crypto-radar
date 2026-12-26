"""DEV-032 R4 netflow rule: synthetic-only tests (no network, no data/ files)."""
import datetime as dt
import statistics

from research.netflow_regime import core
from research.netflow_regime import run as r4run
from research.regime_filter import core as rf

D0 = dt.date(2020, 1, 1)
DAY = dt.timedelta(days=1)


def flows(n, spike_day=None, spike=0.0):
    fin, fout = {}, {}
    for i in range(n):
        d = D0 + i * DAY
        fin[d] = 100.0 + (i % 5)  # deterministic wiggle so stdev > 0
        fout[d] = 100.0
        if spike_day is not None and d == spike_day:
            fin[d] += spike
    return fin, fout


def test_s7_sums_last_seven_days_inclusive():
    fin, fout = flows(20)
    s7 = core.s7_series(fin, fout)
    d = D0 + 10 * DAY
    assert s7[d] == sum(fin[d - k * DAY] - fout[d - k * DAY] for k in range(7))
    assert D0 + 5 * DAY not in s7  # fewer than 7 days available


def test_z_uses_previous_365_excluding_current_ddof1():
    fin, fout = flows(800)
    s7 = core.s7_series(fin, fout)
    z = core.z_series(s7)
    d = D0 + 700 * DAY
    h = [s7[d - j * DAY] for j in range(1, 366)]
    assert abs(z[d] - (s7[d] - statistics.fmean(h)) / statistics.stdev(h)) < 1e-12
    # needs >= 330 history values: first z day is 6 + 330 days after D0
    assert min(z) == D0 + (6 + 330) * DAY


def test_lag_two_means_no_lookahead():
    spike_day = D0 + 600 * DAY
    fin, fout = flows(700, spike_day, spike=10_000.0)
    z = core.z_series(core.s7_series(fin, fout))
    raw = core.raw_r4(z, lag=2)
    assert z[spike_day] > 2
    assert raw(spike_day) == core.ON          # same-day spike unseen
    assert raw(spike_day + DAY) == core.ON    # day t-1 unseen
    assert raw(spike_day + 2 * DAY) == core.OFF
    raw9 = core.raw_r4(z, lag=9)
    assert raw9(spike_day + 8 * DAY) == core.ON and raw9(spike_day + 9 * DAY) == core.OFF


def test_undefined_signal_keeps_state_and_min_stay():
    states = rf.run_states(lambda d: core.OFF if d == D0 + 3 * DAY else None, D0, D0 + 20 * DAY)
    assert states[D0 + 2 * DAY] == core.ON  # min stay 7 from the initial day blocks day 3
    states = rf.run_states(lambda d: core.OFF if d >= D0 + 7 * DAY else None, D0, D0 + 20 * DAY)
    assert states[D0 + 7 * DAY] == core.OFF


def test_off_spells_counts_and_extends_running_spell():
    st = {}
    for i in range(30):
        st[D0 + i * DAY] = core.OFF if (2 <= i <= 6 or 15 <= i <= 20 or i >= 27) else core.ON
    sp = core.off_spells(st, D0 + 4 * DAY, D0 + 29 * DAY)
    assert sp == [(D0 + 2 * DAY, D0 + 6 * DAY), (D0 + 15 * DAY, D0 + 20 * DAY), (D0 + 27 * DAY, D0 + 29 * DAY)]


def test_final_verdict_rules():
    assert core.final_verdict(False, True, 9) == "FAIL"
    assert core.final_verdict(True, True, 5) == "PASS"
    assert core.final_verdict(True, True, 4) == "INCONCLUSIVE"
    assert core.final_verdict(True, False, 9) == "INCONCLUSIVE"


def test_pb1_pays_entry_and_exit():
    r = {D0 + i * DAY: 0.0 for i in range(10)}
    out = core.pb1_returns(r, D0, D0 + 9 * DAY)
    assert abs(rf.net_return(out) - ((1 - 0.0015) ** 2 - 1)) < 1e-12


def test_weekly_sharpe_uses_sunday_closes():
    days = [dt.date(2023, 1, 1) + i * DAY for i in range(29)]  # 2023-01-01 is a Sunday
    navs = [1.0 + 0.01 * i for i in range(29)]
    sun = [v for d, v in zip(days, navs) if d.weekday() == 6]
    assert len(sun) == 5
    assert core.weekly_sharpe(days, navs) > 0


def test_plan_hash_is_line_ending_independent():
    assert r4run.plan_digest(b'{"a": 1}\r\n') == r4run.plan_digest(b'{"a": 1}\n')


def test_recorded_plan_hash_matches():
    plan, digest = r4run.verify_plan()
    assert plan["id"] == "PR-DEV032-v1" and len(digest) == 64


def test_code_constants_match_plan():
    plan, _ = r4run.verify_plan()
    assert "Z(D - lag) > 2" in plan["rules"]["R4_exchange_netflow"]["risk_off_when"]
    assert (core.Z_THRESHOLD, core.WINDOW, core.HISTORY, core.MIN_HISTORY) == (2.0, 7, 365, 330)
    assert r4run.LAGS == {"lag2_primary": 2, "lag9_robustness": 9}
    assert plan["returns_and_costs"]["costs"] == {"primary": 0.002, "secondary": 0.005}
    assert list(r4run.COSTS.values()) == [0.002, 0.005]
    assert plan["periods"]["test"]["from"] == r4run.PERIODS["test"][0].isoformat()
    assert plan["periods"]["test"]["to_inclusive"] == r4run.PERIODS["test"][1].isoformat()
    assert r4run.CSV_SHA in plan["data"]["flows"]["segments"][0]["source"]
    assert r4run.API_SHA in plan["data"]["flows"]["segments"][1]["source"]


# unittest wrapper (pytest is not installed in this environment; pytest also collects the functions above)
import unittest  # noqa: E402


class NetflowRegimeTests(unittest.TestCase):
    pass


for _name, _fn in list(globals().items()):
    if _name.startswith("test_") and callable(_fn):
        setattr(NetflowRegimeTests, _name, staticmethod(_fn))
del _name, _fn  # otherwise the loader sees the class twice

if __name__ == "__main__":
    unittest.main()
