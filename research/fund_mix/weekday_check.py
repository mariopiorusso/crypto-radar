"""MIX-001 follow-up added after the run: does the week's closing day change the chance of a >30% fall?

  python -m research.fund_mix.weekday_check <spy.csv> <div.csv> <btc.csv> <ibit.csv>
Prints % of paths, 8/26/52-week blocks, for weeks closing Monday to Friday.
"""
import datetime as dt
import sys

import numpy as np

from research.fund_mix import run
from research.fund_mix.core import simulate

MIXES = ((0, 15), (30, 10), (35, 10), (40, 10), (20, 15))


def move(day: str, k: int) -> str:
    return (dt.date.fromisoformat(day) + dt.timedelta(k)).isoformat()


def shifted(series: dict, back: int) -> dict:
    """Relabel each date `back` days later, so Friday sampling reads the close `back` days before Friday."""
    return {move(d, back): v for d, v in series.items()}


if __name__ == "__main__":
    spy, div, cm, ibit = map(run.load, sys.argv[1:5])
    fund, btc = run.total_return(spy, div), run.splice_btc(cm, ibit)
    for back, day in ((4, "Mon"), (3, "Tue"), (2, "Wed"), (1, "Thu"), (0, "Fri")):
        f, b = shifted(fund, back), shifted(btc, back)
        w = lambda s, a, e=run.END: run.weekly(s, a, e)[1]
        hs = {"A": (w(f, "2018-01-05"), w(b, "2018-01-05"), True),
              "B": (w(f, "1996-02-02"), w(b, "2018-01-05"), False),
              "D": (w(f, "2010-12-31"), w(b, "2010-12-31"), True)}
        for name, h in hs.items():
            paths = [run.draw(h, k) for k in (8, 26, 52)]
            print(day, name, {f"{m[0]}/{m[1]}": [round(100 * float(np.mean(
                simulate(x, y, m[0] / 100, m[1] / 100)[1] > .3)), 1) for x, y in paths] for m in MIXES}, flush=True)
