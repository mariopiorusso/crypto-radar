"""MIX-001 follow-up added after the run: worst fall on daily (not weekly) values.

  python -m research.fund_mix.daily_check <spy.csv> <div.csv> <btc.csv> <ibit.csv>
"""
import bisect
import datetime as dt
import sys

from research.fund_mix import run


def worst_fall(fund, btc, fund_start, btc_start, wf, wb, days, cost=0.0015):
    a, z = dt.date.fromisoformat(fund_start), dt.date.fromisoformat(btc_start)
    kf, kb = sorted(fund), sorted(btc)

    def at(series, keys, day):
        return series[keys[bisect.bisect_right(keys, day.isoformat()) - 1]]

    f, b, c = wf, wb, 1 - wf - wb - cost * (wf + wb)
    peak, worst, pf, pb = 1.0, 0.0, at(fund, kf, a), at(btc, kb, z)
    for i in range(1, days + 1):
        nf, nb = at(fund, kf, a + dt.timedelta(i)), at(btc, kb, z + dt.timedelta(i))
        f, b, pf, pb = f * nf / pf, b * nb / pb, nf, nb
        nav = f + b + c
        peak = max(peak, nav)
        worst = max(worst, 1 - nav / peak)
        if i % 28 == 0:
            c = nav * (1 - wf - wb) - cost * (abs(wf * nav - f) + abs(wb * nav - b))
            f, b = wf * nav, wb * nav
    return worst


if __name__ == "__main__":
    spy, div, cm, ibit = map(run.load, sys.argv[1:5])
    fund, btc = run.total_return(spy, div), run.splice_btc(cm, ibit)
    for m in ((0, 15), (30, 10), (35, 10), (40, 10), (20, 15)):
        print(m, [round(100 * worst_fall(fund, btc, fs, bs, m[0] / 100, m[1] / 100, n), 1) for fs, bs, n in (
            ("2000-03-24", "2017-12-15", 1820), ("2007-10-12", "2021-11-12", 1820),
            ("2018-01-05", "2018-01-05", 3269))])
