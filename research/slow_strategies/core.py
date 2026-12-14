"""DEV-024 core: universe, rules, weekly simulator, metrics, bootstrap (pure Python).

Implements docs/prereg/dev-024-plan.json (PR-DEV024-v1). Nothing here reads files;
run.py loads the archive and calls these functions.
"""
from __future__ import annotations

import datetime as dt
import math
import random
import statistics
from dataclasses import dataclass, field
from typing import Callable, Optional

DAY = dt.timedelta(days=1)
WEEK = dt.timedelta(days=7)
GAP_DAYS = 7
MIN_HISTORY_DAYS = 90
VOL_WINDOW = 30
TOP_N = 50
SMA_N = 200

STABLE = {"BUSD", "USDC", "TUSD", "PAX", "USDP", "USDS", "USDSB", "DAI", "FDUSD", "UST", "USTC", "SUSD",
          "AEUR", "EURI", "BFUSD", "XUSD", "USD1", "RLUSD", "U", "KGST", "RWUSD", "USDEB", "PAXG", "XAUT"}
FIAT = {"EUR", "GBP", "AUD", "BKRW"}
LEVERAGED = set("""1INCHDOWN 1INCHUP AAVEDOWN AAVEUP ADADOWN ADAUP BCHDOWN BCHUP BEAR BNBBEAR BNBBULL BNBDOWN
BNBUP BTCDOWN BTCUP BULL DOTDOWN DOTUP EOSBEAR EOSBULL EOSDOWN EOSUP ETHBEAR ETHBULL ETHDOWN ETHUP FILDOWN FILUP
LINKDOWN LINKUP LTCDOWN LTCUP SUSHIDOWN SUSHIUP SXPDOWN SXPUP TRXDOWN TRXUP UNIDOWN UNIUP XLMDOWN XLMUP XRPBEAR
XRPBULL XRPDOWN XRPUP XTZDOWN XTZUP YFIDOWN YFIUP""".split())
TOKENIZED_FIRST_MONTH = "2026-06"


def base_of(symbol: str) -> str:
    return symbol[:-4] if symbol.endswith("USDT") else symbol


def is_tokenized_equity(symbol: str, first_month: str) -> bool:
    return base_of(symbol).endswith("B") and first_month >= TOKENIZED_FIRST_MONTH


def exclusion_reason(symbol: str, first_month: str) -> Optional[str]:
    b = base_of(symbol)
    if b in STABLE:
        return "stablecoin"
    if b in FIAT:
        return "fiat"
    if b in LEVERAGED:
        return "leveraged_token"
    if is_tokenized_equity(symbol, first_month):
        return "tokenized_equity"
    return None


# ---------------------------------------------------------------- assets
@dataclass
class Asset:
    """One contiguous segment of a symbol (gaps < GAP_DAYS). Prices forward-filled inside."""
    name: str
    symbol: str
    first: dt.date
    last: dt.date
    close: list            # dense, index = (day - first).days, forward-filled
    qvol: list             # dense, None where no candle
    ended: bool = False    # segment ends before the data end (delisted / long gap)

    def price(self, d: dt.date) -> Optional[float]:
        if d < self.first or d > self.last:
            return None
        return self.close[(d - self.first).days]

    def has_candle(self, d: dt.date) -> bool:
        return self.first <= d <= self.last and self.qvol[(d - self.first).days] is not None

    def median_qvol(self, start: dt.date, end: dt.date) -> Optional[float]:
        vals = []
        d = max(start, self.first)
        while d <= min(end, self.last):
            v = self.qvol[(d - self.first).days]
            if v is not None:
                vals.append(v)
            d += DAY
        return statistics.median(vals) if vals else None


