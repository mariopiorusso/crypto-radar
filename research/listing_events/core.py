"""DEV-030 core (pure functions): fill prices, event returns, control, bootstrap, verdict.

Implements docs/prereg/dev-030-plan.json. Nothing here reads files or the network.
"""
from __future__ import annotations

import bisect
import datetime as dt
import random
import statistics
from typing import Optional

MIN = 60_000          # ms
HOUR = 3_600_000
FILL_TOLERANCE_MS = 10 * MIN
ENTRIES = {"E5m": 5 * MIN, "E30m": 30 * MIN, "E2h": 2 * HOUR}
EXITS = {"X24h": 24 * HOUR, "X7d": 7 * 24 * HOUR}
PRE_MS = -60 * MIN
COSTS = (0.002, 0.005, 0.010)
PRIMARY = ("E30m", "X24h", 0.005)
MIN_EVENTS = 100
MIN_CONTROL_MEMBERS = 25
BOOT_B = 10_000
BOOT_SEED = 30


def to_ms(iso: str) -> int:
    return int(dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


def ceil_minute(ms: int) -> int:
    return -(-ms // MIN) * MIN


def floor_hour(ms: int) -> int:
    return ms // HOUR * HOUR


def fill_price(minute_opens: dict, t_ms: int) -> Optional[float]:
    """Open of the first 1m candle whose open time is >= t (no lookahead: a fill at or after t),
    if it starts within FILL_TOLERANCE_MS of t."""
    if not minute_opens:
        return None
    keys = sorted(minute_opens) if not isinstance(minute_opens, _Sorted) else minute_opens.keys_sorted
    i = bisect.bisect_left(keys, ceil_minute(t_ms))
    if i == len(keys) or keys[i] - t_ms > FILL_TOLERANCE_MS:
        return None
    p = minute_opens[keys[i]]
    return p if p > 0 else None


class _Sorted(dict):
    """dict of {open_ms: open_price} with cached sorted keys."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.keys_sorted = sorted(self)


def sorted_series(d: dict) -> dict:
    return _Sorted(d)


def hour_price(hour_opens: dict, t_ms: int) -> Optional[float]:
    """Control price at t: open of the 1h candle starting at floor_hour(t) ("same hour")."""
    p = hour_opens.get(floor_hour(t_ms)) if hour_opens else None
    return p if p and p > 0 else None


def control_return(members: dict, e_ms: int, x_ms: int) -> tuple[Optional[float], int]:
    """Equal-weight mean of hour-aligned returns over members with both prices."""
    rs = []
    for hours in members.values():
        a, b = hour_price(hours, e_ms), hour_price(hours, x_ms)
        if a and b:
            rs.append(b / a - 1)
    if len(rs) < MIN_CONTROL_MEMBERS:
        return None, len(rs)
    return sum(rs) / len(rs), len(rs)


def event_returns(t0_ms: int, coin_minutes: dict, members: dict) -> dict:
    """Gross coin return, control return and n_members for every entry/exit pair, plus the
    pre-announcement price check and the descriptive pre-run and 24h->7d legs."""
    out: dict = {"pre_price": fill_price(coin_minutes, t0_ms + PRE_MS)}
    for en, eo in ENTRIES.items():
        pe = fill_price(coin_minutes, t0_ms + eo)
        for xn, xo in EXITS.items():
            px = fill_price(coin_minutes, t0_ms + xo)
            ctrl, n = control_return(members, t0_ms + eo, t0_ms + xo)
            out[f"{en}_{xn}"] = {"gross": (px / pe - 1) if pe and px else None, "control": ctrl, "n_ctrl": n}
    # descriptive legs
    p5 = fill_price(coin_minutes, t0_ms + ENTRIES["E5m"])
    pre = out["pre_price"]
    c, n = control_return(members, t0_ms + PRE_MS, t0_ms + ENTRIES["E5m"])
    out["PRE_to_E5m"] = {"gross": (p5 / pre - 1) if p5 and pre else None, "control": c, "n_ctrl": n}
    p24 = fill_price(coin_minutes, t0_ms + EXITS["X24h"])
    p7 = fill_price(coin_minutes, t0_ms + EXITS["X7d"])
    c, n = control_return(members, t0_ms + EXITS["X24h"], t0_ms + EXITS["X7d"])
    out["X24h_to_X7d"] = {"gross": (p7 / p24 - 1) if p7 and p24 else None, "control": c, "n_ctrl": n}
    return out


def excess(leg: dict, cost: float) -> Optional[float]:
    if leg.get("gross") is None or leg.get("control") is None:
        return None
    return leg["gross"] - cost - leg["control"]


def cluster_bootstrap_ci(values: list[float], clusters: list, b: int = BOOT_B, seed: int = BOOT_SEED,
                         alpha: float = 0.05) -> tuple[float, float]:
    """Percentile CI of the event-weighted mean, resampling announcement posts (clusters)."""
    groups: dict = {}
    for v, c in zip(values, clusters):
        groups.setdefault(c, []).append(v)
    g = [(sum(v), len(v)) for v in groups.values()]
    rng = random.Random(seed)
    k = len(g)
    means = []
    for _ in range(b):
        s = n = 0
        for _ in range(k):
            gs, gn = g[rng.randrange(k)]
            s += gs
            n += gn
        means.append(s / n)
    means.sort()
    return means[int(alpha / 2 * b)], means[int((1 - alpha / 2) * b) - 1]


def summarize(values: list[float], clusters: list) -> dict:
    if not values:
        return {"n": 0}
    lo, hi = cluster_bootstrap_ci(values, clusters) if len(values) > 1 else (None, None)
    h = len(values) // 2
    return {"n": len(values), "n_posts": len(set(clusters)), "mean": statistics.fmean(values),
            "median": statistics.median(values), "hit_rate": sum(v > 0 for v in values) / len(values),
            "ci95_low": lo, "ci95_high": hi,
            "first_half_mean": statistics.fmean(values[:h]) if h else None,
            "second_half_mean": statistics.fmean(values[h:]) if len(values) - h else None}


def verdict(s: dict) -> dict:
    checks = {
        "n_events_ge_100": s.get("n", 0) >= MIN_EVENTS,
        "mean_gt_0": (s.get("mean") or 0) > 0,
        "ci95_low_gt_0": (s.get("ci95_low") or 0) > 0,
        "first_half_gt_0": (s.get("first_half_mean") or 0) > 0,
        "second_half_gt_0": (s.get("second_half_mean") or 0) > 0,
    }
    return {"checks": checks, "verdict": "PASS" if all(checks.values()) else "FAIL"}
