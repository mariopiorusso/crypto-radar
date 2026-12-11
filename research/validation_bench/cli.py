"""Command-line entry point for the validation bench.

    python -m research.validation_bench.cli --events events.csv --prices prices.csv --cutoff 2026-12-09T16:24:31Z \
        [--split split.json --period train|test --prereg plan.json --prereg-sha256 <hex>] [--out report.json]

events.csv columns: signal, asset, ts (ISO-8601 receipt time, naive = UTC), optional direction (+1/-1, long/short),
optional size. prices.csv columns: ts, asset, price (or --prices paths.pkl from load_prices.py).
"""
from __future__ import annotations

import argparse
import csv
import json
import pickle
import sys
from pathlib import Path

from .bench import FrozenSplit, PreregistrationError, PriceSource, SignalEvent, parse_ts, run_bench

_DIR = {'': 1, '1': 1, '+1': 1, 'long': 1, '-1': -1, 'short': -1}


def read_events(path):
    out = []
    with open(path, newline='') as f:
        for row in csv.DictReader(f):
            out.append(SignalEvent(row['signal'], row['asset'], parse_ts(row['ts']),
                                   direction=_DIR[(row.get('direction') or '').strip().lower()],
                                   size=float(row.get('size') or 1.0)))
    return out


def read_prices(path):
    if str(path).endswith('.pkl'):
        with open(path, 'rb') as f:
            return PriceSource(pickle.load(f))  # only use pickles you produced yourself (load_prices.py)
    return PriceSource.from_csv(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description='CryptoRadar validation bench (offline research only)')
    ap.add_argument('--events', required=True)
    ap.add_argument('--prices', required=True)
    ap.add_argument('--cutoff', required=True, help='data cutoff; trades whose 24 h horizon ends later are dropped')
    ap.add_argument('--universe', help='comma-separated control universe (default: every asset in prices)')
    ap.add_argument('--control-start', help='control starts at the first whole hour after this (default: first event)')
    ap.add_argument('--benchmark-asset', default='bitcoin')
    ap.add_argument('--split', help='frozen split JSON {"train_end": ISO, "embargo_hours": 24}')
    ap.add_argument('--period', choices=('all', 'train', 'test'), default='all')
    ap.add_argument('--prereg', help='pre-registration plan JSON (required for test results)')
    ap.add_argument('--prereg-sha256', help='SHA-256 of the pre-registration plan file')
    ap.add_argument('--reps', type=int, default=2000)
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--out')
    a = ap.parse_args(argv)
    try:
        report, _ = run_bench(
            read_events(a.events), read_prices(a.prices), cutoff=parse_ts(a.cutoff),
            universe=a.universe.split(',') if a.universe else None,
            control_start=parse_ts(a.control_start) if a.control_start else None,
            split=FrozenSplit.from_file(a.split) if a.split else None, period=a.period,
            prereg_path=a.prereg, prereg_sha256=a.prereg_sha256, benchmark_asset=a.benchmark_asset,
            reps=a.reps, seed=a.seed, control_summary=True)
    except PreregistrationError as e:
        print(f'REFUSED: {e}', file=sys.stderr)
        return 2
    text = json.dumps(report, indent=1)
    if a.out:
        Path(a.out).write_text(text)
        print(f'wrote {a.out}')
    else:
        print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