def build_segments(symbol: str, candles: dict, data_end: dt.date) -> list[Asset]:
    """candles: {open_date: (close, quote_volume)} already truncated to <= data_end."""
    days = sorted(d for d, (c, _) in candles.items() if c > 0)
    if not days:
        return []
    groups, cur = [], [days[0]]
    for d in days[1:]:
        if (d - cur[-1]).days > GAP_DAYS:  # >= GAP_DAYS consecutive days without a candle
            groups.append(cur)
            cur = [d]
        else:
            cur.append(d)
    groups.append(cur)
    out = []
    for i, g in enumerate(groups):
        first, last = g[0], g[-1]
        n = (last - first).days + 1
        close, qvol = [None] * n, [None] * n
        prev = None
        for k in range(n):
            d = first + dt.timedelta(days=k)
            if d in candles and candles[d][0] > 0:
                prev = candles[d][0]
                qvol[k] = candles[d][1]
            close[k] = prev
        name = symbol if i == 0 else f"{symbol}#{i + 1}"
        out.append(Asset(name, symbol, first, last, close, qvol, ended=last < data_end))
    return out


def universe(assets: list[Asset], t: dt.date, top_n: int = TOP_N) -> list[Asset]:
    """Point-in-time universe at Monday t (uses candles with open date <= t-1 only)."""
    elig = []
    for a in assets:
        if a.first > t - dt.timedelta(days=MIN_HISTORY_DAYS) or not a.has_candle(t - DAY):
            continue
        m = a.median_qvol(t - dt.timedelta(days=VOL_WINDOW), t - DAY)
        if m is not None:
            elig.append((-m, a.name, a))
    elig.sort(key=lambda x: (x[0], x[1]))
    return [a for _, _, a in elig[:top_n]]


def price_at(a: Asset, t: dt.date, k: int) -> Optional[float]:
    """P(t - k days) = close of the candle with open date t-k-1 (forward-filled in segment)."""
    return a.price(t - dt.timedelta(days=k + 1))


