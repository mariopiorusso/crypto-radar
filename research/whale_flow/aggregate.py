"""Stream-and-delete aggTrades aggregator (DEV-031).

One daily zip at a time: disk guard -> download -> size + SHA-256 vs published .CHECKSUM -> parse -> hourly
aggregates + daily notional histogram -> delete zip -> checkpoint. Rerunning resumes from the checkpoint.

Large-trade rule (plan 'large'): threshold for UTC day d = 99.9th percentile of aggTrade notional
(price * quantity, USDT) over the prior 30 UTC days d-30..d-1 of the same coin, from a log histogram with
BPD bins per decade; threshold = lower edge of the bin where the cumulative count from the top first reaches
ceil(0.001 * N). Undefined if fewer than MIN_PRIOR_DAYS of those 30 days were processed. A trade is large
if notional >= threshold. Taker side: is_buyer_maker true -> taker SELL, false -> taker BUY.
"""
import argparse
import hashlib
import io
import json
import math
import os
import sys
import time
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import common as cm

BPD = 100                 # histogram bins per decade of notional (bin width ~2.33%)
TOP_FRACTION = 0.001      # top 0.1%
LOOKBACK_DAYS = 30
MIN_PRIOR_DAYS = 20
# hourly record fields
FIELDS = ['hour', 'all_buy', 'all_sell', 'n_buy', 'n_sell', 'large_buy', 'large_sell', 'n_large_buy',
          'n_large_sell', 'first_price', 'last_price', 'threshold']


def nbin(notional):
    return math.floor(math.log10(notional) * BPD) if notional > 0 else -10 ** 6


def threshold_from_hists(hists):
    """hists: list of {bin: count}. Returns lower edge of the top-0.1% bin, or None."""
    tot = {}
    for h in hists:
        for b, c in h.items():
            tot[b] = tot.get(b, 0) + c
    n = sum(tot.values())
    if n == 0:
        return None
    k = math.ceil(TOP_FRACTION * n)
    cum = 0
    for b in sorted(tot, reverse=True):
        cum += tot[b]
        if cum >= k:
            return 10 ** (b / BPD)
    return None


def parse_lines(lines, threshold):
    """lines: iterable of text lines of a Binance aggTrades CSV (header optional).
    Returns (hourly {hour_ms: rec}, hist {bin: count}, n_rows)."""
    hourly, hist = {}, {}
    n = 0
    thr = threshold if threshold is not None else float('inf')
    for line in lines:
        p = line.split(',')
        if len(p) < 7:
            continue
        try:
            price = float(p[1])
            qty = float(p[2])
            t = int(p[5])
        except ValueError:
            continue  # header
        n += 1
        notional = price * qty
        b = math.floor(math.log10(notional) * BPD) if notional > 0 else -10 ** 6
        hist[b] = hist.get(b, 0) + 1
        h = t - t % 3600000
        r = hourly.get(h)
        if r is None:
            r = hourly[h] = [0.0, 0.0, 0, 0, 0.0, 0.0, 0, 0, price, price, t, t]
        sell = p[6].strip().lower() == 'true'
        big = notional >= thr
        if sell:
            r[1] += notional
            r[3] += 1
            if big:
                r[5] += notional
                r[7] += 1
        else:
            r[0] += notional
            r[2] += 1
            if big:
                r[4] += notional
                r[6] += 1
        if t < r[10]:
            r[10], r[8] = t, price
        if t >= r[11]:
            r[11], r[9] = t, price
    out = {}
    for h, r in hourly.items():
        out[h] = dict(hour=h, all_buy=r[0], all_sell=r[1], n_buy=r[2], n_sell=r[3], large_buy=r[4],
                      large_sell=r[5], n_large_buy=r[6], n_large_sell=r[7], first_price=r[8],
                      last_price=r[9], threshold=threshold)
    return out, hist, n


def parse_zip(path, threshold):
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if n.endswith('.csv')]
        if len(names) != 1:
            raise ValueError(f'expected one csv in {path}, got {names}')
        with z.open(names[0]) as fh:
            return parse_lines(io.TextIOWrapper(fh, encoding='utf-8', newline=''), threshold)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- checkpointed runner

class Budget(Exception):
    pass


