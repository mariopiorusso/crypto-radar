"""DEV-035 funding-carry engine (stdlib only), implementing docs/prereg/dev-035-plan.json (PR-DEV035-v1).

Days are datetime.date objects. Prices are dicts date -> (open, high, low, close).
Funding is a sorted list of (unix_seconds, rate). Bills are a sorted list of (date, percent).
"""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import io
import math
import random
import statistics
import zipfile
from typing import Iterable, Optional

DAY = dt.timedelta(days=1)
ASSETS = ("BTCUSDT", "ETHUSDT")
MARGIN_FRACTION = 0.5          # idle margin = 0.5 * short notional
MAINT_RATE = 0.01              # assumed maintenance margin rate for the liquidation check
C2_PREMIUM = 0.03              # C2: funding must exceed bill + 3 percentage points
MIN_EVENTS = 18                # C2: minimum funding events in the 7-day window


# ---------------------------------------------------------------- parsing
def _ts_to_s(v: str) -> float:
    x = int(float(v))
    if x >= 10 ** 14:      # microseconds (Binance spot from 2025)
        x //= 1000
    return x / 1000.0


def utc_date(ts_s: float) -> dt.date:
    return dt.datetime.fromtimestamp(ts_s, dt.timezone.utc).date()


def _zip_lines(path) -> list[str]:
    with zipfile.ZipFile(path) as z:
        return z.read(z.namelist()[0]).decode().splitlines()


def parse_klines_lines(lines: Iterable[str]) -> dict:
    out = {}
    for line in lines:
        if not line or not line[0].isdigit():
            continue  # header
        f = line.split(",")
        out[utc_date(_ts_to_s(f[0]))] = (float(f[1]), float(f[2]), float(f[3]), float(f[4]))
    return out


def load_klines(paths) -> dict:
    out = {}
    for p in paths:
        out.update(parse_klines_lines(_zip_lines(p)))
    return out


def parse_funding_lines(lines: Iterable[str]) -> list[tuple[float, float]]:
    out = []
    for line in lines:
        if not line or not line[0].isdigit():
            continue
        f = line.split(",")
        out.append((_ts_to_s(f[0]), float(f[2])))
    return out


def load_funding(paths) -> list[tuple[float, float]]:
    rows = {}
    for p in paths:
        for t, r in parse_funding_lines(_zip_lines(p)):
            rows[t] = r
    return sorted(rows.items())


def parse_bills_text(text: str) -> list[tuple[dt.date, float]]:
    rd = csv.DictReader(io.StringIO(text))
    out = []
    for row in rd:
        v = (row.get("13 WEEKS COUPON EQUIVALENT") or "").strip()
        if not v:
            continue
        m, d, y = map(int, row["Date"].split("/"))
        out.append((dt.date(y, m, d), float(v)))
    return out


def load_bills(paths) -> list[tuple[dt.date, float]]:
    rows = {}
    for p in paths:
        with open(p, encoding="utf-8-sig") as fh:
            rows.update(parse_bills_text(fh.read()))
    return sorted(rows.items())


# ---------------------------------------------------------------- lookups (no lookahead)
class Bills:
    def __init__(self, rows: list[tuple[dt.date, float]]):
        self.dates = [d for d, _ in rows]
        self.vals = [v for _, v in rows]

    def before(self, d: dt.date) -> float:
        """Latest rate (percent) published on a date strictly before d."""
        i = bisect.bisect_left(self.dates, d)
        if i == 0:
            raise ValueError(f"no bill rate before {d}")
        return self.vals[i - 1]


class Funding:
    def __init__(self, rows: list[tuple[float, float]]):
        self.ts = [t for t, _ in rows]
        self.rate = [r for _, r in rows]

    def window(self, start_s: float, end_s: float) -> list[float]:
        """Rates with start_s <= calc_time < end_s."""
        return self.rate[bisect.bisect_left(self.ts, start_s):bisect.bisect_left(self.ts, end_s)]


def day_start_s(d: dt.date) -> float:
    return dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp()


def first_monday(d: dt.date) -> dt.date:
    return d + dt.timedelta(days=(7 - d.weekday()) % 7)


def daterange(a: dt.date, b: dt.date):
    while a <= b:
        yield a
        a += DAY


def funding_annualised(f: Funding, monday: dt.date) -> tuple[Optional[float], int]:
    """Mean funding of the previous 7 days annualised: sum(rates in [Mon-7d, Mon)) * 365/7."""
    end = day_start_s(monday)
    vals = f.window(end - 7 * 86400, end)
    if len(vals) < MIN_EVENTS:
        return None, len(vals)
    return sum(vals) * 365 / 7, len(vals)