def quintile_k(n: int) -> int:
    return max(1, n // 5) if n > 0 else 0


def _ranked(univ: list[Asset], t: dt.date, k_from: int, k_to: int) -> list[tuple[float, str, Asset]]:
    rows = []
    for a in univ:
        p0, p1 = price_at(a, t, k_from), price_at(a, t, k_to)
        if p0 and p1:
            rows.append((p1 / p0 - 1, a.name, a))
    return rows


def m1_target(univ: list[Asset], t: dt.date) -> dict:
    rows = _ranked(univ, t, 28, 7)
    rows.sort(key=lambda x: (-x[0], x[1]))
    k = quintile_k(len(univ))
    sel = rows[:k]
    return {a.name: 1 / len(sel) for _, _, a in sel} if sel else {}


def m2_target(univ: list[Asset], t: dt.date) -> dict:
    rows = _ranked(univ, t, 7, 0)
    rows.sort(key=lambda x: (x[0], x[1]))
    k = quintile_k(len(univ))
    sel = rows[:k]
    return {a.name: 1 / len(sel) for _, _, a in sel} if sel else {}


def ew_target(univ: list[Asset], t: dt.date) -> dict:
    return {a.name: 1 / len(univ) for a in univ} if univ else {}


def f1_risk_on(btc: Asset, t: dt.date, n: int = SMA_N) -> bool:
    """Prior close (open date t-1) above the mean of the 200 closes with open dates t-200..t-1."""
    if btc.first > t - dt.timedelta(days=n) or btc.last < t - DAY:
        return False
    closes = [btc.price(t - dt.timedelta(days=j)) for j in range(1, n + 1)]
    if any(c is None for c in closes):
        return False
    return closes[0] > sum(closes) / n


# ---------------------------------------------------------------- simulator
@dataclass
class SimResult:
    weekly: list = field(default_factory=list)       # (monday, return)
    daily_nav: list = field(default_factory=list)    # (date, nav) after each daily close; first = start
    turnover: list = field(default_factory=list)     # per week, incl. forced exits
    cost_paid: list = field(default_factory=list)    # per week, fraction of week-start NAV
    cash_week: list = field(default_factory=list)    # True if 100% cash at the rebalance
    holdings: list = field(default_factory=list)     # (monday, sorted names)


def simulate(mondays: list[dt.date], target_fn: Callable[[dt.date], Optional[dict]],
             by_name: dict, cost_rt: float) -> SimResult:
    """Weekly rebalanced long-only simulation.

    target_fn(t) -> {asset name: weight} (sum <= 1, rest cash), or None to keep holdings
    unchanged (buy-and-hold). Trades at close_{t-1}. Cost = cost_rt/2 per unit traded.
    """
    half = cost_rt / 2
    res = SimResult()
    shares: dict[str, float] = {}
    cash, nav = 1.0, 1.0
    res.daily_nav.append((mondays[0] - DAY, 1.0))
    for t in mondays:
        start_nav = nav
        vals = {n: s * by_name[n].price(t - DAY) for n, s in shares.items()}
        tgt = target_fn(t)
        turnover = 0.0
        if tgt is not None:
            names = set(vals) | set(tgt)
            turnover = sum(abs(tgt.get(n, 0.0) - vals.get(n, 0.0) / nav) for n in names)
            nav_after = nav - half * turnover * nav
            shares = {n: w * nav_after / by_name[n].price(t - DAY) for n, w in tgt.items() if w > 0}
            cash = nav_after - sum(w * nav_after for w in tgt.values() if w > 0)
            nav = nav_after
        res.cash_week.append(not shares)
        res.holdings.append((t, sorted(shares)))
        cost = half * turnover * start_nav
        # forced exits of segments that end on t-1 (bought/held at their last close)
        for n in [n for n in shares if by_name[n].ended and by_name[n].last <= t - DAY]:
            v = shares.pop(n) * by_name[n].price(by_name[n].last)
            cash += v * (1 - half)
            cost += v * half
            turnover += v / nav if nav else 0.0
        for j in range(7):
            d = t + dt.timedelta(days=j)
            val = 0.0
            for n in list(shares):
                a = by_name[n]
                v = shares[n] * a.price(min(d, a.last))
                if a.ended and a.last <= d:
                    shares.pop(n)
                    cash += v * (1 - half)
                    cost += v * half
                    turnover += v / max(start_nav, 1e-300)
                else:
                    val += v
            nav = cash + val
            res.daily_nav.append((d, nav))
        res.weekly.append((t, nav / start_nav - 1))
        res.turnover.append(turnover)
        res.cost_paid.append(cost / start_nav)
    return res


# ---------------------------------------------------------------- metrics
def sharpe(r: list[float]) -> float:
    if len(r) < 2:
        return 0.0
    sd = statistics.stdev(r)
    return 0.0 if sd == 0 else statistics.fmean(r) / sd * math.sqrt(52)


def sortino(r: list[float]) -> Optional[float]:
    if not r:
        return None
    dd = math.sqrt(sum(min(x, 0.0) ** 2 for x in r) / len(r))
    return None if dd == 0 else statistics.fmean(r) / dd * math.sqrt(52)


def max_drawdown(navs: list[float]) -> float:
    peak, mdd = navs[0], 0.0
    for v in navs:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    return mdd


def compound(r: list[float]) -> float:
    e = 1.0
    for x in r:
        e *= 1 + x
    return e - 1


def cagr(total: float, days: int) -> float:
    return (1 + total) ** (365 / days) - 1 if total > -1 else -1.0


def summarize(res: SimResult, gross: Optional[SimResult] = None) -> dict:
    r = [x for _, x in res.weekly]
    navs = [v for _, v in res.daily_nav]
    tot = navs[-1] / navs[0] - 1
    days = 7 * len(r)
    c = cagr(tot, days)
    mdd = max_drawdown(navs)
    out = {"weeks": len(r), "cagr": c, "net_total_return": tot,
           "volatility": statistics.stdev(r) * math.sqrt(52) if len(r) > 1 else 0.0,
           "sharpe": sharpe(r), "sortino": sortino(r), "max_drawdown": mdd,
           "calmar": c / abs(mdd) if mdd < 0 else None,
           "weekly_turnover": statistics.fmean(res.turnover) if res.turnover else 0.0,
           "cost_paid_per_year": sum(res.cost_paid) * 365 / days if days else 0.0,
           "share_weeks_in_cash": sum(res.cash_week) / len(r) if r else 0.0}
    if gross is not None:
        g = [v for _, v in gross.daily_nav]
        out["gross_cagr"] = cagr(g[-1] / g[0] - 1, days)
        out["cost_drag_cagr"] = out["gross_cagr"] - c
    by_year: dict[str, list[float]] = {}
    for t, x in res.weekly:
        by_year.setdefault(str(t.year), []).append(x)
    out["years"] = {y: {"return": compound(v), "sharpe": sharpe(v), "weeks": len(v)}
                    for y, v in sorted(by_year.items())}
    return out


# ---------------------------------------------------------------- statistics
def block_bootstrap_p(excess: list[float], block: int = 4, b: int = 10_000,
                      seed: int = 20261214) -> float:
    """One-sided circular block bootstrap p for mean(excess) <= 0."""
    n = len(excess)
    rng = random.Random(seed)
    nblocks = math.ceil(n / block)
    le = 0
    for _ in range(b):
        s = 0.0
        cnt = 0
        for _ in range(nblocks):
            st = rng.randrange(n)
            for k in range(block):
                if cnt == n:
                    break
                s += excess[(st + k) % n]
                cnt += 1
        if s / n <= 0:
            le += 1
    return (1 + le) / (b + 1)


def holm(pvals: dict) -> dict:
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m = len(items)
    out, running = {}, 0.0
    for i, (k, p) in enumerate(items):
        running = max(running, min(1.0, (m - i) * p))
        out[k] = running
    return out


# ---------------------------------------------------------------- verdicts
TEST_YEARS = ("2022", "2023", "2024", "2025", "2026")


def years_sharpe_better(s: dict, bench: dict) -> int:
    return sum(1 for y in TEST_YEARS
               if y in s["years"] and y in bench["years"]
               and s["years"][y]["sharpe"] > bench["years"][y]["sharpe"])


def criteria_m(s: dict, btc: dict, ew: dict, holm_p: float) -> dict:
    c = {"a_cagr_above_both": s["cagr"] > btc["cagr"] and s["cagr"] > ew["cagr"],
         "b_sharpe_above_both": s["sharpe"] > btc["sharpe"] and s["sharpe"] > ew["sharpe"],
         "c_mdd_not_deeper_than_btc": s["max_drawdown"] >= btc["max_drawdown"],
         "d_holm_p_below_0.05": holm_p < 0.05,
         "e_years_sharpe_above_btc": years_sharpe_better(s, btc)}
    c["e_at_least_3_of_5"] = c["e_years_sharpe_above_btc"] >= 3
    c["verdict"] = "PASS" if all(v for k, v in c.items() if k != "e_years_sharpe_above_btc") else "FAIL"
    return c


def criteria_f1(s: dict, btc: dict) -> dict:
    rb, rs = btc["net_total_return"], s["net_total_return"]
    c = {"1_sharpe_above_btc": s["sharpe"] > btc["sharpe"],
         "2_mdd_25pct_shallower": abs(s["max_drawdown"]) <= 0.75 * abs(btc["max_drawdown"]),
         "3_return_rule": rs >= 0.70 * rb if rb > 0 else rs > rb,
         "4_years_sharpe_above_btc": years_sharpe_better(s, btc)}
    c["4_at_least_3_of_5"] = c["4_years_sharpe_above_btc"] >= 3
    c["verdict"] = "PASS" if all(v for k, v in c.items() if k != "4_years_sharpe_above_btc") else "FAIL"
    return c
