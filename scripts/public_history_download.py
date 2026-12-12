"""DEV-019: capped downloader for free public derivatives / trade-flow history files.

Public, unauthenticated static files only (no API keys, accounts, websockets or
paid data). Every run must pass ``--max-bytes``; the planned total plus bytes
already recorded in the output folder's ledger must fit under it, and under the
hard ceiling ``HARD_CAP_BYTES`` (the owner-approved 2 GB sample). Sizes are
taken from HTTP HEAD before anything is downloaded; an unknown size refuses the
run. Binance ``.CHECKSUM`` files are verified (SHA-256); a mismatch deletes the
file. A file the host does not have (404) is recorded as MISSING: that interval
is unknown, never zero activity.

Example (plan only)::

    python -m scripts.public_history_download --source binance --dataset um_metrics \
        --symbols BTCUSDT --start 2026-11-01 --end 2026-11-03 \
        --out-dir data/dev019/sample --max-bytes 50000000 --plan
"""
import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

HARD_CAP_BYTES = 2_000_000_000
UA = {'User-Agent': 'offline-research-client'}
BINANCE = 'https://data.binance.vision/'

# dataset -> (source, cadence, path template). {s}=symbol, {d}=YYYY-MM-DD or YYYY-MM.
DATASETS = {
    'um_metrics': ('binance', 'daily', 'data/futures/um/daily/metrics/{s}/{s}-metrics-{d}.zip'),
    'um_fundingRate': ('binance', 'monthly', 'data/futures/um/monthly/fundingRate/{s}/{s}-fundingRate-{d}.zip'),
    'um_aggTrades': ('binance', 'daily', 'data/futures/um/daily/aggTrades/{s}/{s}-aggTrades-{d}.zip'),
    # DEV-021: 5m klines for the bench price series (monthly; daily files for a month without a monthly file).
    'um_klines_5m': ('binance', 'monthly', 'data/futures/um/monthly/klines/{s}/5m/{s}-5m-{d}.zip'),
    'um_klines_5m_daily': ('binance', 'daily', 'data/futures/um/daily/klines/{s}/5m/{s}-5m-{d}.zip'),
    'um_trades': ('binance', 'daily', 'data/futures/um/daily/trades/{s}/{s}-trades-{d}.zip'),
    'spot_aggTrades': ('binance', 'daily', 'data/spot/daily/aggTrades/{s}/{s}-aggTrades-{d}.zip'),
    'cm_liquidationSnapshot': ('binance', 'daily', 'data/futures/cm/daily/liquidationSnapshot/{s}/{s}-liquidationSnapshot-{d}.zip'),
    'bybit_trading': ('bybit', 'daily', 'https://public.bybit.com/trading/{s}/{s}{d}.csv.gz'),
    'okx_trades': ('okx', 'daily', 'https://static.okx.com/cdn/okex/traderecords/trades/daily/{c}/{s}-trades-{d}.zip'),
}
LEDGER = 'ledger.jsonl'


class Refused(Exception):
    """Raised when a run would violate a guardrail; nothing is downloaded."""


def periods(cadence, start, end):
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    if e < s:
        raise Refused('end is before start')
    if e >= date.today():
        raise Refused('end must be before today (UTC files for today are not final)')
    out, d = [], s
    while d <= e:
        if cadence == 'daily':
            out.append(d.isoformat())
            d += timedelta(days=1)
        else:
            out.append(d.strftime('%Y-%m'))
            d = (d.replace(day=1) + timedelta(days=32)).replace(day=1)
    return list(dict.fromkeys(out))


def file_url(dataset, symbol, period):
    source, _, tmpl = DATASETS[dataset]
    path = tmpl.format(s=symbol, d=period, c=period.replace('-', ''))
    return path if path.startswith('https://') else BINANCE + path


def plan(dataset, symbols, start, end):
    _, cadence, _ = DATASETS[dataset]
    return [{'dataset': dataset, 'symbol': s, 'period': p, 'url': file_url(dataset, s, p)}
            for s in symbols for p in periods(cadence, start, end)]


def ledger_bytes(out_dir):
    path = Path(out_dir) / LEDGER
    if not path.exists():
        return 0
    total = 0
    for line in path.read_text(encoding='utf-8').splitlines():
        rec = json.loads(line)
        if rec.get('status') in ('VERIFIED', 'NO_CHECKSUM_PUBLISHED'):
            total += rec.get('bytes', 0)
    return total


def check_out_dir(out_dir, root):
    out, base = Path(out_dir).resolve(), (Path(root) / 'data').resolve()
    if base != out and base not in out.parents:
        raise Refused(f'--out-dir must be inside {base} (gitignored)')
    return out


