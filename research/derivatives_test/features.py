"""DEV-021: as-of features and events exactly as defined in docs/prereg/dev-020-plan.json (PR-DEV020-v1).

Data are the VERIFIED Binance USD-M files listed in the download ledgers (data/dev021/dl/*/ledger.jsonl); any
other file is treated as missing. A missing file, row or cell makes a feature undefined (None), never zero, and an
undefined feature makes a condition false.

Loaders take `max_ts` so the development run reads no row at or after the end of the development period.
"""
import csv
import io
import json
import math
import zipfile
from array import array
from bisect import bisect_left
from datetime import datetime, timezone
from pathlib import Path

from research.derivatives_prereg import dev_checks as dc

H = 3600
DAY = 86400
STEP = 300
T0 = datetime(2023, 11, 1, tzinfo=timezone.utc).timestamp()   # first kline slot downloaded
ELIGIBLE_AFTER = 30 * DAY
NAN = float('nan')


def ts(s):
    return datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()


# ---------------------------------------------------------------- loading

def verified_paths(dl_dir, dataset):
    """{symbol: [path, ...]} for VERIFIED ledger entries of a dataset (last ledger line per URL wins)."""
    recs = {}
    for p in Path(dl_dir).glob('*/ledger.jsonl'):
        for line in p.read_text(encoding='utf-8').splitlines():
            if line.strip():
                r = json.loads(line)
                if r['dataset'] == dataset:
                    recs[r['url']] = r
    out = {}
    for r in recs.values():
        if r['status'] == 'VERIFIED':
            out.setdefault(r['symbol'], []).append(Path(dl_dir) / r['path'])
    return {s: sorted(v) for s, v in out.items()}


def _rows(path):
    with zipfile.ZipFile(path) as z:
        text = z.read(z.namelist()[0]).decode('utf-8')
    rows = list(csv.reader(io.StringIO(text)))
    if rows and rows[0] and not rows[0][0].strip().lstrip('-').isdigit():
        rows = rows[1:]  # header row (newer files)
    return [r for r in rows if r and r[0].strip()]


def _ms(v):
    v = int(v)
    return v / 1e6 if v > 10 ** 14 else v / 1e3   # microsecond timestamps in some newer files


class Klines:
    """5m closes on a fixed slot grid from T0: close[k] is the close of the kline with open_time T0 + 300 k."""

    def __init__(self, n_slots):
        self.close = array('d', [NAN]) * n_slots
        self.first_open = None

    def add(self, open_s, close):
        k = int(round((open_s - T0) / STEP))
        if 0 <= k < len(self.close) and math.isnan(self.close[k]):
            self.close[k] = close
        if self.first_open is None or open_s < self.first_open:
            self.first_open = open_s

    def price(self, t):
        """P(s,t): close of the kline with open_time = t - 5 min."""
        k = int(round((t - STEP - T0) / STEP))
        if 0 <= k < len(self.close):
            v = self.close[k]
            return None if math.isnan(v) else v
        return None

    def eligible(self, t):
        return self.first_open is not None and self.first_open <= t - ELIGIBLE_AFTER and self.price(t) is not None

    def series(self, start, end):
        """Bench points (open_time + 300 s, close) with open_time >= max(first_open + 30 d, start) and
        open_time + 300 <= end."""
        if self.first_open is None:
            return []
        lo = max(self.first_open + ELIGIBLE_AFTER, start)
        k0 = max(0, int(math.ceil((lo - T0) / STEP)))
        out = []
        for k in range(k0, len(self.close)):
            t = T0 + k * STEP + STEP
            if t > end:
                break
            v = self.close[k]
            if not math.isnan(v) and v > 0:
                out.append((t, v))
        return out


def load_klines(paths, n_slots, max_ts=math.inf):
    k = Klines(n_slots)
    for p in paths:
        for r in _rows(p):
            o = _ms(r[0])
            if o + STEP > max_ts:   # kline closes after max_ts: not known
                continue
            c = float(r[4])
            if c > 0:
                k.add(o, c)
    return k


class Funding:
    def __init__(self, rows):
        rows = sorted(rows)
        self.rows = rows
        self.times = [r[0] for r in rows]

    def f8(self, t):
        """F8(s,t) (plan 'F8'); identical to dev_checks.funding_8h, with a precomputed time index."""
        i = bisect_left(self.times, t) - 1
        if i < 0:
            return None
        ct, interval, rate = self.rows[i]
        if t - ct > (interval + dc.H1_MAX_STALENESS_EXTRA_H) * H:
            return None
        return rate * 8.0 / interval


