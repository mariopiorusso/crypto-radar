"""DEV-033 core (stdlib only, so it runs without pandas).

Inputs are the CRADAR-SNAPSHOT-002 work-dir files written by research/cradar_snapshot_002/load_prices.py:
  episodes.json  research episodes with first_market_anomaly_ts / first_news_event_ts (ISO, UTC)
  paths.pkl      {coin_id: [(unix_ts, price), ...]} scanner price observations (one per scan, ~5 min)
Rules are fixed by docs/prereg/dev-033-plan.json; this module only implements them.
"""
from __future__ import annotations

import bisect
import hashlib
import math
import pathlib
import random
from datetime import datetime, timedelta, timezone

DAY = 86400
H = 3600
STABLE_HINTS = ('usd', 'dai', 'tether', 'stable', 'eur', 'gold', 'xaut', 'paxg', 'wrapped', 'weth', 'wbtc', 'steth')


# ---------------------------------------------------------------- plan hash
def plan_sha256(path) -> str:
    """SHA-256 of the plan bytes with CRLF normalised to LF (stable across autocrlf checkouts)."""
    b = pathlib.Path(path).read_bytes().replace(b'\r\n', b'\n')
    return hashlib.sha256(b).hexdigest()


# ---------------------------------------------------------------- days
def day_of(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m-%d')


def day_start(day: str) -> float:
    return datetime.strptime(day, '%Y-%m-%d').replace(tzinfo=timezone.utc).timestamp()


def day_range(first: str, last: str) -> list[str]:
    d0 = datetime.strptime(first, '%Y-%m-%d')
    n = (datetime.strptime(last, '%Y-%m-%d') - d0).days
    return [(d0 + timedelta(days=i)).strftime('%Y-%m-%d') for i in range(n + 1)]


def iso_ts(s):
    return datetime.fromisoformat(s).timestamp() if s else None


# ---------------------------------------------------------------- alerts and outages
def alert_counts(episodes: list[dict]) -> dict[str, dict]:
    """Per UTC day: market alerts (first_market_anomaly_ts) and news alerts (first_news_event_ts).
    Each research episode contributes at most one market and one news alert (the first of each)."""
    out: dict[str, dict] = {}
    for e in episodes:
        for key, kind in (('first_market_anomaly_ts', 'market'), ('first_news_event_ts', 'news')):
            t = iso_ts(e.get(key))
            if t is None:
                continue
            d = out.setdefault(day_of(t), {'market': 0, 'news': 0})
            d[kind] += 1
    for d in out.values():
        d['total'] = d['market'] + d['news']
    return out


def scan_coverage(obs_ts: list[float]) -> dict[str, dict]:
    """Per UTC day: number of distinct UTC hours with at least one scan, scan count, longest gap (h)."""
    days: dict[str, dict] = {}
    ts = sorted(obs_ts)
    for i, t in enumerate(ts):
        d = days.setdefault(day_of(t), {'hours': set(), 'scans': 0, 'max_gap_h': 0.0})
        d['hours'].add(int(t // H))
        d['scans'] += 1
        if i:
            d['max_gap_h'] = max(d['max_gap_h'], (t - ts[i - 1]) / H)
    return {k: {'hours_covered': len(v['hours']), 'scans': v['scans'], 'max_gap_h': round(v['max_gap_h'], 2)}
            for k, v in days.items()}


def classify_days(days: list[str], coverage: dict, min_hours: int) -> dict[str, str]:
    """'up' if the scanner covered >= min_hours distinct UTC hours that day, else 'outage'."""
    return {d: ('up' if coverage.get(d, {}).get('hours_covered', 0) >= min_hours else 'outage') for d in days}


def alert_series(days, counts, status) -> dict[str, float | None]:
    """Total alert count per day; None on outage days (a down scanner is not a quiet day)."""
    return {d: (None if status[d] != 'up' else float(counts.get(d, {}).get('total', 0))) for d in days}


# ---------------------------------------------------------------- prices and volatility
def hourly_closes(path: list[tuple]) -> dict[int, float]:
    """Last observed price in each UTC hour -> {hour_index: price}."""
    out: dict[int, float] = {}
    for t, p in path:
        if p and p > 0:
            out[int(t // H)] = p
    return out


def hourly_returns(closes: dict[int, float]) -> dict[int, float]:
    """Log return of hour h vs hour h-1, only when both hours have a close."""
    return {h: math.log(p / closes[h - 1]) for h, p in closes.items() if h - 1 in closes}


def daily_rv(hret: dict[int, float], days: list[str], min_hours: int) -> dict[str, float | None]:
    """Daily realised volatility = sqrt(24/n * sum r^2) over the n hourly returns ending in that UTC day;
    None if n < min_hours."""
    by_day: dict[str, list[float]] = {}
    for h, r in hret.items():
        by_day.setdefault(day_of(h * H), []).append(r)
    out = {}
    for d in days:
        rs = by_day.get(d, [])
        out[d] = math.sqrt(24.0 / len(rs) * sum(r * r for r in rs)) if len(rs) >= min_hours else None
    return out


def ew_hourly_returns(paths: dict, coins: list[str]) -> dict[int, float]:
    """Equal-weight portfolio hourly log return = mean of member hourly log returns available that hour."""
    acc: dict[int, list[float]] = {}
    for c in coins:
        for h, r in hourly_returns(hourly_closes(paths[c])).items():
            acc.setdefault(h, []).append(r)
    return {h: sum(v) / len(v) for h, v in acc.items()}


def is_stable(coin: str) -> bool:
    c = coin.lower()
    return any(s in c for s in STABLE_HINTS)


def pick_ew_universe(paths: dict, days: list[str], n: int, exclude=('bitcoin',)) -> list[str]:
    """Plan rule: the n non-stable coins with the most UTC hours observed over the study days (ties by id)."""
    lo, hi = day_start(days[0]), day_start(days[-1]) + DAY
    scored = []
    for c, p in paths.items():
        if c in exclude or is_stable(c):
            continue
        hrs = {int(t // H) for t, _ in p if lo <= t < hi}
        scored.append((-len(hrs), c))
    return [c for _, c in sorted(scored)[:n]]


def trailing_mean(series: dict, days: list[str], i: int, k: int, min_n: int):
    """Mean of non-missing series values on days[i-k .. i-1]; None if fewer than min_n."""
    v = [series[d] for d in days[max(0, i - k):i] if series.get(d) is not None]
    return sum(v) / len(v) if len(v) >= min_n else None


# ---------------------------------------------------------------- forecasting
def ols(X: list[list[float]], y: list[float]) -> list[float]:
    """Least squares via normal equations (small k), Gaussian elimination with partial pivoting."""
    k = len(X[0])
    A = [[sum(r[i] * r[j] for r in X) for j in range(k)] for i in range(k)]
    b = [sum(r[i] * yy for r, yy in zip(X, y)) for i in range(k)]
    for c in range(k):
        p = max(range(c, k), key=lambda r: abs(A[r][c]))
        A[c], A[p], b[c], b[p] = A[p], A[c], b[p], b[c]
        if abs(A[c][c]) < 1e-12:
            raise ValueError('singular design')
        for r in range(c + 1, k):
            f = A[r][c] / A[c][c]
            A[r] = [a - f * cc for a, cc in zip(A[r], A[c])]
            b[r] -= f * b[c]
    beta = [0.0] * k
    for r in range(k - 1, -1, -1):
        beta[r] = (b[r] - sum(A[r][j] * beta[j] for j in range(r + 1, k))) / A[r][r]
    return beta


def predict(beta, X):
    return [sum(b * x for b, x in zip(beta, r)) for r in X]


def build_rows(days, rv, alerts, rv1_min=1, rv7_min=5, rv30_min=20):
    """Forecast rows for day t (index i): target log RV_t; features from days <= t-1 only."""
    rows = []
    for i, d in enumerate(days):
        if i == 0 or rv.get(d) is None:
            continue
        prev = days[i - 1]
        r1 = rv.get(prev)
        r7 = trailing_mean(rv, days, i, 7, rv7_min)
        r30 = trailing_mean(rv, days, i, 30, rv30_min)
        a = alerts.get(prev)
        if None in (r1, r7, r30, a) or min(r1, r7, r30, rv[d]) <= 0:
            continue
        rows.append({'day': d, 'y': math.log(rv[d]), 'base': [1.0, math.log(r1), math.log(r7), math.log(r30)],
                     'alert': math.log1p(a)})
    return rows


def moving_block_bootstrap(diff: list[float], block: int, reps: int, seed: int):
    """95% interval of the mean of diff by moving-block bootstrap (circular blocks)."""
    n = len(diff)
    rnd = random.Random(seed)
    means = []
    for _ in range(reps):
        s = []
        while len(s) < n:
            j = rnd.randrange(n)
            s.extend(diff[(j + k) % n] for k in range(block))
        s = s[:n]
        means.append(sum(s) / n)
    means.sort()
    return [means[int(0.025 * reps)], means[int(0.975 * reps) - 1]]


def forecast_comparison(rows, test_frac, block, reps, seed):
    """Fit baseline (HAR 1/7/30) and baseline + log(1+alerts_{t-1}) on the first part; score the last part."""
    n = len(rows)
    n_test = int(math.ceil(n * test_frac))
    train, test = rows[:n - n_test], rows[n - n_test:]
    Xb = [r['base'] for r in train]
    Xa = [r['base'] + [r['alert']] for r in train]
    y = [r['y'] for r in train]
    bb, ba = ols(Xb, y), ols(Xa, y)
    yt = [r['y'] for r in test]
    pb = predict(bb, [r['base'] for r in test])
    pa = predict(ba, [r['base'] + [r['alert']] for r in test])
    eb = [(p - t) ** 2 for p, t in zip(pb, yt)]
    ea = [(p - t) ** 2 for p, t in zip(pa, yt)]
    diff = [a - b for a, b in zip(ea, eb)]
    ci = moving_block_bootstrap(diff, block, reps, seed)
    mse_b, mse_a = sum(eb) / len(eb), sum(ea) / len(ea)
    return {
        'n_rows': n, 'n_train': len(train), 'n_test': len(test),
        'train_days': [train[0]['day'], train[-1]['day']], 'test_days': [test[0]['day'], test[-1]['day']],
        'baseline_coef': [round(x, 4) for x in bb], 'augmented_coef': [round(x, 4) for x in ba],
        'alert_coef': round(ba[-1], 4),
        'mse_baseline': round(mse_b, 5), 'mse_augmented': round(mse_a, 5),
        'mse_ratio_aug_over_base': round(mse_a / mse_b, 4) if mse_b else None,
        'mean_loss_diff_aug_minus_base': round(sum(diff) / len(diff), 5),
        'loss_diff_ci95': [round(x, 5) for x in ci],
        'improves': bool(mse_a < mse_b and ci[1] < 0),
    }


# ---------------------------------------------------------------- forward rule
def percentile(vals: list[float], q: float) -> float:
    """Linear-interpolation percentile (numpy 'linear' default)."""
    s = sorted(vals)
    pos = (len(s) - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def exposures(days, signal, window, q, min_valid, low=0.5, high=1.0):
    """Exposure for day t: `low` if signal(t-1) > q-percentile of signal over days t-1-window .. t-2,
    else `high`. Missing signal(t-1) or fewer than min_valid window values -> `high` (default exposure)."""
    w = {}
    for i, d in enumerate(days):
        if i < 1:
            w[d] = high
            continue
        s = signal.get(days[i - 1])
        hist = [signal[x] for x in days[max(0, i - 1 - window):i - 1] if signal.get(x) is not None]
        if s is None or len(hist) < min_valid:
            w[d] = high
        else:
            w[d] = low if s > percentile(hist, q) else high
    return w


def backtest(days, ret, weight, cost):
    """Daily simple returns: w_t * r_t - cost * |w_t - w_{t-1}|; starts from w = 1.0 (already holding BTC)."""
    out, prev = [], 1.0
    for d in days:
        w = weight.get(d, 1.0)
        out.append(w * ret[d] - cost * abs(w - prev))
        prev = w
    return out


def perf(rets: list[float]) -> dict:
    n = len(rets)
    if n < 2:
        return {'days': n, 'sharpe': None, 'max_drawdown': None, 'total_return': None}
    m = sum(rets) / n
    sd = math.sqrt(sum((r - m) ** 2 for r in rets) / (n - 1))
    eq, peak, mdd = 1.0, 1.0, 0.0
    for r in rets:
        eq *= 1 + r
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
    return {'days': n, 'sharpe': (m / sd * math.sqrt(365)) if sd > 0 else None, 'max_drawdown': mdd,
            'total_return': eq - 1}


def daily_close_returns(path, days):
    """Simple return of each UTC day from the last observed price before day start to the last before day end."""
    ts = [t for t, _ in path]
    px = [p for _, p in path]

    def last_before(t):
        i = bisect.bisect_left(ts, t) - 1
        return px[i] if i >= 0 else None
    out = {}
    for d in days:
        a, b = last_before(day_start(d)), last_before(day_start(d) + DAY)
        out[d] = (b / a - 1) if a and b else None
    return out