def c2_signal(funding: dict, bills: Bills, monday: dt.date) -> dict:
    fa = {a: funding_annualised(funding[a], monday) for a in ASSETS}
    b = bills.before(monday) / 100
    if any(v is None for v, _ in fa.values()):
        return {"on": False, "F": None, "B": b, "n_events": {a: n for a, (_, n) in fa.items()}}
    F = sum(v for v, _ in fa.values()) / len(ASSETS)
    return {"on": F > b + C2_PREMIUM, "F": F, "B": b, "F_asset": {a: v for a, (v, _) in fa.items()}}


# ---------------------------------------------------------------- simulation
def simulate(spot: dict, perp: dict, funding: dict, bills: Bills, start: dt.date, end: dt.date,
             rule: str, cost_unit: float) -> dict:
    """Run rule 'C1' or 'C2' from the first Monday >= start through end. cost_unit = cost per $ traded."""
    d0 = first_monday(start)
    for a in ASSETS:
        for d in daterange(d0 - DAY, end):
            if d not in spot[a] or d not in perp[a]:
                raise ValueError(f"missing kline {a} {d}")
    E = 1.0
    qs = {a: 0.0 for a in ASSETS}
    qp = {a: 0.0 for a in ASSETS}
    on = False
    liq = {a: None for a in ASSETS}  # per-week tracking: P0, hmax, cum_funding
    days, decisions, liquidations = [], [], []
    worst = {a: {"rise": 0.0, "week": None, "min_margin_ratio": math.inf} for a in ASSETS}
    costs_paid = 0.0
    switches = 0
    for d in daterange(d0, end):
        E_prev = E
        if d.weekday() == 0:
            if rule == "C1":
                target, info = True, {}
            else:
                info = c2_signal(funding, bills, d)
                target = info["on"]
            decisions.append({"monday": d.isoformat(), "on": target,
                              **{k: v for k, v in info.items() if k in ("F", "B")}})
            traded = 0.0
            if target:
                for a in ASSETS:
                    S, P = spot[a][d - DAY][3], perp[a][d - DAY][3]
                    n = E / len(ASSETS) / (1 + MARGIN_FRACTION)
                    ns, np_ = n / S, n / P
                    traded += abs(ns - qs[a]) * S + abs(np_ - qp[a]) * P
                    qs[a], qp[a] = ns, np_
                    liq[a] = {"P0": P, "hmax": P, "cumf": 0.0, "week": d.isoformat()}
            elif on:
                for a in ASSETS:
                    S, P = spot[a][d - DAY][3], perp[a][d - DAY][3]
                    traded += qs[a] * S + qp[a] * P
                    qs[a] = qp[a] = 0.0
                    liq[a] = None
            if target != on and d != d0:
                switches += 1
            on = target
            c = traded * cost_unit
            E -= c
            costs_paid += c
        if on:
            pnl = 0.0
            for a in ASSETS:
                sc, sp = spot[a][d][3], spot[a][d - DAY][3]
                pc, pp = perp[a][d][3], perp[a][d - DAY][3]
                fsum = sum(funding[a].window(day_start_s(d), day_start_s(d) + 86400))
                fund = fsum * qp[a] * pp
                pnl += qs[a] * (sc - sp) - qp[a] * (pc - pp) + fund
                w = liq[a]
                w["hmax"] = max(w["hmax"], perp[a][d][1])
                w["cumf"] += fund
                q, P0, H = qp[a], w["P0"], w["hmax"]
                rise = H / P0 - 1
                meq = MARGIN_FRACTION * q * P0 + q * (P0 - H) + w["cumf"]
                ratio = meq / (q * H)
                if rise > worst[a]["rise"]:
                    worst[a].update(rise=rise, week=w["week"])
                worst[a]["min_margin_ratio"] = min(worst[a]["min_margin_ratio"], ratio)
                if meq < MAINT_RATE * q * H and not w.get("liquidated"):
                    w["liquidated"] = True
                    liquidations.append({"asset": a, "week": w["week"], "day": d.isoformat(),
                                         "rise": rise, "margin_ratio": ratio})
            E += pnl
        else:
            E += E * bills.before(d) / 100 / 365
        if d == end and on:
            c = sum(qs[a] * spot[a][d][3] + qp[a] * perp[a][d][3] for a in ASSETS) * cost_unit
            E -= c
            costs_paid += c
        days.append({"date": d, "r": E / E_prev - 1, "rb": bills.before(d) / 100 / 365,
                     "equity": E, "on": on})
    return {"rule": rule, "cost_unit": cost_unit, "start": d0, "end": end, "days": days,
            "decisions": decisions, "liquidations": liquidations, "worst": worst,
            "costs_paid": costs_paid, "switches": switches,
            "weeks_on": sum(1 for x in decisions if x["on"]), "weeks": len(decisions)}


# ---------------------------------------------------------------- statistics
def ann_excess(days: list[dict]) -> float:
    if not days:
        return float("nan")
    return 365 * statistics.fmean(x["r"] - x["rb"] for x in days)


