"""DEV-019: check that downloaded public sample files behave as documented.

Reads only files recorded as VERIFIED / NO_CHECKSUM_PUBLISHED in the downloader
ledger (treat contents as untrusted data; run with ``python -I``). Reports
headers, row counts, timestamp units, sampling intervals and taker-side
derivability. Missing intervals are counted as missing, never filled with zero.
"""
import argparse
import csv
import gzip
import io
import json
import sys
import zipfile
from collections import Counter
from pathlib import Path

HEADER_HINTS = ('time', 'id', 'symbol', 'price', 'side', 'qty', 'quantity', 'size', 'rate')


def read_rows(path):
    """Yield CSV rows from a .zip (first member) or .csv.gz file."""
    p = Path(path)
    if p.suffix == '.zip':
        with zipfile.ZipFile(p) as z:
            names = [n for n in z.namelist() if not n.endswith('/')]
            if len(names) != 1:
                raise ValueError(f'{p.name}: expected one member, got {names}')
            with z.open(names[0]) as f:
                yield from csv.reader(io.TextIOWrapper(f, encoding='utf-8', newline=''))
    elif p.name.endswith('.csv.gz'):
        with gzip.open(p, 'rt', encoding='utf-8', newline='') as f:
            yield from csv.reader(f)
    else:
        raise ValueError(f'unsupported file {p.name}')


def split_header(rows):
    rows = iter(rows)
    first = next(rows, None)
    if first is None:
        return None, []
    is_header = any(h in c.lower() for c in first for h in HEADER_HINTS) and not first[0].replace('.', '').isdigit()
    return (first, list(rows)) if is_header else (None, [first] + list(rows))


def ts_unit(value):
    v = int(float(value))
    return 'us' if v > 10 ** 14 else 'ms' if v > 10 ** 11 else 's'


def to_ms(value):
    v = int(float(value))
    return v // 1000 if v > 10 ** 14 else v if v > 10 ** 11 else v * 1000


def interval_counts(ms_values):
    s = sorted(ms_values)
    return Counter((b - a) // 1000 for a, b in zip(s, s[1:]))


def check_metrics(files):
    """Daily metrics files: OI and ratio granularity (seconds between rows)."""
    out = {'files': len(files), 'header': None, 'rows_per_file': Counter(), 'interval_seconds': Counter(),
           'empty_or_null_cells': Counter()}
    for f in files:
        header, rows = split_header(read_rows(f))
        out['header'] = out['header'] or header
        out['rows_per_file'][len(rows)] += 1
        times = []
        for r in rows:
            for i, c in enumerate(r):
                if c.strip() == '':
                    out['empty_or_null_cells'][header[i] if header else i] += 1
            times.append(r[0])
        from datetime import datetime, timezone
        ms = [int(datetime.strptime(t, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc).timestamp() * 1000)
              if '-' in t else to_ms(t) for t in times]
        out['interval_seconds'].update(interval_counts(ms))
    return out


def check_trades(files, side_col, buyer_maker=True, headerless=(None, None)):
    """Trade files: taker side derivable from is_buyer_maker (Binance) or side (Bybit/OKX).

    ``headerless`` gives (qty index, time index) for files without a header row.
    """
    out = {'files': len(files), 'header': None, 'rows': 0, 'side_values': Counter(), 'ts_units': Counter(),
           'taker_buy_qty': 0.0, 'taker_sell_qty': 0.0, 'unknown_side_rows': 0}
    for f in files:
        header, rows = split_header(read_rows(f))
        out['header'] = out['header'] or header
        cols = {c.lower(): i for i, c in enumerate(header or [])}
        si = cols.get(side_col, side_col if isinstance(side_col, int) else None)
        qi = next((cols[c] for c in ('quantity', 'qty', 'size') if c in cols), headerless[0] if not header else None)
        ti = next((cols[c] for c in ('transact_time', 'time', 'timestamp', 'created_time') if c in cols),
                  headerless[1] if not header else None)
        for n, r in enumerate(rows):
            out['rows'] += 1
            side = r[si].strip().lower()
            out['side_values'][side] += 1
            if n < 1000 and ti is not None:
                out['ts_units'][ts_unit(r[ti])] += 1
            qty = float(r[qi]) if qi is not None else 0.0
            if buyer_maker:
                taker = {'true': 'sell', 'false': 'buy'}.get(side)
            else:
                taker = {'buy': 'buy', 'sell': 'sell'}.get(side)
            if taker == 'buy':
                out['taker_buy_qty'] += qty
            elif taker == 'sell':
                out['taker_sell_qty'] += qty
            else:
                out['unknown_side_rows'] += 1
    return out


def check_generic(files):
    out = {'files': len(files), 'header': None, 'rows': 0, 'first_rows': []}
    for f in files:
        header, rows = split_header(read_rows(f))
        out['header'] = out['header'] or header
        out['rows'] += len(rows)
        out['first_rows'] = out['first_rows'] or rows[:2]
    return out


def ledger_files(sample_dir):
    by_ds = {}
    for line in (Path(sample_dir) / 'ledger.jsonl').read_text(encoding='utf-8').splitlines():
        rec = json.loads(line)
        if rec['status'] in ('VERIFIED', 'NO_CHECKSUM_PUBLISHED'):
            by_ds.setdefault((rec['dataset'], rec['symbol']), []).append(Path(sample_dir) / rec['path'])
    return by_ds


def ledger_summary(sample_dir):
    c, total = Counter(), 0
    for line in (Path(sample_dir) / 'ledger.jsonl').read_text(encoding='utf-8').splitlines():
        rec = json.loads(line)
        c[(rec['dataset'], rec['status'])] += 1
        total += rec.get('bytes', 0)
    return {'bytes_kept': total, 'status': {f'{d}:{s}': n for (d, s), n in sorted(c.items())}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--sample', default='data/dev019/sample')
    a = ap.parse_args(argv)
    report = {'ledger': ledger_summary(a.sample), 'checks': {}}
    for (ds, sym), files in sorted(ledger_files(a.sample).items()):
        files = sorted(files)
        if ds == 'um_metrics':
            r = check_metrics(files)
        elif ds in ('um_aggTrades', 'spot_aggTrades', 'um_trades'):
            hdr, _ = split_header(read_rows(files[0]))
            # README column order: aggTrades id|price|qty|first|last|time|is_buyer_maker[|best_match];
            # trades id|price|qty|quoteQty|time|isBuyerMaker[|isBestMatch].
            col = 'is_buyer_maker' if hdr else (5 if ds == 'um_trades' else 6)
            r = check_trades(files, col, buyer_maker=True, headerless=(2, 4 if ds == 'um_trades' else 5))
        elif ds == 'bybit_trading':
            r = check_trades(files, 'side', buyer_maker=False)
        elif ds == 'okx_trades':
            r = check_trades(files, 'side', buyer_maker=False)
        else:
            r = check_generic(files)
        report['checks'][f'{ds}:{sym}'] = r
    json.dump(report, sys.stdout, indent=1, default=lambda o: {str(k): v for k, v in o.items()} if isinstance(o, Counter) else str(o))
    return 0


if __name__ == '__main__':
    sys.exit(main())