class Collector:
    """State under data/dev031/agg/: ledger.jsonl (one line per day attempted), <SYM>.hourly.jsonl,
    <SYM>.hist.jsonl (daily histograms), state.json (bytes transferred)."""

    def __init__(self, root=None, sess=None, deadline=None, log=print):
        self.root = Path(root or cm.DATA / 'agg')
        self.root.mkdir(parents=True, exist_ok=True)
        self.tmp = self.root.parent / 'tmp_raw'
        self.tmp.mkdir(parents=True, exist_ok=True)
        self.sess = sess or cm.session()
        self.deadline = deadline
        self.log = log
        self.state_path = self.root / 'state.json'
        self.state = json.loads(self.state_path.read_text()) if self.state_path.exists() else \
            dict(bytes_transferred=0, files_ok=0, files_missing=0, free_bytes_start=cm.free_bytes(self.root),
                 started=datetime.now(timezone.utc).isoformat(), min_free_seen=None)
        self.done = self._done()

    def _done(self):
        done = set()
        p = self.root / 'ledger.jsonl'
        if p.exists():
            for line in p.read_text().splitlines():
                r = json.loads(line)
                done.add((r['symbol'], r['date']))
        return done

    def _save_state(self):
        tmp = self.state_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.state, indent=1))
        os.replace(tmp, self.state_path)

    def _append(self, name, rows):
        with open(self.root / name, 'a', encoding='utf-8') as fh:
            for r in rows:
                fh.write(json.dumps(r, separators=(',', ':')) + '\n')

    def hists(self, sym):
        p = self.root / f'{sym}.hist.jsonl'
        out = {}
        if p.exists():
            for line in p.read_text().splitlines():
                r = json.loads(line)
                out[r['date']] = {int(k): v for k, v in r['hist'].items()}
        return out

    def guard(self):
        free = cm.free_bytes(self.root)
        ms = self.state.get('min_free_seen')
        self.state['min_free_seen'] = free if ms is None else min(ms, free)
        if free < cm.MIN_FREE_BYTES:
            raise Budget(f'disk guard: free {free} < {cm.MIN_FREE_BYTES}')
        if self.state['bytes_transferred'] >= cm.MAX_TRANSFER_BYTES:
            raise Budget('transfer cap reached')
        if self.deadline and time.time() > self.deadline:
            raise Budget('time budget reached')

    def checksum(self, url):
        r = self.sess.get(url + '.CHECKSUM', timeout=30)
        self.state['bytes_transferred'] += len(r.content)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.text.split()[0].strip().lower()

    def process_day(self, sym, d, hist_cache):
        key = (sym, d.isoformat())
        if key in self.done:
            return
        self.guard()                                  # before every download
        url = cm.daily_url(sym, d)
        expected = self.checksum(url)
        rec = dict(symbol=sym, date=d.isoformat(), url=url)
        if expected is None:
            rec.update(status='MISSING')
            self.state['files_missing'] += 1
        else:
            path = self.tmp / f'{sym}-{d.isoformat()}.zip'
            got = 0
            try:
                with self.sess.get(url, stream=True, timeout=120) as r:
                    r.raise_for_status()
                    with open(path, 'wb') as fh:
                        for chunk in r.iter_content(1 << 20):
                            fh.write(chunk)
                            got += len(chunk)
                self.state['bytes_transferred'] += got
                sha = sha256_file(path)
                if sha != expected:
                    raise ValueError(f'checksum mismatch {sym} {d}: {sha} != {expected}')
                prior = [hist_cache[(d - timedelta(days=i)).isoformat()] for i in range(1, LOOKBACK_DAYS + 1)
                         if (d - timedelta(days=i)).isoformat() in hist_cache]
                thr = threshold_from_hists(prior) if len(prior) >= MIN_PRIOR_DAYS else None
                hourly, hist, n = parse_zip(path, thr)
            finally:
                if path.exists():
                    path.unlink()                     # never keep raw files
            day_lo = int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)
            rows = [hourly[h] for h in sorted(hourly) if day_lo <= h < day_lo + 86400000]
            self._append(f'{sym}.hourly.jsonl', rows)
            self._append(f'{sym}.hist.jsonl', [dict(date=d.isoformat(), hist={str(k): v for k, v in hist.items()})])
            hist_cache[d.isoformat()] = hist
            rec.update(status='OK', bytes=got, sha256=sha, checksum_ok=True, rows=n, hours=len(rows),
                       threshold=thr, n_prior_days=len(prior))
            self.state['files_ok'] += 1
        rec['free_bytes_after'] = cm.free_bytes(self.root)
        self._append('ledger.jsonl', [rec])          # ledger last: a crash mid-day redoes that day
        self.done.add(key)
        self._save_state()

    def run(self, plan_subset):
        """plan_subset: [{symbol, first_day, last_day}] in the pre-registered processing order."""
        stop = None
        try:
            for c in plan_subset:
                sym = c['symbol']
                hist_cache = self.hists(sym)
                d0, d1 = date.fromisoformat(c['first_day']), date.fromisoformat(c['last_day'])
                t0 = time.time()
                for d in cm.days(d0, d1):
                    self.process_day(sym, d, hist_cache)
                self.log(f'{sym} done in {time.time() - t0:.0f}s; transferred '
                         f'{self.state["bytes_transferred"] / 1e9:.2f} GB')
        except Budget as e:
            stop = str(e)
            self.log(f'STOP: {stop}')
        self.state['stop_reason'] = stop
        self.state['free_bytes_end'] = cm.free_bytes(self.root)
        self.state['kept_bytes'] = cm.dir_bytes(self.root)
        self.state['updated'] = datetime.now(timezone.utc).isoformat()
        self._save_state()
        return stop


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--minutes', type=float, default=70.0, help='processing time budget for this invocation')
    a = ap.parse_args(argv)
    # The study collection may only start from a committed, hash-recorded plan (docs/prereg/dev-031-plan.json).
    # DEV-031 attempt 1 stopped at sizing (subset too small for one run), so no plan exists yet.
    if not (cm.PLAN.exists() and cm.PLAN_SHA.exists()):
        print('REFUSED: no pre-registered plan (docs/prereg/dev-031-plan.json + .sha256); see docs/dev-031-sizing.md')
        return 2
    plan = json.loads(cm.PLAN.read_text(encoding='utf-8'))
    digest = hashlib.sha256(cm.PLAN.read_bytes()).hexdigest()
    if cm.PLAN_SHA.read_text().split()[0] != digest:
        print('REFUSED: plan hash does not match the recorded SHA-256')
        return 2
    subset = plan['subset']['coins']
    logp = cm.DATA / 'collect.log'

    def log(msg):
        line = f'{datetime.now(timezone.utc).isoformat(timespec="seconds")} {msg}'
        print(line, flush=True)
        with open(logp, 'a', encoding='utf-8') as fh:
            fh.write(line + '\n')

    log(f'collect start plan={digest[:12]} budget={a.minutes}min')
    col = Collector(deadline=time.time() + a.minutes * 60, log=log)
    stop = col.run(subset)
    log(f'collect end stop={stop} state={json.dumps(col.state)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