def max_drawdown(equity: list[float], start: float = 1.0) -> float:
    peak, mdd = start, 0.0
    for e in equity:
        peak = max(peak, e)
        mdd = min(mdd, e / peak - 1)
    return mdd


def cagr(growth: float, ndays: int) -> float:
    return growth ** (365 / ndays) - 1


def block_bootstrap(e: list[float], block: int = 28, n_boot: int = 10000, seed: int = 35) -> dict:
    """Circular block bootstrap of 365*mean(e)."""
    n = len(e)
    pre = [0.0]
    for v in e + e:
        pre.append(pre[-1] + v)
    rng = random.Random(seed)
    k_full, rem = divmod(n, block)
    stats = []
    for _ in range(n_boot):
        tot = 0.0
        for _k in range(k_full):
            s = rng.randrange(n)
            tot += pre[s + block] - pre[s]
        if rem:
            s = rng.randrange(n)
            tot += pre[s + rem] - pre[s]
        stats.append(365 * tot / n)
    stats.sort()
    lo = stats[int(0.025 * n_boot)]
    hi = stats[int(0.975 * n_boot) - 1]
    p = (1 + sum(1 for s in stats if s <= 0)) / (n_boot + 1)
    return {"lo95": lo, "hi95": hi, "p_one_sided": p, "block": block, "n_boot": n_boot, "seed": seed}


def holm(pvals: dict) -> dict:
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m = len(items)
    out, running = {}, 0.0
    for i, (k, p) in enumerate(items):
        running = max(running, min(1.0, (m - i) * p))
        out[k] = running
    return out


def summarize(sim: dict, halves: Optional[dict] = None) -> dict:
    days = sim["days"]
    n = len(days)
    g = days[-1]["equity"]
    gb = math.prod(1 + x["rb"] for x in days)
    r = [x["r"] for x in days]
    e = [x["r"] - x["rb"] for x in days]
    sd_e = statistics.stdev(e)
    years = {}
    for y in sorted({x["date"].year for x in days}):
        sub = [x for x in days if x["date"].year == y]
        prev = days[days.index(sub[0]) - 1]["equity"] if days.index(sub[0]) > 0 else 1.0
        years[str(y)] = {"days": len(sub), "ann_excess": ann_excess(sub),
                         "return": sub[-1]["equity"] / prev - 1,
                         "bill_return": math.prod(1 + x["rb"] for x in sub) - 1,
                         "weeks_on_frac": sum(1 for x in sub if x["on"]) / len(sub)}
    out = {"rule": sim["rule"], "cost_unit": sim["cost_unit"], "first_day": days[0]["date"].isoformat(),
           "last_day": days[-1]["date"].isoformat(), "n_days": n,
           "total_return": g - 1, "cagr": cagr(g, n), "bill_cagr": cagr(gb, n),
           "ann_excess": ann_excess(days), "ann_vol": statistics.stdev(r) * math.sqrt(365),
           "sharpe_excess": statistics.fmean(e) / sd_e * math.sqrt(365) if sd_e > 0 else None,
           "sharpe_rf0": statistics.fmean(r) / statistics.stdev(r) * math.sqrt(365),
           "max_drawdown": max_drawdown([x["equity"] for x in days]),
           "costs_paid_frac_of_start": sim["costs_paid"], "switches": sim["switches"],
           "weeks_on": sim["weeks_on"], "weeks": sim["weeks"],
           "liquidations": sim["liquidations"],
           "worst_rise_vs_short": {a: {"rise": w["rise"], "week": w["week"],
                                       "min_margin_ratio": None if math.isinf(w["min_margin_ratio"])
                                       else w["min_margin_ratio"]}
                                   for a, w in sim["worst"].items()},
           "years": years}
    if halves:
        out["halves"] = {}
        for h, (a, b) in halves.items():
            sub = [x for x in days if a <= x["date"] <= b]
            out["halves"][h] = {"first": sub[0]["date"].isoformat(), "last": sub[-1]["date"].isoformat(),
                                "ann_excess": ann_excess(sub)}
    return out


def pb1(spot_btc: dict, start: dt.date, end: dt.date, side_cost: float = 0.0015) -> dict:
    """BTC spot buy-and-hold over the same days: buy at the close before the first day, sell at end close."""
    d0 = first_monday(start)
    eq, E = [], (1 - side_cost)
    rs = []
    for d in daterange(d0, end):
        r = spot_btc[d][3] / spot_btc[d - DAY][3] - 1
        Eprev = E
        E *= 1 + r
        if d == end:
            E *= 1 - side_cost
        rs.append(E / Eprev - 1)
        eq.append(E)
    n = len(rs)
    return {"total_return": E - 1, "cagr": cagr(E, n),
            "sharpe_rf0": statistics.fmean(rs) / statistics.stdev(rs) * math.sqrt(365),
            "max_drawdown": max_drawdown(eq, 1 - side_cost), "n_days": n}
