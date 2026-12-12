"""DEV-020: development-period feature checks for the pre-registered derivatives / trade-flow plan.

Implements the feature definitions of docs/prereg/dev-020-plan.json (sections "features" and
"hypotheses") and checks them on development-period files only. No returns, prices after a decision
time, or outcomes are computed: this only shows that each feature is computable as-of, how often each
rule would fire, and that data are complete.

Guard: every row read is checked against DEV_END (2025-07-01T00:00:00Z). A row at or after DEV_END raises
TestPeriodAccess and the run stops. The run log (data/dev020/dev_checks_log.json) lists every file read with
its SHA-256 and the min/max row timestamp seen.

    python -m research.derivatives_prereg.dev_checks --dl data/dev020/dl --log data/dev020/dev_checks_log.json
"""
import argparse
import csv
import hashlib
import io
import json
import sys
import zipfile
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COVERAGE_CSV = ROOT / 'docs' / 'dev-019-universe-coverage.csv'

H = 3600
DAY = 86400
DEV_START = datetime(2024, 1, 1, tzinfo=timezone.utc).timestamp()
DEV_END = datetime(2025, 7, 1, tzinfo=timezone.utc).timestamp()  # train_end of the frozen split
DEV_LAST_FILE = date(2025, 6, 30)

# Frozen feature parameters (must equal docs/prereg/dev-020-plan.json; tests check this).
H1_FUNDING_8H_MAX = -0.0005          # normalized funding <= -0.05% per 8 h
H1_MAX_STALENESS_EXTRA_H = 1         # settlement must be within interval + 1 h of t
H2_OI_CHANGE_MIN = 0.10              # OI(t)/OI(t-24h) - 1 >= +10%
H2_PRICE_CHANGE_MIN = 0.03           # Pm(t)/Pm(t-24h) - 1 >= +3%
H3_FLOOR_USD = 10_000.0              # large-trade threshold floor
H3_QUANTILE = 0.99                   # per-symbol 99th percentile of the previous 7 UTC days
H3_LOOKBACK_DAYS = 7
H3_MIN_LARGE_TRADES = 20
H3_LTP_MIN = 0.20
COOLDOWN_S = 24 * H


class TestPeriodAccess(RuntimeError):
    """A row at or after the end of the development period was read."""


class Guard:
    """Records every file read and refuses any row timestamp >= DEV_END."""

    def __init__(self, end=DEV_END):
        self.end = end
        self.files = []

    def file(self, path):
        data = Path(path).read_bytes()
        rec = dict(path=str(path), sha256=hashlib.sha256(data).hexdigest(), bytes=len(data), rows=0,
                   min_ts=None, max_ts=None)
        self.files.append(rec)
        return data, rec

    def row(self, rec, ts):
        if ts >= self.end:
            raise TestPeriodAccess(f'{rec["path"]}: row at {iso(ts)} is not in the development period')
        rec['rows'] += 1
        rec['min_ts'] = ts if rec['min_ts'] is None else min(rec['min_ts'], ts)
        rec['max_ts'] = ts if rec['max_ts'] is None else max(rec['max_ts'], ts)

    def summary(self):
        mx = max((f['max_ts'] for f in self.files if f['max_ts'] is not None), default=None)
        mn = min((f['min_ts'] for f in self.files if f['min_ts'] is not None), default=None)
        files = [dict(f, min_ts=iso(f['min_ts']) if f['min_ts'] is not None else None,
                      max_ts=iso(f['max_ts']) if f['max_ts'] is not None else None) for f in self.files]
        return dict(dev_end=iso(self.end), files_read=len(files), rows_read=sum(f['rows'] for f in files),
                    earliest_row=iso(mn) if mn is not None else None,
                    latest_row=iso(mx) if mx is not None else None,
                    all_rows_before_dev_end=mx is None or mx < self.end, files=files)


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ').replace('.000000Z', 'Z')


