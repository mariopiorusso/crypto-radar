"""DEV-031 resumable stream-and-delete collector for monthly Binance USD-M aggTrades (plan PR-DEV031-v1).

    python -m research.whale_flow.aggregate                       # collect (resumes), default --out C:/crypto-radar-data/dev031
    python -m research.whale_flow.aggregate --minutes 60          # stop cleanly after ~60 min (between files)
    python -m research.whale_flow.aggregate --status              # progress, bytes, disk; no network
    python -m research.whale_flow.aggregate --request-stop        # ask a running collector to stop after its current file

One file at a time: guards (stop request, time budget, disk >= 25 GB free, kept <= 1 GB, transfer cap 40 GB
across runs) -> .CHECKSUM -> download zip to <out>/tmp_raw -> size + SHA-256 vs .CHECKSUM -> stream-parse the
CSV member (never extracted) -> write <out>/agg/<SYM>/<YYYY-MM>.json atomically -> delete zip (always) ->
ledger line. A crash mid-file redoes that file. Ctrl+C stops cleanly between or inside a file.

Large-trade rule (plan large_order_rule): threshold for UTC day d = lower edge of the log-histogram bin
(100 bins per decade) where the count from the top first reaches ceil(0.001 * N) over days d-30..d-1;
undefined with fewer than 20 of those days. Taker side: is_buyer_maker true -> taker SELL.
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
DAY_MS = 86400000
HOUR_MS = 3600000
EPOCH = date(1970, 1, 1)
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


def day_threshold(hist_cache, dn):
    """Point-in-time threshold for day number dn (days since 1970-01-01) from days dn-30..dn-1 only."""
    prior = [hist_cache[dn - i] for i in range(1, LOOKBACK_DAYS + 1) if (dn - i) in hist_cache]
    return threshold_from_hists(prior) if len(prior) >= MIN_PRIOR_DAYS else None


def month_bounds_ms(ym):
    y, m = map(int, ym.split('-'))
    lo = datetime(y, m, 1, tzinfo=timezone.utc)
    hi = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=timezone.utc)
    return int(lo.timestamp() * 1000), int(hi.timestamp() * 1000)


def parse_month(lines, ym, hist_cache):
    """Stream one month of aggTrades CSV lines (header optional) in file order.

    hist_cache: {day_number: {bin: count}} with the coin's earlier days; this month's days are added to it.
    Returns dict(hourly={hour_ms: rec}, hists={day_number: hist}, thresholds={day_number: thr}, rows,
    out_of_order, out_of_month)."""
    lo, hi = month_bounds_ms(ym)
    hourly, thresholds, month_hists = {}, {}, {}
    n = ooo = oom = 0
    cur_day = None
    cur_thr = cur_hist = None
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
        if not lo <= t < hi:
            oom += 1
            continue
        n += 1
        dn = t // DAY_MS
        if dn != cur_day:
            if cur_day is not None and dn < cur_day:
                ooo += 1                                   # earlier day after a later one: use its own threshold
            if dn not in thresholds:
                thresholds[dn] = day_threshold(hist_cache, dn)   # days < dn only, never dn itself
                month_hists[dn] = hist_cache[dn] = {}
            cur_day, cur_thr, cur_hist = dn, thresholds[dn], month_hists[dn]
        notional = price * qty
        b = math.floor(math.log10(notional) * BPD) if notional > 0 else -10 ** 6
        cur_hist[b] = cur_hist.get(b, 0) + 1
        h = t - t % HOUR_MS
        r = hourly.get(h)
        if r is None:
            r = hourly[h] = [0.0, 0.0, 0, 0, 0.0, 0.0, 0, 0, price, price, t, t]
        big = cur_thr is not None and notional >= cur_thr
        if p[6].strip().lower() == 'true':                # buyer is maker -> taker SELL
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
        out[h] = [h, r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], thresholds[h // DAY_MS]]
    return dict(hourly=out, hists=month_hists, thresholds=thresholds, rows=n, out_of_order=ooo, out_of_month=oom)


def zip_member_lines(path):
    z = zipfile.ZipFile(path)
    names = [x for x in z.namelist() if x.endswith('.csv')]
    if len(names) != 1:
        z.close()
        raise ValueError(f'expected one csv in {path}, got {names}')
    return z, io.TextIOWrapper(z.open(names[0]), encoding='utf-8', newline='')


def parse_btc_klines(lines):
    """{date_iso: open} from a Binance kline CSV (header optional; open_time in ms or us)."""
    out = {}
    for line in lines:
        p = line.split(',')
        if len(p) < 2:
            continue
        try:
            ot, op = int(p[0]), float(p[1])
        except ValueError:
            continue
        if ot > 10 ** 14:
            ot //= 1000
        out[(EPOCH + timedelta(days=ot // DAY_MS)).isoformat()] = op
    return out


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def write_json_atomic(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(obj, separators=(',', ':')), encoding='utf-8')
    os.replace(tmp, path)


def prev_months(ym, k):
    y, m = map(int, ym.split('-'))
    out = []
    for _ in range(k):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        out.append(f'{y:04d}-{m:02d}')
    return out


# ---------------------------------------------------------------- checkpointed collector

class Stop(Exception):
    pass


def plan_items(plan):
    """Processing order: BTC kline months, then coin by coin, months ascending. [(kind, sym, ym, expected_bytes)]."""
    months = plan['subset']['months']
    items = [('btc_kline', 'BTCUSDT', ym, 0) for ym in months]
    for c in plan['subset']['coins']:
        for ym, eb in zip(months, c['expected_bytes']):
            items.append(('aggtrades', c['symbol'], ym, eb))
    return items


def item_key(kind, sym, ym):
    return f'{kind}:{sym}:{ym}'


def read_ledger(out):
    p = Path(out) / 'ledger.jsonl'
    led = {}
    if p.exists():
        for line in p.read_text(encoding='utf-8').splitlines():
            if line.strip():
                r = json.loads(line)
                led[r['key']] = r
    return led


def collection_status(out, plan):
    out = Path(out)
    led = read_ledger(out)
    items = plan_items(plan)
    keys = [item_key(k, s, m) for k, s, m, _ in items]
    done = [k for k in keys if k in led]
    ok = [k for k in done if led[k]['status'] == 'OK']
    missing = [k for k in done if led[k]['status'] == 'MISSING']
    state = json.loads((out / 'state.json').read_text()) if (out / 'state.json').exists() else {}
    per_coin = {}
    for k, s, m, _ in items:
        per_coin.setdefault(s, [0, 0])
        per_coin[s][1] += 1
        if item_key(k, s, m) in led:
            per_coin[s][0] += 1
    remaining_expected = sum(eb for k, s, m, eb in items if item_key(k, s, m) not in led)
    return dict(out=str(out), plan_id=plan['id'], items_total=len(keys), items_done=len(done), items_ok=len(ok),
                items_missing=len(missing), missing=missing, complete=len(done) == len(keys),
                bytes_transferred=state.get('bytes_transferred', 0), transfer_cap=cm.MAX_TRANSFER_BYTES,
                remaining_expected_bytes=remaining_expected,
                kept_bytes=kept_bytes(out), kept_cap=cm.MAX_KEPT_BYTES,
                free_bytes=cm.free_bytes(out) if out.exists() else None, min_free=cm.MIN_FREE_BYTES,
                stop_reason=state.get('stop_reason'), updated=state.get('updated'),
                per_coin={s: f'{a}/{b}' for s, (a, b) in per_coin.items()})


def kept_bytes(out):
    out = Path(out)
    if not out.exists():
        return 0
    return sum(f.stat().st_size for f in out.rglob('*') if f.is_file() and 'tmp_raw' not in f.parts)


class Collector:
    def __init__(self, out, plan, sess=None, deadline=None, log=print):
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.tmp = self.out / 'tmp_raw'
        self.tmp.mkdir(exist_ok=True)
        self.plan = plan
        self.sess = sess or cm.session()
        self.deadline = deadline
        self.log = log
        self.state_path = self.out / 'state.json'
        if self.state_path.exists():
            self.state = json.loads(self.state_path.read_text())
        else:
            self.state = dict(plan_id=plan['id'], bytes_transferred=0, files_ok=0, files_missing=0,
                              free_bytes_first_start=cm.free_bytes(self.out),
                              started=datetime.now(timezone.utc).isoformat(), min_free_seen=None, runs=[])
        self.ledger = read_ledger(self.out)

    # -- persistence
    def _save_state(self):
        self.state['updated'] = datetime.now(timezone.utc).isoformat()
        tmp = self.state_path.with_name('state.json.tmp')
        tmp.write_text(json.dumps(self.state, indent=1))
        os.replace(tmp, self.state_path)

    def _ledger_append(self, rec):
        with open(self.out / 'ledger.jsonl', 'a', encoding='utf-8') as fh:
            fh.write(json.dumps(rec, separators=(',', ':')) + '\n')
            fh.flush()
            os.fsync(fh.fileno())
        self.ledger[rec['key']] = rec

    # -- guards, checked before every download
    def guard(self, expected_bytes):
        stop_file = self.out / 'STOP'
        if stop_file.exists():
            stop_file.unlink()
            raise Stop('stop requested')
        if self.deadline and time.time() > self.deadline:
            raise Stop('time budget reached')
        free = cm.free_bytes(self.out)
        ms = self.state.get('min_free_seen')
        self.state['min_free_seen'] = free if ms is None else min(ms, free)
        if free < cm.MIN_FREE_BYTES:
            raise Stop(f'disk guard: free {free} < {cm.MIN_FREE_BYTES}')
        kept = kept_bytes(self.out)
        if kept > cm.MAX_KEPT_BYTES:
            raise Stop(f'kept-data cap: {kept} > {cm.MAX_KEPT_BYTES}')
        if self.state['bytes_transferred'] + expected_bytes > cm.MAX_TRANSFER_BYTES:
            raise Stop(f'transfer cap: {self.state["bytes_transferred"]} + {expected_bytes} > {cm.MAX_TRANSFER_BYTES}')
        return free

    def checksum(self, url):
        r = self.sess.get(url + '.CHECKSUM', timeout=60)
        self.state['bytes_transferred'] += len(r.content)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.text.split()[0].strip().lower()

    def download(self, url, path):
        got = 0
        try:
            with self.sess.get(url, stream=True, timeout=300) as r:
                r.raise_for_status()
                with open(path, 'wb') as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk)
                        got += len(chunk)
        finally:
            self.state['bytes_transferred'] += got
        return got

    def hist_cache(self, sym, ym):
        cache = {}
        for pm in prev_months(ym, 2):
            p = self.out / 'agg' / sym / f'{pm}.json'
            if p.exists():
                obj = json.loads(p.read_text(encoding='utf-8'))
                for d, h in obj['hists'].items():
                    cache[(date.fromisoformat(d) - EPOCH).days] = {int(b): c for b, c in h.items()}
        return cache

    def process(self, kind, sym, ym, expected):
        key = item_key(kind, sym, ym)
        if key in self.ledger:
            return
        free_before = self.guard(expected)
        url = cm.monthly_url(sym, ym) if kind == 'aggtrades' else cm.btc_kline_url(ym)
        t0 = time.time()
        sha_expected = self.checksum(url)
        rec = dict(key=key, kind=kind, symbol=sym, month=ym, url=url, free_bytes_before=free_before)
        if sha_expected is None:
            rec.update(status='MISSING')
            self.state['files_missing'] += 1
        else:
            path = self.tmp / f'{sym}-{kind}-{ym}.zip'
            try:
                got = self.download(url, path)
                sha = sha256_file(path)
                if sha != sha_expected:
                    raise ValueError(f'checksum mismatch {key}: {sha} != {sha_expected}')
                z, fh = zip_member_lines(path)
                try:
                    if kind == 'aggtrades':
                        cache = self.hist_cache(sym, ym)
                        res = parse_month(fh, ym, cache)
                    else:
                        opens = parse_btc_klines(fh)
                finally:
                    fh.close()
                    z.close()
            finally:
                if path.exists():
                    path.unlink()                         # never keep raw files
            if kind == 'aggtrades':
                iso = lambda dn: (EPOCH + timedelta(days=dn)).isoformat()   # noqa: E731
                obj = dict(symbol=sym, month=ym, plan_id=self.plan['id'], fields=FIELDS,
                           hourly=[res['hourly'][h] for h in sorted(res['hourly'])],
                           hists={iso(dn): {str(b): c for b, c in sorted(h.items())} for dn, h in sorted(res['hists'].items())},
                           thresholds={iso(dn): v for dn, v in sorted(res['thresholds'].items())},
                           rows=res['rows'], out_of_order=res['out_of_order'], out_of_month=res['out_of_month'])
                write_json_atomic(self.out / 'agg' / sym / f'{ym}.json', obj)
                rec.update(rows=res['rows'], hours=len(res['hourly']), out_of_order=res['out_of_order'],
                           out_of_month=res['out_of_month'],
                           days_with_threshold=sum(v is not None for v in res['thresholds'].values()))
            else:
                write_json_atomic(self.out / 'btc' / f'{ym}.json', dict(month=ym, open_by_date=opens))
                rec.update(days=len(opens))
            rec.update(status='OK', bytes=got, expected_bytes=expected, sha256=sha, checksum_ok=True)
            self.state['files_ok'] += 1
        rec['seconds'] = round(time.time() - t0, 2)
        rec['free_bytes_after'] = cm.free_bytes(self.out)
        rec['utc'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
        self._ledger_append(rec)                          # ledger last: a crash mid-file redoes that file
        self._save_state()
        self.log(f'{key} {rec["status"]} {rec.get("bytes", 0) / 1e6:.1f} MB {rec["seconds"]}s '
                 f'total {self.state["bytes_transferred"] / 1e9:.2f} GB free {rec["free_bytes_after"] / 1e9:.1f} GB')

    def run(self):
        stop = None
        run = dict(start=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                   bytes_start=self.state['bytes_transferred'], free_start=cm.free_bytes(self.out))
        try:
            for kind, sym, ym, eb in plan_items(self.plan):
                self.process(kind, sym, ym, eb)
        except Stop as e:
            stop = str(e)
        except KeyboardInterrupt:
            stop = 'interrupted (Ctrl+C)'
        finally:
            run.update(end=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                       bytes_end=self.state['bytes_transferred'], free_end=cm.free_bytes(self.out), stop=stop)
            self.state.setdefault('runs', []).append(run)
            self.state['stop_reason'] = stop
            self.state['kept_bytes'] = kept_bytes(self.out)
            self._save_state()
        self.log(f'STOP: {stop}' if stop else 'collection complete')
        return stop


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=str(cm.DEFAULT_OUT), help='output folder (default %(default)s)')
    ap.add_argument('--minutes', type=float, default=None, help='stop cleanly after this many minutes')
    ap.add_argument('--status', action='store_true', help='print progress and exit (no network)')
    ap.add_argument('--request-stop', action='store_true', help='ask a running collector to stop after its current file')
    a = ap.parse_args(argv)
    plan, digest = cm.load_plan()
    out = Path(a.out)
    if a.status:
        print(json.dumps(collection_status(out, plan), indent=1))
        return 0
    if a.request_stop:
        out.mkdir(parents=True, exist_ok=True)
        (out / 'STOP').write_text('stop requested\n')
        print(f'stop requested: {out / "STOP"}')
        return 0
    out.mkdir(parents=True, exist_ok=True)
    lock = out / 'COLLECT.lock'
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        print(f'REFUSED: {lock} exists (another collector running?). Delete it only if none is running.')
        return 2
    os.write(fd, f'{os.getpid()} {datetime.now(timezone.utc).isoformat()}\n'.encode())
    os.close(fd)
    logp = out / 'collect.log'

    def log(msg):
        line = f'{datetime.now(timezone.utc).isoformat(timespec="seconds")} {msg}'
        print(line, flush=True)
        with open(logp, 'a', encoding='utf-8') as fh:
            fh.write(line + '\n')

    try:
        log(f'collect start plan={plan["id"]} sha256={digest[:12]} out={out} minutes={a.minutes}')
        col = Collector(out, plan, deadline=time.time() + a.minutes * 60 if a.minutes else None, log=log)
        stop = col.run()
        st = collection_status(out, plan)
        log(f'collect end stop={stop} done={st["items_done"]}/{st["items_total"]} '
            f'transferred={st["bytes_transferred"] / 1e9:.2f} GB kept={st["kept_bytes"] / 1e6:.1f} MB')
    finally:
        lock.unlink(missing_ok=True)
    return 0 if stop is None else 3


if __name__ == '__main__':
    sys.exit(main())