def load_funding(paths, max_ts=math.inf):
    out = []
    for p in paths:
        for r in _rows(p):
            ct = _ms(r[0])
            if ct >= max_ts:
                continue
            try:
                out.append((ct, float(r[1]), float(r[2])))
            except (ValueError, IndexError):
                continue   # empty cell -> unknown
    return Funding(out)


def load_metrics(paths, max_ts=math.inf):
    """{create_time_s: (sum_open_interest, sum_open_interest_value)} for rows at HH:55:00 only (the only rows a
    whole-hour decision uses: create_time = t - 5 min). Duplicates: first occurrence kept (plan)."""
    out = {}
    for p in paths:
        with zipfile.ZipFile(p) as z:
            text = z.read(z.namelist()[0]).decode('utf-8')
        rows = list(csv.reader(io.StringIO(text)))
        if not rows:
            continue
        hdr = rows[0]
        ci, oi, ov = hdr.index('create_time'), hdr.index('sum_open_interest'), hdr.index('sum_open_interest_value')
        for r in rows[1:]:
            if not r or not r[ci].endswith(':55:00'):
                continue
            t = dc.parse_metrics_time(r[ci])
            if t + STEP > max_ts or t in out:
                continue
            try:
                out[t] = (float(r[oi]), float(r[ov]))
            except ValueError:
                out[t] = (NAN, NAN)   # empty cell: row present but undefined (kept so a later duplicate is ignored)
    return out


def metrics_values(metrics, t):
    """(dOI24, dPm24) via dev_checks.h2_values; NaN cells -> undefined."""
    for tt in (t - STEP, t - 24 * H - STEP):
        row = metrics.get(tt)
        if row is not None and (math.isnan(row[0]) or math.isnan(row[1])):
            return None
    return dc.h2_values(metrics, t)


# ---------------------------------------------------------------- conditions and events

def h1(f8):
    return f8 is not None and f8 <= dc.H1_FUNDING_8H_MAX


def h2(v):
    return v is not None and v[0] >= dc.H2_OI_CHANGE_MIN and v[1] >= dc.H2_PRICE_CHANGE_MIN


def r72(k, t):
    p, p0 = k.price(t), k.price(t - 72 * H)
    if p is None or p0 is None:
        return None
    return p / p0 - 1


def top3(r72_by_coin):
    """Coins ranked 1..3 by R72 descending, ties by coin_id ascending."""
    ranked = sorted(r72_by_coin.items(), key=lambda x: (-x[1], x[0]))
    return [c for c, _ in ranked[:3]]


def hours(start, end):
    t = int(math.ceil(start / H)) * H
    while t < end:
        yield t
        t += H


def build_events(universe, kl, fund, mets, start, end, h4_end=None):
    """Return {hypothesis: [(t, coin_id)]} with the 24 h per-coin cooldown, plus per-hour diagnostics.
    universe: [{'coin_id', 'symbol'}]; kl/fund/mets keyed by coin_id."""
    flags = {'H1_funding_neg_extreme': [], 'H2_oi_price_up': [], 'H4_top3_72h_gainer': []}
    diag = dict(hours=0, coin_hours_eligible=0, f8_defined=0, h2_defined=0, r72_defined=0)
    for t in hours(start, end):
        diag['hours'] += 1
        rs = {}
        for u in universe:
            c = u['coin_id']
            k = kl.get(c)
            if k is None or not k.eligible(t):
                continue
            diag['coin_hours_eligible'] += 1
            f = fund[c].f8(t) if c in fund else None
            diag['f8_defined'] += f is not None
            v = metrics_values(mets[c], t) if c in mets else None
            diag['h2_defined'] += v is not None
            flags['H1_funding_neg_extreme'].append((t, c, h1(f)))
            flags['H2_oi_price_up'].append((t, c, h2(v)))
            r = r72(k, t)
            if r is not None:
                rs[c] = r
        diag['r72_defined'] += len(rs)
        if h4_end is None or t < h4_end:
            win = set(top3(rs))
            for c in rs:
                flags['H4_top3_72h_gainer'].append((t, c, c in win))
    return {h: dc.events_with_cooldown(f) for h, f in flags.items()}, diag


def btc_monthly_returns(k, months):
    """{YYYY-MM: return} of the last 5m close of each month vs the last 5m close of the previous month."""
    def last_close(y, m):
        end = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=timezone.utc).timestamp()
        t = end
        while t > end - 3 * DAY:
            p = k.price(t)
            if p is not None:
                return p
            t -= STEP
        return None
    out = {}
    for ym in months:
        y, m = map(int, ym.split('-'))
        py, pm = (y - 1, 12) if m == 1 else (y, m - 1)
        a, b = last_close(py, pm), last_close(y, m)
        out[ym] = None if a is None or b is None else b / a - 1
    return out
