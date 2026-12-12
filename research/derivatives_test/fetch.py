"""DEV-021: capped download of the datasets named by the frozen DEV-020 plan (PR-DEV020-v1).

Reuses the DEV-019 downloader's dataset paths and Binance .CHECKSUM parsing
(scripts/public_history_download.py); adds a run-wide cap of 50 GB (owner-approved for DEV-021), parallel
requests and percent-encoding of the non-ASCII symbol. Every file's size is taken from HTTP HEAD first and the
whole plan (plus bytes already in the ledgers) must fit under the cap before anything is downloaded. A file
counts only if its SHA-256 matches the published .CHECKSUM (status VERIFIED); 404 is MISSING (unknown, never
zero).

aggTrades (H3/H5) is NOT downloaded: `python -m research.derivatives_test.fetch --size-aggtrades` measures it
with HEAD only; the measured size exceeds the cap, so H3/H5 are NOT_TESTED under the plan's own rule.

    python -m research.derivatives_test.fetch --size-aggtrades     # HEAD only, writes data/dev021/aggtrades_size.json
    python -m research.derivatives_test.fetch                      # klines 5m, fundingRate, metrics
"""
import argparse
import hashlib
import json
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from research.derivatives_prereg.dev_checks import load_universe
from scripts import public_history_download as dl

OUT = Path('data/dev021/dl')
CAP_BYTES = 50_000_000_000          # DEV-021 download cap (owner approval by promotion to READY)
THREADS = 24
UA = {'User-Agent': 'offline-research-client'}

# (dataset, start, end). Klines from 2023-11 so that 30-day eligibility and the 72 h lookback are defined from
# 2024-01-01; metrics from 2023-12-31 for the 24 h lookback; all files end at 2026-11-30 (test ends 2026-12-01).
JOBS = [
    ('um_klines_5m', '2023-11-01', '2026-11-30'),
    ('um_fundingRate', '2023-12-01', '2026-11-30'),
    ('um_metrics', '2023-12-31', '2026-11-30'),
]
AGGTRADES_WINDOWS = [('2024-12-24', '2025-06-30'), ('2025-07-01', '2026-11-30')]  # H3 dev + test (with lookback)


def quote(url):
    return urllib.parse.quote(url, safe=':/')


def _open(url, method='GET', timeout=120):
    req = urllib.request.Request(quote(url), method=method, headers=UA)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.headers, (r.read() if method == 'GET' else None)
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return e.code, None, None
            err = e
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            err = e
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f'{url}: {err}')


def head(url):
    code, headers, _ = _open(url, 'HEAD', 60)
    if code in (403, 404):
        return 'MISSING'
    n = headers.get('Content-Length')
    return int(n) if n is not None else None


def read_ledger(out=OUT):
    recs = {}
    for p in sorted(Path(out).glob('*/ledger.jsonl')):
        for line in p.read_text(encoding='utf-8').splitlines():
            if line.strip():
                r = json.loads(line)
                recs[r['url']] = r
    return recs


def ledgered_bytes(recs):
    return sum(r.get('bytes', 0) for r in recs.values() if r['status'] == 'VERIFIED')


def plan_items(dataset, symbols, start, end):
    return dl.plan(dataset, symbols, start, end)


def size_items(items):
    with ThreadPoolExecutor(THREADS) as ex:
        sizes = list(ex.map(lambda i: head(i['url']), items))
    for i, s in zip(items, sizes):
        i['size'] = None if s == 'MISSING' else s
        i['status'] = 'MISSING' if s == 'MISSING' else 'PLANNED'
    return items


def enforce_cap(items, already, cap=CAP_BYTES):
    unknown = [i['url'] for i in items if i['status'] != 'MISSING' and i['size'] is None]
    if unknown:
        raise dl.Refused(f'size unknown for {len(unknown)} file(s), e.g. {unknown[0]}')
    planned = sum(i['size'] for i in items if i['status'] != 'MISSING')
    if planned + already > cap:
        raise dl.Refused(f'planned {planned} + already {already} bytes exceeds cap {cap}')
    return planned


