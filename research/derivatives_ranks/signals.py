"""DEV-022 as-of signals S1..S4 and weekly entry/exit prices, exactly as in docs/prereg/dev-022-plan.json.

Data are the VERIFIED files of the DEV-021 download ledgers, read in place (read-only). Every file is SHA-256
hashed on read and must equal its ledger hash. Files dated at or after a period's `data_before` are never opened
and rows known after it are dropped, so the development run reads nothing from the test period.
"""
import csv
import hashlib
import io
import json
import math
import zipfile
from bisect import bisect_left
from datetime import datetime, timezone
from pathlib import Path

from research.derivatives_test import features as fx

STEP = 300
H = 3600
DAY = 86400
WEEK = 7 * DAY
LOOKUP_WINDOW = 65 * 60          # point values: latest row/kline in [t - 65 min, t - 5 min]
ENTRY_WINDOW = 60 * 60           # E(t): earliest kline with open_time in [t, t + 60 min)
ELIGIBLE_AFTER = 30 * DAY
S1_MIN_OBS = 10
S2_MIN_OBS = 1008
N_SLOTS = int((fx.ts('2027-03-03T00:00:00Z') - fx.T0) // STEP)
SIGNALS = ['S1_funding7', 'S2_taker7', 'S3_oi_minus_price7', 'S4_toptrader_ls7']
# rank direction: True = higher value ranks better
HIGH_IS_GOOD = {'S1_funding7': False, 'S2_taker7': True, 'S3_oi_minus_price7': True, 'S4_toptrader_ls7': True}
NAN = float('nan')


def ts(s):
    return fx.ts(s)


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def mondays(first, last):
    t, end = ts(first), ts(last)
    out = []
    while t <= end:
        out.append(int(t))
        t += WEEK
    return out


# ---------------------------------------------------------------- verified reading

def ledger(dl_dir):
    """{dataset: {symbol: [record, ...]}} for VERIFIED entries (last ledger line per URL wins)."""
    recs = {}
    for p in Path(dl_dir).glob('*/ledger.jsonl'):
        for line in p.read_text(encoding='utf-8').splitlines():
            if line.strip():
                r = json.loads(line)
                recs[r['url']] = r
    out = {}
    for r in recs.values():
        if r['status'] == 'VERIFIED':
            out.setdefault(r['dataset'], {}).setdefault(r['symbol'], []).append(r)
    for d in out.values():
        for s in d:
            d[s].sort(key=lambda r: r['period'])
    return out


def period_before(rec_period, data_before_iso):
    """True if a file (period YYYY-MM monthly or YYYY-MM-DD daily) starts before data_before. With data_before on
    the 1st of a month at 00:00 (development, test) this opens only files wholly before it; rows after data_before
    are dropped by the parsers in any case."""
    day = data_before_iso[:10]
    if len(rec_period) == 7:
        return rec_period < day[:7] or (rec_period == day[:7] and day[8:10] != '01')
    return rec_period < day


class HashMismatch(Exception):
    pass


def read_verified(dl_dir, rec, used):
    data = (Path(dl_dir) / rec['path']).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != rec['sha256']:
        raise HashMismatch(f"{rec['path']}: {digest} != ledger {rec['sha256']}")
    used.append(dict(dataset=rec['dataset'], symbol=rec['symbol'], period=rec['period'], path=rec['path'],
                     bytes=len(data), sha256=digest))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read(z.namelist()[0]).decode('utf-8')


def _csv(text):
    return [r for r in csv.reader(io.StringIO(text)) if r and r[0].strip()]


def _f(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return NAN
    return x if math.isfinite(x) else NAN


# ---------------------------------------------------------------- parsers (pure; unit tested)

def parse_klines(texts, max_ts):
    k = fx.Klines(N_SLOTS)
    for text in texts:
        rows = _csv(text)
        if rows and not rows[0][0].strip().lstrip('-').isdigit():
            rows = rows[1:]
        for r in rows:
            o = fx._ms(r[0])
            if o + STEP > max_ts:
                continue
            c = _f(r[4])
            if c > 0:
                k.add(o, c)
    return k


def parse_funding(texts, max_ts):
    """-> sorted [(calc_time_s, f8)] with f8 = rate * 8 / interval_hours, calc_time < max_ts."""
    out = []
    for text in texts:
        rows = _csv(text)
        if rows and not rows[0][0].strip().lstrip('-').isdigit():
            rows = rows[1:]
        for r in rows:
            try:
                ct, iv, rate = fx._ms(r[0]), float(r[1]), float(r[2])
            except (ValueError, IndexError):
                continue
            if ct < max_ts and iv > 0 and math.isfinite(rate):
                out.append((ct, rate * 8.0 / iv))
    out.sort()
    return out


def parse_metrics(texts, max_ts):
    """-> {create_time_s: (sum_open_interest, sum_toptrader_long_short_ratio, sum_taker_long_short_vol_ratio)};
    rows known after max_ts (create_time + 5 min > max_ts) dropped; duplicates: first occurrence kept."""
    out = {}
    for text in texts:
        rows = list(csv.reader(io.StringIO(text)))
        if not rows:
            continue
        hdr = rows[0]
        try:
            ci = hdr.index('create_time')
            oi = hdr.index('sum_open_interest')
            ls = hdr.index('sum_toptrader_long_short_ratio')
            tk = hdr.index('sum_taker_long_short_vol_ratio')
        except ValueError:
            continue   # no header / unknown layout: file treated as missing
        for r in rows[1:]:
            if len(r) <= max(ci, oi, ls, tk):
                continue
            try:
                t = datetime.strptime(r[ci], '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc).timestamp()
            except ValueError:
                continue
            if t + STEP > max_ts or t in out:
                continue
            out[t] = (_f(r[oi]), _f(r[ls]), _f(r[tk]))
    return out


# ---------------------------------------------------------------- point values and signals

def _pos(x):
    return x is not None and not math.isnan(x) and x > 0


def metric_point(mets, t, field):
    c = t - STEP
    while c >= t - LOOKUP_WINDOW:
        row = mets.get(c)
        if row is not None and _pos(row[field]):
            return row[field]
        c -= STEP
    return None


def price_P(k, t):
    """Close of the latest kline with open_time in [t - 65 min, t - 5 min]."""
    o = t - STEP
    while o >= t - LOOKUP_WINDOW:
        p = k.price(o + STEP)
        if p is not None:
            return p
        o -= STEP
    return None


def price_E(k, t):
    """Close of the earliest kline with open_time in [t, t + 60 min)."""
    o = t
    while o < t + ENTRY_WINDOW:
        p = k.price(o + STEP)
        if p is not None:
            return p
        o += STEP
    return None


def last_close_before(k, lo, hi):
    """Close of the latest kline with open_time in [lo, hi)."""
    o = hi - STEP
    while o >= lo:
        p = k.price(o + STEP)
        if p is not None:
            return p
        o -= STEP
    return None


class FundingIndex:
    def __init__(self, rows):
        self.rows = rows
        self.times = [r[0] for r in rows]


def s1(funding, t):
    """Mean F8 over calc_time in [t - 7d, t); funding is a FundingIndex."""
    i, j = bisect_left(funding.times, t - WEEK), bisect_left(funding.times, t)
    vals = [funding.rows[x][1] for x in range(i, j)]
    return sum(vals) / len(vals) if len(vals) >= S1_MIN_OBS else None


def s2(mets, t):
    vals = []
    c = t - WEEK
    while c <= t - STEP:
        row = mets.get(c)
        if row is not None and _pos(row[2]):
            vals.append(row[2])
        c += STEP
    return sum(vals) / len(vals) if len(vals) >= S2_MIN_OBS else None


def s3(mets, k, t):
    a, b = metric_point(mets, t, 0), metric_point(mets, t - WEEK, 0)
    p, p0 = price_P(k, t), price_P(k, t - WEEK)
    if None in (a, b, p, p0):
        return None
    return (a / b - 1) - (p / p0 - 1)


def s4(mets, t):
    a, b = metric_point(mets, t, 1), metric_point(mets, t - WEEK, 1)
    if a is None or b is None:
        return None
    return a / b - 1


def coin_records(k, fund, mets, times):
    """Per rebalance time: eligibility inputs, signals, entry and exit for the hold [t, t + 7d]."""
    out = []
    for t in times:
        e = price_E(k, t)
        x = price_E(k, t + WEEK)
        fallback = False
        if e is not None and x is None:
            x = last_close_before(k, t, t + WEEK)
            fallback = x is not None
        out.append(dict(
            t=t,
            aged=k.first_open is not None and k.first_open <= t - ELIGIBLE_AFTER,
            P=price_P(k, t), E=e, X=x, X_fallback=fallback,
            S1_funding7=s1(fund, t), S2_taker7=s2(mets, t), S3_oi_minus_price7=s3(mets, k, t),
            S4_toptrader_ls7=s4(mets, t)))
    return out


def extract_coin(dl_dir, led, symbol, data_before_iso, times):
    """Load one coin's verified files dated before data_before and return (records, files_used)."""
    max_ts = ts(data_before_iso)
    used = []

    def texts(dataset):
        return [read_verified(dl_dir, r, used) for r in led.get(dataset, {}).get(symbol, [])
                if period_before(r['period'], data_before_iso)]

    k = parse_klines(texts('um_klines_5m') + texts('um_klines_5m_daily'), max_ts)
    fund = FundingIndex(parse_funding(texts('um_fundingRate'), max_ts))
    mets = parse_metrics(texts('um_metrics'), max_ts)
    return coin_records(k, fund, mets, times), used
