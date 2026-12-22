"""Shared constants and helpers for DEV-031: URLs, universe, disk guard, HTTP session."""
import csv
import shutil
from datetime import date, timedelta
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'data' / 'dev031'
PLAN = ROOT / 'docs' / 'prereg' / 'dev-031-plan.json'
PLAN_SHA = ROOT / 'docs' / 'prereg' / 'dev-031-plan.sha256'
UNIVERSE_CSV = ROOT / 'docs' / 'dev-019-universe-coverage.csv'

BASE = 'https://data.binance.vision/data/futures/um'
UA = {'User-Agent': 'research-client/1.0'}

MIN_FREE_BYTES = 25 * 10 ** 9        # stop below 25 GB free on the data drive
MAX_TRANSFER_BYTES = 40 * 10 ** 9    # total transfer cap
MAX_KEPT_BYTES = 10 ** 9             # kept data cap
EXCLUDED = {'BTCUSDT', 'ETHUSDT'}


def session():
    s = requests.Session()
    s.headers.update(UA)
    return s


def daily_url(sym, d):
    return f'{BASE}/daily/aggTrades/{sym}/{sym}-aggTrades-{d.isoformat()}.zip'


def monthly_url(sym, ym):
    return f'{BASE}/monthly/aggTrades/{sym}/{sym}-aggTrades-{ym}.zip'


def free_bytes(path=None):
    p = Path(path or DATA)
    p.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(p).free


def dir_bytes(path):
    p = Path(path)
    return sum(f.stat().st_size for f in p.rglob('*') if f.is_file()) if p.exists() else 0


def universe():
    """DEV-021 universe: binance_um MAPPED, not stablecoin, USDT perps, minus BTC and ETH.
    Returns [(symbol, aggTrades_first_date)] sorted by symbol."""
    out = []
    with open(UNIVERSE_CSV, newline='', encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            sym = r['binance_um_symbol']
            if r['binance_um_status'] != 'MAPPED' or r['stablecoin'] == '1' or not sym.endswith('USDT'):
                continue
            if sym in EXCLUDED:
                continue
            first = r['um_aggTrades_first']
            out.append((sym, date.fromisoformat(first) if first else None))
    return sorted(out)


def days(first, last):
    d = first
    while d <= last:
        yield d
        d += timedelta(days=1)


def months(first_ym, last_ym):
    y, m = map(int, first_ym.split('-'))
    ly, lm = map(int, last_ym.split('-'))
    while (y, m) <= (ly, lm):
        yield f'{y:04d}-{m:02d}'
        m += 1
        if m == 13:
            y, m = y + 1, 1