def fetch_one(item, out):
    rec = {k: item[k] for k in ('dataset', 'symbol', 'period', 'url')}
    rec['fetched_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    if item['status'] == 'MISSING':
        rec.update(status='MISSING', bytes=0)
        return rec
    code, _, body = _open(item['url'])
    if code in (403, 404):
        rec.update(status='MISSING', bytes=0)
        return rec
    digest = hashlib.sha256(body).hexdigest()
    rec.update(sha256=digest, bytes=len(body))
    try:
        c, _, ck = _open(item['url'] + '.CHECKSUM')
        expected = dl.parse_checksum(ck.decode()) if c == 200 else None
    except ValueError:
        expected = None
    if expected is None:
        rec.update(status='CHECKSUM_UNAVAILABLE', bytes=0)
    elif expected != digest:
        rec.update(status='CHECKSUM_MISMATCH', expected_sha256=expected, bytes=0)
    else:
        rec['status'] = 'VERIFIED'
        dest = out / item['dataset'] / item['symbol'] / item['url'].rsplit('/', 1)[1]
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
        rec['path'] = str(dest.relative_to(out))
    return rec


def download(items, out=OUT):
    """Fetch planned items not yet VERIFIED/MISSING in the ledger; append one ledger line per file."""
    done = read_ledger(out)
    todo = [i for i in items if done.get(i['url'], {}).get('status') not in ('VERIFIED', 'MISSING')]
    lock = threading.Lock()
    counts = {}
    if not todo:
        return counts
    ds = todo[0]['dataset']
    (out / ds).mkdir(parents=True, exist_ok=True)
    with open(out / ds / 'ledger.jsonl', 'a', encoding='utf-8') as ledger, ThreadPoolExecutor(THREADS) as ex:
        for k, rec in enumerate(ex.map(lambda i: fetch_one(i, out), todo)):
            with lock:
                ledger.write(json.dumps(rec, ensure_ascii=False) + '\n')
                counts[rec['status']] = counts.get(rec['status'], 0) + 1
            if k % 2000 == 0:
                ledger.flush()
                print(ds, k, len(todo), counts, flush=True)
    return counts


def klines_daily_fallback(symbols, out=OUT):
    """Daily 5m-kline items for months with no monthly file, after the symbol's first monthly file (plan:
    'daily files for a month whose monthly file is absent'); the last month is always eligible."""
    recs = [r for r in read_ledger(out).values() if r['dataset'] == 'um_klines_5m']
    items = []
    last_month = JOBS[0][2][:7]
    for s in symbols:
        mine = {r['period']: r['status'] for r in recs if r['symbol'] == s}
        verified = sorted(p for p, st in mine.items() if st == 'VERIFIED')
        for p, st in sorted(mine.items()):
            if st == 'MISSING' and ((verified and p > verified[0]) or p == last_month):
                y, m = map(int, p.split('-'))
                nxt = f'{y + (m == 12)}-{m % 12 + 1:02d}-01'
                end = (date.fromisoformat(nxt) - timedelta(days=1)).isoformat()
                items += plan_items('um_klines_5m_daily', [s], f'{p}-01', end)
    return items


def size_aggtrades(symbols):
    """HEAD-only measurement of the daily aggTrades files the plan needs for H3/H5."""
    items = []
    for start, end in AGGTRADES_WINDOWS:
        items += plan_items('um_aggTrades', symbols, start, end)
    size_items(items)
    present = [i for i in items if i['status'] != 'MISSING']
    unknown = sum(i['size'] is None for i in present)
    total = sum(i['size'] or 0 for i in present)
    return dict(dataset='um_aggTrades', windows=AGGTRADES_WINDOWS, symbols=len(symbols), files_planned=len(items),
                files_present=len(present), files_missing=len(items) - len(present), size_unknown=unknown,
                total_bytes=total, cap_bytes=CAP_BYTES, exceeds_cap=total > CAP_BYTES,
                by_symbol={s: sum(i['size'] or 0 for i in present if i['symbol'] == s) for s in symbols})


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--size-aggtrades', action='store_true')
    ap.add_argument('--plan-only', action='store_true')
    a = ap.parse_args(argv)
    symbols = [u['symbol'] for u in load_universe()]
    if a.size_aggtrades:
        res = size_aggtrades(symbols)
        Path('data/dev021').mkdir(parents=True, exist_ok=True)
        Path('data/dev021/aggtrades_size.json').write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding='utf-8')
        print(json.dumps({k: v for k, v in res.items() if k != 'by_symbol'}))
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    plans = []
    for dataset, start, end in JOBS:
        items = size_items(plan_items(dataset, symbols, start, end))
        plans.append(items)
        print(dataset, 'planned', len(items), 'bytes', sum(i['size'] or 0 for i in items), flush=True)
    already = ledgered_bytes(read_ledger())
    planned = enforce_cap([i for p in plans for i in p], already)
    print('total planned bytes', planned, 'already', already, 'cap', CAP_BYTES, flush=True)
    if a.plan_only:
        return 0
    for items in plans:
        print(items[0]['dataset'], download(items), flush=True)
    fb = size_items(klines_daily_fallback(symbols))
    if fb:
        enforce_cap(fb, ledgered_bytes(read_ledger()))
        print('um_klines_5m_daily', download(fb), flush=True)
    bad = [r for r in read_ledger().values() if r['status'] not in ('VERIFIED', 'MISSING')]
    print('non-verified files:', len(bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