def load_universe(path=COVERAGE_CSV):
    """Plan universe: coins mapped to a Binance USD-M perpetual, stablecoins excluded."""
    with open(path, encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    return [dict(coin_id=r['coin_id'], symbol=r['binance_um_symbol'])
            for r in rows if r['binance_um_status'] == 'MAPPED' and r['stablecoin'] != '1']


def _csv_rows(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        name = z.namelist()[0]
        text = z.read(name).decode('utf-8')
    return list(csv.reader(io.StringIO(text)))


# ---------------------------------------------------------------- funding (H1)

def read_funding(paths, guard):
    """-> sorted [(calc_time_s, interval_h, rate)]; header calc_time, funding_interval_hours, last_funding_rate."""
    out = []
    for p in paths:
        data, rec = guard.file(p)
        rows = _csv_rows(data)
        for r in rows[1:]:
            if not r or not r[0].strip():
                continue
            ts = int(r[0]) / 1000.0
            guard.row(rec, ts)
            out.append((ts, float(r[1]), float(r[2])))
    out.sort()
    return out


def funding_8h(funding, t):
    """Latest settlement with calc_time < t, normalized to 8 h; None if missing or stale."""
    i = bisect_left([f[0] for f in funding], t) - 1
    if i < 0:
        return None
    ts, interval, rate = funding[i]
    if t - ts > (interval + H1_MAX_STALENESS_EXTRA_H) * H:
        return None
    return rate * 8.0 / interval


def h1_flag(funding, t):
    f = funding_8h(funding, t)
    return f is not None and f <= H1_FUNDING_8H_MAX


# ---------------------------------------------------------------- metrics (H2)

def parse_metrics_time(s):
    return datetime.strptime(s, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc).timestamp()


def read_metrics(paths, guard):
    """-> {create_time_s: (sum_open_interest, sum_open_interest_value)}; rows are unsorted in the files."""
    out = {}
    for p in paths:
        data, rec = guard.file(p)
        rows = _csv_rows(data)
        hdr = rows[0]
        ci, oi, ov = hdr.index('create_time'), hdr.index('sum_open_interest'), hdr.index('sum_open_interest_value')
        for r in rows[1:]:
            if not r:
                continue
            ts = parse_metrics_time(r[ci])
            guard.row(rec, ts)
            try:
                out[ts] = (float(r[oi]), float(r[ov]))
            except ValueError:
                continue  # empty cell -> unknown, never zero
    return out


def metrics_asof(metrics, t):
    """Row whose 5-minute window ends at t (create_time = t - 300 s), known at t."""
    row = metrics.get(t - 300)
    if row is None or row[0] <= 0 or row[1] <= 0:
        return None
    return row[0], row[1] / row[0]


def h2_values(metrics, t):
    now, then = metrics_asof(metrics, t), metrics_asof(metrics, t - 24 * H)
    if now is None or then is None:
        return None
    return now[0] / then[0] - 1.0, now[1] / then[1] - 1.0


def h2_flag(metrics, t):
    v = h2_values(metrics, t)
    return v is not None and v[0] >= H2_OI_CHANGE_MIN and v[1] >= H2_PRICE_CHANGE_MIN


# ---------------------------------------------------------------- aggTrades (H3)

def read_aggtrades_day(path, guard):
    """-> sorted [(transact_time_s, notional_usdt, is_taker_buy)]."""
    data, rec = guard.file(path)
    rows = _csv_rows(data)
    start = 1 if rows and not rows[0][0].strip().lstrip('-').isdigit() else 0
    out = []
    for r in rows[start:]:
        if not r:
            continue
        ts = int(r[5]) / 1000.0
        guard.row(rec, ts)
        out.append((ts, float(r[1]) * float(r[2]), r[6].strip().lower() == 'false'))
    out.sort()
    return out


def quantile_linear(values, q):
    """numpy 'linear' (type 7) quantile."""
    v = sorted(values)
    if not v:
        return None
    pos = (len(v) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def large_threshold(days_trades):
    """days_trades: the previous H3_LOOKBACK_DAYS complete UTC days (list of lists). None if any is missing."""
    if len(days_trades) != H3_LOOKBACK_DAYS or any(d is None for d in days_trades):
        return None
    q = quantile_linear([n for d in days_trades for _, n, _ in d], H3_QUANTILE)
    return None if q is None else max(H3_FLOOR_USD, q)


def ltp(trades, thresholds, t):
    """Large-trade taker pressure over [t-24h, t). thresholds: {utc_day_start_s: threshold}.
    -> (ltp, n_large) or None if a needed threshold is undefined."""
    times = [x[0] for x in trades]
    lo, hi = bisect_left(times, t - 24 * H), bisect_left(times, t)
    buy = sell = 0.0
    n = 0
    for ts, notional, is_buy in trades[lo:hi]:
        thr = thresholds.get(int(ts // DAY) * DAY)
        if thr is None:
            return None
        if notional >= thr:
            n += 1
            if is_buy:
                buy += notional
            else:
                sell += notional
    if n == 0:
        return 0.0, 0
    return (buy - sell) / (buy + sell), n


def h3_flag(value):
    return value is not None and value[1] >= H3_MIN_LARGE_TRADES and value[0] >= H3_LTP_MIN


# ---------------------------------------------------------------- event generation

def events_with_cooldown(flags):
    """flags: iterable of (t, asset, bool) -> [(t, asset)], at most one event per asset per 24 h."""
    last = {}
    out = []
    for t, asset, on in sorted(flags):
        if on and (asset not in last or t - last[asset] >= COOLDOWN_S):
            out.append((t, asset))
            last[asset] = t
    return out


def hours(start, end):
    t = int(start // H) * H
    if t < start:
        t += H
    while t < end:
        yield t
        t += H


def _event_summary(events):
    days = {int(t // DAY) for t, _ in events}
    return dict(events=len(events), distinct_days=len(days), assets=len({a for _, a in events}))


# ---------------------------------------------------------------- checks

def check_funding(dl, universe, guard):
    res = dict(symbols=0, symbols_with_data=0, intervals_h={}, settlements=0, normalized_8h_quantiles={})
    flags = []
    allf = []
    t0 = datetime(2024, 8, 1, tzinfo=timezone.utc).timestamp()
    for u in universe:
        res['symbols'] += 1
        paths = sorted((dl / 'um_fundingRate' / u['symbol']).glob('*.zip'))
        if not paths:
            continue
        res['symbols_with_data'] += 1
        f = read_funding(paths, guard)
        res['settlements'] += len(f)
        for _, iv, r in f:
            res['intervals_h'][str(int(iv))] = res['intervals_h'].get(str(int(iv)), 0) + 1
            allf.append(r * 8.0 / iv)
        for t in hours(t0, DEV_END):
            flags.append((t, u['coin_id'], h1_flag(f, t)))
    for q in (0.001, 0.01, 0.05, 0.5, 0.95, 0.99):
        res['normalized_8h_quantiles'][str(q)] = quantile_linear(allf, q)
    res['share_settlements_le_threshold'] = (sum(x <= H1_FUNDING_8H_MAX for x in allf) / len(allf)) if allf else None
    res['h1_window'] = [iso(t0), iso(DEV_END)]
    res['h1'] = _event_summary(events_with_cooldown(flags))
    return res


def check_metrics(dl, universe, guard):
    res = dict(symbols_with_data=0, days_complete=0, days_incomplete=0)
    flags = []
    t0 = datetime(2025, 6, 28, tzinfo=timezone.utc).timestamp()  # first hour with a 24 h lookback in the sample
    for u in universe:
        paths = sorted((dl / 'um_metrics' / u['symbol']).glob('*.zip'))
        if not paths:
            continue
        res['symbols_with_data'] += 1
        m = read_metrics(paths, guard)
        per_day = defaultdict(int)
        for ts in m:
            per_day[int(ts // DAY)] += 1
        for n in per_day.values():
            res['days_complete' if n == 288 else 'days_incomplete'] += 1
        for t in hours(t0, DEV_END):
            flags.append((t, u['coin_id'], h2_flag(m, t)))
    res['h2_window'] = [iso(t0), iso(DEV_END)]
    res['coin_hours_evaluated'] = len(flags)
    res['coin_hours_flagged'] = sum(f[2] for f in flags)
    res['h2'] = _event_summary(events_with_cooldown(flags))
    return res


def check_aggtrades(dl, guard):
    res = {}
    for sym_dir in sorted((dl / 'um_aggTrades').glob('*')):
        days = {}
        for p in sorted(sym_dir.glob('*.zip')):
            d = date.fromisoformat(p.stem.rsplit('-aggTrades-', 1)[1])
            days[datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp()] = read_aggtrades_day(p, guard)
        ordered = sorted(days)
        if len(ordered) < H3_LOOKBACK_DAYS + 1:
            continue
        thresholds = {}
        for i, d0 in enumerate(ordered):
            prev = [days.get(d0 - k * DAY) for k in range(H3_LOOKBACK_DAYS, 0, -1)]
            thr = large_threshold(prev)
            if thr is not None:
                thresholds[d0] = thr
        last = ordered[-1]
        trades = sorted(x for d0 in ordered for x in days[d0])
        # Only the first day (last) has a defined threshold (it needs the 7 earlier days of the sample), so the
        # only decision hour whose full 24 h window is defined is t = last + 24 h. Earlier hours return None.
        t = last + DAY
        v = ltp(trades, thresholds, t)
        earlier = ltp(trades, thresholds, t - H)
        res[sym_dir.name] = dict(
            decision_hour=iso(t), threshold_usd=round(thresholds.get(last, float('nan')), 2),
            trades_in_window=len(days[last]), large_trades=v[1] if v else None,
            large_share_of_notional=round(sum(n for _, n, _ in days[last] if n >= thresholds[last]) /
                                          sum(n for _, n, _ in days[last]), 3),
            ltp24=round(v[0], 4) if v else None, h3_flag=h3_flag(v),
            previous_hour_undefined=earlier is None)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dl', type=Path, default=Path('data/dev020/dl'))
    ap.add_argument('--log', type=Path, default=Path('data/dev020/dev_checks_log.json'))
    a = ap.parse_args(argv)
    universe = load_universe()
    guard = Guard()
    out = dict(task='DEV-020', universe_size=len(universe), dev_period=[iso(DEV_START), iso(DEV_END)])
    try:
        out['funding'] = check_funding(a.dl, universe, guard)
        out['metrics'] = check_metrics(a.dl, universe, guard)
        out['aggtrades'] = check_aggtrades(a.dl, guard)
    except TestPeriodAccess as e:
        print(f'STOPPED: {e}', file=sys.stderr)
        return 2
    out['access_log'] = guard.summary()
    a.log.parent.mkdir(parents=True, exist_ok=True)
    a.log.write_text(json.dumps(out, indent=1), encoding='utf-8')
    brief = {k: v for k, v in out.items() if k != 'access_log'}
    brief['access_log'] = {k: v for k, v in out['access_log'].items() if k != 'files'}
    print(json.dumps(brief, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
