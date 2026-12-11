"""CryptoRadar validation bench (offline research only; historical simulation, not realised P&L).

Judges any timestamped trading signal by money made after costs, against a same-hour random-coin
control and passive benchmarks (cash, BTC buy-and-hold). The trade rules are extracted unchanged from
the CRADAR-SNAPSHOT-002 decision-value study (research/cradar_snapshot_002/decision_value.py):

* entry  = first recorded price strictly AFTER the signal receipt time (within 15 min); no look-ahead
* exit   = +5% take-profit / -5% stop-loss on sampled prices, else close at 24 h
* costs  = round trip, deducted once per trade: 0.2% / 0.5% (base) / 1.0%
* control = every universe asset entered at every whole hour with identical rules; a signal trade's edge
  is its return minus the mean control trade of the same hour (fallback: next hour, then previous hour)
* CIs    = 95% bootstrap resampling whole UTC entry days (2000 reps, seed 7)
* a trade is only measured if its full 24 h horizon ends at or before the cutoff

Nothing here reads or writes production state, the scanner, scoring, alerts or the snapshot workflow.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import math
import random
import statistics as st
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

H = 3600
DAY = 24 * H
DEFAULT_COSTS = {'low_0.2pct': 0.002, 'base_0.5pct': 0.005, 'stressed_1.0pct': 0.010}
DROP_REASONS = ('no_price_series', 'no_entry_price', 'incomplete_horizon', 'no_exit_price', 'no_control')


# ---------------------------------------------------------------- inputs

@dataclass(frozen=True)
class SignalEvent:
    """One signal firing. `ts` is the UTC epoch second at which the signal was RECEIVED (known)."""
    signal: str
    asset: str
    ts: float
    direction: int = 1        # +1 long, -1 short
    size: float = 1.0         # relative capital weight in the portfolio comparison
    meta: dict = field(default_factory=dict, compare=False, hash=False)

    def __post_init__(self):
        if self.direction not in (1, -1):
            raise ValueError(f'direction must be +1 or -1, got {self.direction!r}')
        if not (isinstance(self.ts, (int, float)) and math.isfinite(self.ts)):
            raise ValueError(f'ts must be a finite epoch timestamp, got {self.ts!r}')
        if not (self.size > 0 and math.isfinite(self.size)):
            raise ValueError(f'size must be positive, got {self.size!r}')


@dataclass(frozen=True)
class Rules:
    """Frozen study rules. Do not change these when reproducing CRADAR-SNAPSHOT-002."""
    entry_tol: float = 15 * 60   # entry price must be within 15 min after the signal
    exit_tol: float = 30 * 60    # horizon price must be within 30 min after the target time
    hold: float = 24 * H
    tp: float = 0.05
    sl: float = -0.05
    move: float = 0.05           # threshold for the +5% / -5% hit rates (price moves)
    horizons: tuple = (1, 6, 24)
    costs: dict = field(default_factory=lambda: dict(DEFAULT_COSTS), hash=False)
    base_cost_key: str = 'base_0.5pct'

    @property
    def base_cost(self):
        return self.costs[self.base_cost_key]

    @property
    def hold_key(self):
        return f'r{int(self.hold // H)}h'

    def describe(self):
        return dict(entry=f'first price strictly after signal receipt (<= {self.entry_tol / 60:g} min)',
                    exit=f'+{self.tp:.0%} TP / {self.sl:.0%} SL on sampled prices, else {self.hold / H:g} h',
                    base_round_trip_cost=self.base_cost, cost_scenarios=dict(self.costs),
                    control='every universe asset entered at every whole hour, same rules',
                    ci='95% day-block bootstrap')


STUDY_RULES = Rules()


def parse_ts(value):
    """ISO-8601 string (naive = UTC) or epoch number -> epoch seconds."""
    if value is None or value == '':
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(value)
    except ValueError:
        pass
    d = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat().replace('+00:00', 'Z')


def utc_day(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m-%d')


class PriceSource:
    """Read-only price paths {asset: [(epoch_ts, price), ...]}, optionally cut at `end` (inclusive)."""

    def __init__(self, paths, end=None):
        self._paths, self._times = {}, {}
        for asset, rows in paths.items():
            rows = list(rows)
            times = [p[0] for p in rows]
            if any(times[k] > times[k + 1] for k in range(len(times) - 1)):
                rows.sort()
                times = [p[0] for p in rows]
            if end is not None:
                k = bisect.bisect_right(times, end)
                rows, times = rows[:k], times[:k]
            self._paths[asset], self._times[asset] = rows, times
        self.end = end

    def truncated(self, end):
        return PriceSource(self._paths, end if self.end is None else min(end, self.end))

    def __contains__(self, asset):
        return asset in self._paths

    def assets(self):
        return sorted(self._paths)

    def series(self, asset):
        return self._paths[asset]

    def first_after(self, asset, t, tol):
        """Index of the first observation strictly after t and no later than t + tol, else None."""
        times = self._times[asset]
        i = bisect.bisect_right(times, t)
        if i < len(times) and times[i] - t <= tol:
            return i
        return None

    @classmethod
    def from_csv(cls, path):
        """CSV with columns ts (ISO or epoch), asset, price."""
        import csv
        paths = {}
        with open(path, newline='') as f:
            for row in csv.DictReader(f):
                price = float(row['price'])
                if price > 0:
                    paths.setdefault(row['asset'], []).append((parse_ts(row['ts']), price))
        return cls(paths)


# ---------------------------------------------------------------- trade simulation

def simulate_trade(prices, asset, t, rules=STUDY_RULES, cutoff=math.inf, direction=1):
    """Simulate one trade entered at the first observation strictly after `t`.

    Returns (trade_dict, None) or (None, drop_reason). Logic is identical to decision_value.trade() for
    direction=+1; for direction=-1 the TP/SL and returns apply to the short P&L, -(p/p0 - 1).
    """
    if asset not in prices:
        return None, 'no_price_series'
    i = prices.first_after(asset, t, rules.entry_tol)
    if i is None:
        return None, 'no_entry_price'
    path = prices.series(asset)
    t0, p0 = path[i]
    if t0 + rules.hold > cutoff:
        return None, 'incomplete_horizon'
    out = {'entry_ts': t0, 'entry_px': p0}
    for h in rules.horizons:
        j = prices.first_after(asset, t0 + h * H - 1e-6, rules.exit_tol)
        out[f'r{h}h'] = path[j][1] / p0 - 1 if j is not None else None
    final = out.get(rules.hold_key)
    if final is None:
        if rules.hold_key not in out:
            j = prices.first_after(asset, t0 + rules.hold - 1e-6, rules.exit_tol)
            final = path[j][1] / p0 - 1 if j is not None else None
        if final is None:
            return None, 'no_exit_price'
    end = bisect.bisect_right(prices._times[asset], t0 + rules.hold)
    window = path[i + 1:end]
    out['max24h'] = max((p for _, p in window), default=p0) / p0 - 1
    out['min24h'] = min((p for _, p in window), default=p0) / p0 - 1
    out['hit5'] = out['max24h'] >= rules.move
    out['down5'] = out['min24h'] <= -rules.move
    hold_ret = final if direction == 1 else -final
    exit_r, reason = hold_ret, 'time'
    for _, p in window:
        r = p / p0 - 1 if direction == 1 else -(p / p0 - 1)
        if r >= rules.tp:
            exit_r, reason = r, 'tp'
            break
        if r <= rules.sl:
            exit_r, reason = r, 'sl'
            break
    out['hold'] = hold_ret
    out['tpsl'] = exit_r
    out['exit'] = reason
    return out, None


class RandomControl:
    """Same-hour random-asset control: every universe asset entered at every whole hour, same rules."""

    def __init__(self, prices, universe, start_ts, cutoff, rules=STUDY_RULES):
        self.prices, self.universe, self.cutoff, self.rules = prices, sorted(universe), cutoff, rules
        self.first_hour = int(start_ts // H + 1) * H
        self._cache = {}

    def hours(self):
        hour = self.first_hour
        while hour + self.rules.hold <= self.cutoff:
            yield hour
            hour += H

    def trades(self, hour, direction=1):
        key = (hour, direction)
        if key not in self._cache:
            rows = []
            if hour >= self.first_hour and hour + self.rules.hold <= self.cutoff:
                for a in self.universe:
                    r, _ = simulate_trade(self.prices, a, hour, self.rules, self.cutoff, direction)
                    if r:
                        rows.append(r)
            stats = None
            if rows:
                stats = dict(hold=st.mean(r['hold'] for r in rows), tpsl=st.mean(r['tpsl'] for r in rows),
                             hit=st.mean(r['hit5'] for r in rows), down=st.mean(r['down5'] for r in rows))
            self._cache[key] = (rows, stats)
        return self._cache[key]

    def stats(self, hour, direction=1):
        return self.trades(hour, direction)[1]

    def for_entry(self, entry_ts, direction=1):
        h = int(entry_ts // H) * H
        for k in (h, h + H, h - H):
            s = self.stats(k, direction)
            if s is not None:
                return s
        return None

    def summary(self, direction=1):
        rows = [r for h in self.hours() for r in self.trades(h, direction)[0]]
        if not rows:
            return dict(trades=0)
        c = self.rules.base_cost
        return dict(trades=len(rows), hit5_pct=round(100 * st.mean(r['hit5'] for r in rows), 1),
                    down5_pct=round(100 * st.mean(r['down5'] for r in rows), 1),
                    hold24_mean_gross_pct=round(100 * st.mean(r['hold'] for r in rows), 2),
                    tpsl_mean_gross_pct=round(100 * st.mean(r['tpsl'] for r in rows), 2),
                    tpsl_mean_net_pct=round(100 * (st.mean(r['tpsl'] for r in rows) - c), 2))


def simulate_events(events, prices, control, rules=STUDY_RULES, cutoff=math.inf):
    """Simulate every event; returns (rows, dropped) where dropped counts reasons per signal."""
    rows, dropped = [], {}
    for ev in events:
        r, why = simulate_trade(prices, ev.asset, ev.ts, rules, cutoff, ev.direction)
        if r is not None:
            c = control.for_entry(r['entry_ts'], ev.direction)
            if c is None:
                r, why = None, 'no_control'
        if r is None:
            d = dropped.setdefault(ev.signal, dict.fromkeys(DROP_REASONS, 0))
            d[why] += 1
            continue
        rows.append(dict(signal=ev.signal, asset=ev.asset, alert_ts=ev.ts, direction=ev.direction, size=ev.size,
                         **r, ctrl_hold=c['hold'], ctrl_tpsl=c['tpsl'], ctrl_hit=c['hit'], ctrl_down=c['down'],
                         day=utc_day(r['entry_ts']), meta=ev.meta))
    return rows, dropped


# ---------------------------------------------------------------- statistics

def day_bootstrap(rows, fn, reps=2000, seed=7, day_key='day'):
    """95% CI of fn(rows) by resampling whole UTC days with replacement (same-day rows are correlated).
    Returns the raw (lo, hi) fractions; identical procedure to decision_value.boot_ci."""
    days = {}
    for r in rows:
        days.setdefault(r[day_key], []).append(r)
    keys = sorted(days)
    rnd = random.Random(seed)
    vals = []
    for _ in range(reps):
        sample = [x for k in (rnd.choice(keys) for _ in keys) for x in days[k]]
        vals.append(fn(sample))
    vals.sort()
    return vals[int(0.025 * reps)], vals[int(0.975 * reps) - 1]


def ci_pct(rows, fn, reps=2000, seed=7):
    lo, hi = day_bootstrap(rows, fn, reps, seed)
    return [round(lo * 100, 2), round(hi * 100, 2)]


def series_metrics(daily, periods_per_year=365):
    """Compounded net return, annualised volatility, annualised Sharpe (rf = 0) and max drawdown, in %."""
    eq, peak, mdd = 1.0, 1.0, 0.0
    for r in daily:
        eq *= 1 + r
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
    sd = st.stdev(daily) if len(daily) > 1 else 0.0
    sharpe = (st.mean(daily) / sd * math.sqrt(periods_per_year)) if sd > 0 else None
    return dict(net_return_pct=round(100 * (eq - 1), 2), ann_volatility_pct=round(100 * sd * math.sqrt(periods_per_year), 2),
                sharpe=None if sharpe is None else round(sharpe, 2), max_drawdown_pct=round(100 * mdd, 2), days=len(daily))


def calendar_days(first_day, last_day):
    d0 = parse_ts(first_day + 'T00:00:00+00:00')
    d1 = parse_ts(last_day + 'T00:00:00+00:00')
    return [utc_day(d0 + k * DAY) for k in range(int(round((d1 - d0) / DAY)) + 1)]


def strategy_daily(rows, days, cost):
    """Daily book: each UTC day's capital is split (by `size`) across the trades entered that day and earns
    their net TP/SL return; days without trades earn 0 (cash)."""
    by_day = {}
    for r in rows:
        by_day.setdefault(r['day'], []).append(r)
    out = []
    for d in days:
        rs = by_day.get(d)
        out.append(sum(r['size'] * (r['tpsl'] - cost) for r in rs) / sum(r['size'] for r in rs) if rs else 0.0)
    return out


def benchmark_daily(prices, asset, days, cost, cutoff=math.inf):
    """Buy-and-hold `asset` from 00:00 UTC of the first day to 00:00 UTC after the last day (or the last
    price before the cutoff); one round-trip cost charged on day one. Returns None if prices are missing."""
    if asset not in prices:
        return None
    marks = []
    for d in days + [utc_day(parse_ts(days[-1] + 'T00:00:00+00:00') + DAY)]:
        t = parse_ts(d + 'T00:00:00+00:00')
        if t > cutoff:
            break
        i = prices.first_after(asset, t - 1e-6, H)
        if i is None:
            return None
        marks.append(prices.series(asset)[i][1])
    if len(marks) < 2:
        return None
    daily = [marks[k + 1] / marks[k] - 1 for k in range(len(marks) - 1)]
    daily[0] = (1 + daily[0]) * (1 - cost) - 1
    return daily


def portfolio_comparison(rows, prices, rules=STUDY_RULES, benchmark_asset='bitcoin', cutoff=math.inf,
                         reps=2000, seed=7):
    if not rows:
        return None
    days = calendar_days(min(r['day'] for r in rows), max(r['day'] for r in rows))
    out = dict(method='daily book: each UTC day split by size across that day\'s entries (TP/SL net), '
                      'cash on days without trades; Sharpe annualised (365 d, rf 0)',
               first_day=days[0], last_day=days[-1], strategy={}, cash=series_metrics([0.0] * len(days)),
               benchmark_asset=benchmark_asset, buy_and_hold={})
    for k, c in rules.costs.items():
        out['strategy'][k] = series_metrics(strategy_daily(rows, days, c))
        b = benchmark_daily(prices, benchmark_asset, days, c, cutoff)
        out['buy_and_hold'][k] = series_metrics(b) if b else None
    base = rules.base_cost
    s = strategy_daily(rows, days, base)
    b = benchmark_daily(prices, benchmark_asset, days, base, cutoff)
    daily_rows = [dict(day=d, s=s[k], b=(b[k] if b and k < len(b) else None)) for k, d in enumerate(days)]
    out['strategy_minus_cash_daily_mean_ci95'] = ci_pct(daily_rows, lambda x: st.mean(r['s'] for r in x), reps, seed)
    paired = [r for r in daily_rows if r['b'] is not None]
    out['strategy_minus_hold_daily_mean_ci95'] = (
        ci_pct(paired, lambda x: st.mean(r['s'] - r['b'] for r in x), reps, seed) if paired else None)
    return out


def summarize_signal(rows, dropped=None, rules=STUDY_RULES, reps=2000, seed=7):
    """Per-signal report: trades, distinct days, +/-5% hit rates, net per trade at each cost, edge vs the
    same-hour random control with day-bootstrap 95% CIs (all returns in %)."""
    rows = [r for r in rows if r['ctrl_hold'] is not None]
    n = len(rows)
    out = dict(trades=n, dropped=dropped or dict.fromkeys(DROP_REASONS, 0))
    if not n:
        return out
    base = rules.base_cost
    edge_tpsl = lambda s: st.mean(r['tpsl'] - r['ctrl_tpsl'] for r in s)
    edge_hold = lambda s: st.mean(r['hold'] - r['ctrl_hold'] for r in s)
    days = len({r['day'] for r in rows})
    out.update(
        distinct_days=days, assets=len({r['asset'] for r in rows}), trades_per_day=round(n / max(1, days), 2),
        long_share_pct=round(100 * st.mean(r['direction'] == 1 for r in rows), 1),
        hit_plus5_pct=round(100 * st.mean(r['hit5'] for r in rows), 1),
        control_hit_plus5_pct=round(100 * st.mean(r['ctrl_hit'] for r in rows), 1),
        hit_plus5_lift_pts_ci95=ci_pct(rows, lambda s: st.mean(r['hit5'] - r['ctrl_hit'] for r in s), reps, seed),
        hit_minus5_pct=round(100 * st.mean(r['down5'] for r in rows), 1),
        control_hit_minus5_pct=round(100 * st.mean(r['ctrl_down'] for r in rows), 1),
        hit_minus5_lift_pts_ci95=ci_pct(rows, lambda s: st.mean(r['down5'] - r['ctrl_down'] for r in s), reps, seed),
        net_per_trade_pct={k: round(100 * st.mean(r['tpsl'] - c for r in rows), 2) for k, c in rules.costs.items()},
        net_per_trade_base_ci95=ci_pct(rows, lambda s: st.mean(r['tpsl'] - base for r in s), reps, seed),
        hold_net_per_trade_pct={k: round(100 * st.mean(r['hold'] - c for r in rows), 2) for k, c in rules.costs.items()},
        win_rate_base_pct=round(100 * st.mean(r['tpsl'] - base > 0 for r in rows), 1),
        exits={k: sum(r['exit'] == k for r in rows) for k in ('tp', 'sl', 'time')},
        edge_vs_random_pct=round(100 * edge_tpsl(rows), 2),
        edge_vs_random_ci95=ci_pct(rows, edge_tpsl, reps, seed),
        edge_vs_random_hold_pct=round(100 * edge_hold(rows), 2),
        edge_vs_random_hold_ci95=ci_pct(rows, edge_hold, reps, seed),
    )
    return out


# ---------------------------------------------------------------- frozen split and pre-registration

class PreregistrationError(Exception):
    """Raised when test-period results are requested without a valid hashed pre-registration plan."""


@dataclass(frozen=True)
class FrozenSplit:
    """Train = signals received before train_end (trades must also finish by train_end, prices after it are
    invisible). Test = signals received at or after train_end + embargo."""
    train_end: float
    embargo_hours: float = 24.0

    @property
    def test_start(self):
        return self.train_end + self.embargo_hours * H

    def to_dict(self):
        return dict(train_end=iso(self.train_end), embargo_hours=self.embargo_hours)

    @classmethod
    def from_dict(cls, d):
        return cls(train_end=parse_ts(d['train_end']), embargo_hours=float(d.get('embargo_hours', 24)))

    @classmethod
    def from_file(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text(encoding='utf-8')))


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_preregistration(plan_path, plan_sha256, split, signals):
    """The plan must exist, hash to the supplied SHA-256, be JSON, name the same frozen split and list
    every signal to be reported. Returns the parsed plan."""
    if not plan_path or not plan_sha256:
        raise PreregistrationError('test-period results require a pre-registration plan file and its SHA-256')
    p = Path(plan_path)
    if not p.is_file():
        raise PreregistrationError(f'pre-registration plan not found: {plan_path}')
    digest = sha256_file(p)
    if digest != str(plan_sha256).strip().lower():
        raise PreregistrationError(f'pre-registration SHA-256 mismatch: file {digest}, supplied {plan_sha256}')
    try:
        plan = json.loads(p.read_text(encoding='utf-8'))
    except ValueError as e:
        raise PreregistrationError(f'pre-registration plan is not valid JSON: {e}') from None
    if not isinstance(plan, dict) or 'split' not in plan or 'signals' not in plan:
        raise PreregistrationError('pre-registration plan must contain "split" and "signals"')
    if FrozenSplit.from_dict(plan['split']) != split:
        raise PreregistrationError('pre-registration split does not match the split being evaluated')
    missing = sorted(set(signals) - set(plan['signals']))
    if missing:
        raise PreregistrationError(f'signals not pre-registered: {missing}')
    return plan


# ---------------------------------------------------------------- top-level entry point

def run_bench(events, prices, *, cutoff, rules=STUDY_RULES, universe=None, control_start=None, split=None,
              period='all', prereg_path=None, prereg_sha256=None, benchmark_asset='bitcoin', reps=2000, seed=7,
              control_summary=False):
    """Evaluate signal events. period: 'all' (no split), 'train' or 'test' (requires split; 'test' and
    'all'-with-split require a hashed pre-registration plan)."""
    if not isinstance(prices, PriceSource):
        prices = PriceSource(prices)
    events = list(events)
    signals = sorted({e.signal for e in events})
    prereg = None
    if period not in ('all', 'train', 'test'):
        raise ValueError(f'unknown period {period!r}')
    if period in ('train', 'test') and split is None:
        raise ValueError(f'period {period!r} needs a FrozenSplit')
    if period == 'test' or (period == 'all' and split is not None):
        plan = verify_preregistration(prereg_path, prereg_sha256, split, signals)
        prereg = dict(path=str(prereg_path), sha256=sha256_file(prereg_path), plan_id=plan.get('id'))
    if period == 'train':
        cutoff = min(cutoff, split.train_end)
        prices = prices.truncated(cutoff)
        events = [e for e in events if e.ts < split.train_end]
    elif period == 'test':
        events = [e for e in events if e.ts >= split.test_start]
    if universe is None:
        universe = prices.assets()
    if control_start is None:
        control_start = min((e.ts for e in events), default=cutoff)
    control = RandomControl(prices, universe, control_start, cutoff, rules)
    rows, dropped = simulate_events(events, prices, control, rules, cutoff)
    report = dict(
        bench='cradar-validation-bench/1', period=period, cutoff=iso(cutoff) if math.isfinite(cutoff) else None,
        split=split.to_dict() if split else None, preregistration=prereg, rules=rules.describe(),
        bootstrap=dict(reps=reps, seed=seed, unit='UTC entry day'), events=len(events), universe_size=len(universe),
        signals={})
    for s in signals:
        rs = [r for r in rows if r['signal'] == s]
        rep = summarize_signal(rs, dropped.get(s), rules, reps, seed)
        rep['portfolio'] = portfolio_comparison(rs, prices, rules, benchmark_asset, cutoff, reps, seed)
        report['signals'][s] = rep
    if control_summary:
        report['control'] = control.summary()
    return report, rows