def enforce_cap(items, max_bytes, already):
    if max_bytes is None or max_bytes <= 0:
        raise Refused('--max-bytes is required and must be positive')
    if max_bytes > HARD_CAP_BYTES:
        raise Refused(f'--max-bytes exceeds hard ceiling {HARD_CAP_BYTES}')
    unknown = [i['url'] for i in items if i.get('size') is None and i.get('status') != 'MISSING']
    if unknown:
        raise Refused(f'size unknown for {len(unknown)} file(s), e.g. {unknown[0]}')
    planned = sum(i['size'] or 0 for i in items if i.get('status') != 'MISSING')
    if planned + already > max_bytes:
        raise Refused(f'planned {planned} + already downloaded {already} bytes exceeds --max-bytes {max_bytes}')
    return planned


def http_head(url):
    """Return Content-Length, or None if the host omits it; 'MISSING' on 404/403."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method='HEAD', headers=UA), timeout=60) as r:
            n = r.headers.get('Content-Length')
            return int(n) if n is not None else None
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):
            return 'MISSING'
        raise


def http_get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r:
        return r.read()


def parse_checksum(text):
    parts = text.strip().split()
    if not parts or len(parts[0]) != 64:
        raise ValueError('unparseable CHECKSUM file')
    return parts[0].lower()


def run(dataset, symbols, start, end, out_dir, max_bytes, root='.', head=http_head, getter=http_get,
        plan_only=False, pause=0.2):
    enforce_cap([], max_bytes, 0)  # refuse a missing/oversized cap before any network call
    out = check_out_dir(out_dir, root)
    items = plan(dataset, symbols, start, end)
    for i in items:
        size = head(i['url'])
        if size == 'MISSING':
            i['status'], i['size'] = 'MISSING', None
        else:
            i['size'] = size
    planned = enforce_cap(items, max_bytes, ledger_bytes(out))
    if plan_only:
        return {'planned_bytes': planned, 'files': items}
    out.mkdir(parents=True, exist_ok=True)
    source = DATASETS[dataset][0]
    results = []
    with open(out / LEDGER, 'a', encoding='utf-8') as ledger:
        for i in items:
            rec = {k: i[k] for k in ('dataset', 'symbol', 'period', 'url')}
            rec['fetched_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
            if i.get('status') == 'MISSING':
                rec.update(status='MISSING', bytes=0)
            else:
                body = getter(i['url'])
                if len(body) != i['size']:
                    rec.update(status='SIZE_MISMATCH', bytes=0)
                else:
                    digest = hashlib.sha256(body).hexdigest()
                    rec.update(sha256=digest, bytes=len(body))
                    expected = None
                    if source == 'binance':
                        try:
                            expected = parse_checksum(getter(i['url'] + '.CHECKSUM').decode())
                        except (urllib.error.HTTPError, ValueError):
                            expected = None
                    if source == 'binance' and expected is None:
                        rec.update(status='CHECKSUM_UNAVAILABLE', bytes=0)
                    elif expected is not None and expected != digest:
                        rec.update(status='CHECKSUM_MISMATCH', expected_sha256=expected, bytes=0)
                    else:
                        rec['status'] = 'VERIFIED' if expected else 'NO_CHECKSUM_PUBLISHED'
                        dest = out / dataset / i['symbol'] / i['url'].rsplit('/', 1)[1]
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(body)
                        rec['path'] = str(dest.relative_to(out))
                time.sleep(pause)
            ledger.write(json.dumps(rec) + '\n')
            results.append(rec)
    return {'planned_bytes': planned, 'files': results}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dataset', required=True, choices=sorted(DATASETS))
    ap.add_argument('--symbols', required=True, nargs='+')
    ap.add_argument('--start', required=True, help='YYYY-MM-DD (monthly datasets use the month)')
    ap.add_argument('--end', required=True)
    ap.add_argument('--out-dir', required=True, type=Path)
    ap.add_argument('--max-bytes', type=int, default=None,
                    help=f'required size cap for planned + already-ledgered bytes (<= {HARD_CAP_BYTES})')
    ap.add_argument('--plan', action='store_true', help='HEAD only: print plan and sizes, download nothing')
    a = ap.parse_args(argv)
    try:
        result = run(a.dataset, a.symbols, a.start, a.end, a.out_dir, a.max_bytes, plan_only=a.plan)
    except Refused as e:
        print(f'REFUSED: {e}', file=sys.stderr)
        return 2
    counts = {}
    for f in result['files']:
        counts[f.get('status', 'PLANNED')] = counts.get(f.get('status', 'PLANNED'), 0) + 1
    print(json.dumps({'planned_bytes': result['planned_bytes'], 'status_counts': counts}))
    bad = {'CHECKSUM_MISMATCH', 'SIZE_MISMATCH', 'CHECKSUM_UNAVAILABLE'}
    return 1 if any(f.get('status') in bad for f in result['files']) else 0


if __name__ == '__main__':
    sys.exit(main())
