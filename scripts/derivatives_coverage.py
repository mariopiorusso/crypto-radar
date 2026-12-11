"""DEV-019: map CryptoRadar canonical coin IDs to public-history venue symbols.

Offline research only. ``fetch`` caches public, unauthenticated listings under
``data/dev019/`` (CoinGecko ticker crosswalks with ``coin_id``, the
data.binance.vision S3 listing and the public.bybit.com directory listing).
``build`` is a pure transformation of those caches into the coverage CSV.

Mapping is by canonical CoinGecko ``coin_id`` taken from the venue ticker
crosswalk, never by ticker text alone. A ticker that exists on a venue but is
attributed to a different coin_id is reported as a collision, not a match.
Missing files inside a window are reported as missing days (unknown), never zero.
"""
import argparse
import csv
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path

UA = {'User-Agent': 'offline-research-client', 'Accept': 'application/json'}
CG = 'https://api.coingecko.com/api/v3'
S3 = 'https://s3-ap-northeast-1.amazonaws.com/data.binance.vision'
S3_NS = '{http://s3.amazonaws.com/doc/2006-03-01/}'
QUOTE_PREFERENCE = ('USDT', 'USDC', 'FDUSD', 'USD')
SPOT_VENUES = {'binance_spot': 'binance', 'bybit_spot': 'bybit_spot', 'okx_spot': 'okex'}
PERP_VENUES = {'binance_um': 'binance_futures', 'bybit_linear': 'bybit', 'okx_swap': 'okex_swap'}
BINANCE_DATASETS = {
    'um_metrics': 'data/futures/um/daily/metrics/',
    'um_fundingRate': 'data/futures/um/monthly/fundingRate/',
    'um_aggTrades': 'data/futures/um/daily/aggTrades/',
    'spot_aggTrades': 'data/spot/daily/aggTrades/',
}


# ---------------------------------------------------------------- pure logic

def pick_quote(tickers):
    """Choose one ticker per coin, preferring USDT, then USDC, FDUSD, USD."""
    def rank(t):
        q = (t.get('target') or '').upper()
        return (QUOTE_PREFERENCE.index(q) if q in QUOTE_PREFERENCE else len(QUOTE_PREFERENCE), t.get('symbol', ''))
    return sorted(tickers, key=rank)[0] if tickers else None


def venue_symbol(venue, ticker):
    """Venue-native symbol for a CoinGecko ticker."""
    if venue in PERP_VENUES:
        sym = ticker.get('symbol') or ''
        if venue == 'okx_swap' and not sym.endswith('-SWAP'):
            sym = f"{ticker['base']}-{ticker['target']}-SWAP"
        return sym
    base, target = ticker['base'].upper(), ticker['target'].upper()
    return f'{base}-{target}' if venue == 'okx_spot' else f'{base}{target}'


def normalize_base(base):
    """Strip contract-size multipliers (1000PEPE, 1000000MOG, 1MBABYDOGE, SHIB1000) for collision checks only."""
    b = (base or '').upper()
    b = re.sub(r'^(?:1M|10+)(?=[A-Z])', '', b)
    return re.sub(r'(?<=[A-Z])10+$', '', b)


def is_perpetual(ticker):
    return (ticker.get('contract_type') or 'perpetual') == 'perpetual' and not ticker.get('expired_at')


def map_coin(coin_id, symbol, venue, tickers):
    """Return (status, venue_symbol, note) for one coin on one venue.

    MAPPED: crosswalk gives exactly one base for this coin_id.
    AMBIGUOUS: several distinct bases (e.g. multiplier contracts), or the ticker
    text is also attributed to another coin_id on this venue.
    No crosswalk ticker for this coin_id but the same ticker attributed to
    another (or no) coin_id is AMBIGUOUS with an empty symbol: a ticker-only
    match would be unverified. Otherwise MISSING.
    """
    mine = [t for t in tickers if t.get('coin_id') == coin_id and (venue not in PERP_VENUES or is_perpetual(t))]
    others = [t for t in tickers if normalize_base(t.get('base')) == symbol.upper() and t.get('coin_id') != coin_id
              and (venue not in PERP_VENUES or is_perpetual(t))]
    same_ticker_other = sorted({t.get('coin_id') or '?' for t in others})
    if not mine:
        if same_ticker_other:
            cands = sorted({venue_symbol(venue, t) for t in others})
            return 'AMBIGUOUS', '', (f"no ticker for this coin_id; ticker {symbol.upper()} candidates {'|'.join(cands)} "
                                     f"attributed to {','.join(same_ticker_other)} ('?' = unattributed)")
        return 'MISSING', '', ''
    bases = sorted({(t.get('base') or '').upper() for t in mine})
    chosen = pick_quote(mine)
    sym = venue_symbol(venue, chosen)
    notes = []
    if len(bases) > 1:
        notes.append('multiple bases ' + '|'.join(bases))
    if same_ticker_other:
        notes.append('ticker also used by ' + ','.join(same_ticker_other))
    if chosen['base'].upper() != symbol.upper():
        notes.append(f"venue base {chosen['base'].upper()} differs from snapshot symbol {symbol.upper()}")
    status = 'AMBIGUOUS' if (len(bases) > 1 or same_ticker_other) else 'MAPPED'
    return status, sym, '; '.join(notes)


def file_dates(keys, symbol):
    """Dates encoded in Binance file names: daily YYYY-MM-DD or monthly YYYY-MM."""
    out = []
    for k in keys:
        if k.endswith('.CHECKSUM'):
            continue
        m = re.search(re.escape(symbol) + r'-[A-Za-z]+-(\d{4}-\d{2}(?:-\d{2})?)\.zip$', k)
        if m:
            out.append(m.group(1))
    return sorted(out)


def missing_days(dates, start, end):
    """Calendar days in [start, end] with no daily file (unknown, not zero)."""
    have = set(dates)
    d, n = date.fromisoformat(start), 0
    while d <= date.fromisoformat(end):
        n += d.isoformat() not in have
        d += timedelta(days=1)
    return n


def classify_row(row):
    """Overall coverage label for the needed derivatives inputs on Binance USD-M."""
    if row['binance_um_status'] == 'MAPPED' and row.get('um_metrics_first'):
        return 'BINANCE_UM_HISTORY'
    if row['binance_um_status'] == 'AMBIGUOUS':
        return 'AMBIGUOUS'
    if any(row[f'{v}_status'] == 'MAPPED' for v in ('bybit_linear', 'okx_swap')):
        return 'ALT_VENUE_PERP_ONLY'
    if any(row[f'{v}_status'] == 'MAPPED' for v in SPOT_VENUES):
        return 'SPOT_ONLY'
    return 'NO_VENUE'


def build_rows(universe, crosswalk, binance_index, bybit, window, binance_dirs=None):
    """``binance_dirs``: symbol folders in data/futures/um/daily/metrics/ (any listing date)."""
    binance_dirs = set(binance_dirs or ())
    rows = []
    for u in universe:
        cid, sym = u['coin_id'], u['symbol']
        row = {'coin_id': cid, 'snapshot_symbol': sym.upper(), 'name': u['name'],
               'in_last_scan': u['in_last_scan'], 'stablecoin': u.get('stablecoin', ''),
               'first_ts': u['first_ts'], 'last_ts': u['last_ts']}
        for venue in list(SPOT_VENUES) + list(PERP_VENUES):
            status, vsym, note = map_coin(cid, sym, venue, crosswalk.get(venue, []))
            row[f'{venue}_status'], row[f'{venue}_symbol'], row[f'{venue}_note'] = status, vsym, note
        um = row['binance_um_symbol']
        for ds in ('um_metrics', 'um_fundingRate', 'um_aggTrades'):
            dates = binance_index.get(ds, {}).get(um, []) if um else []
            row[f'{ds}_first'] = dates[0] if dates else ''
            row[f'{ds}_last'] = dates[-1] if dates else ''
        mdates = binance_index.get('um_metrics', {}).get(um, []) if um else []
        row['um_metrics_missing_days_in_window'] = missing_days(mdates, *window) if mdates else ''
        sp = row['binance_spot_symbol']
        sdates = binance_index.get('spot_aggTrades', {}).get(sp, []) if sp else []
        row['spot_aggTrades_first'] = sdates[0] if sdates else ''
        row['spot_aggTrades_last'] = sdates[-1] if sdates else ''
        # Ticker-only hint for coins the current crosswalk lacks (e.g. delisted contracts). Unverified identity.
        tick = f"{sym.upper()}USDT"
        row['binance_um_ticker_only_folder'] = tick if (not um and tick in binance_dirs) else ''
        row['bybit_trading_file_dir'] =int(bool(row['bybit_linear_symbol']) and row['bybit_linear_symbol'] in bybit.get('trading', []))
        row['coverage_class'] = classify_row(row)
        rows.append(row)
    return rows


def summarize(rows, subset=None):
    rows = [r for r in rows if subset is None or subset(r)]
    out = {'coins': len(rows)}
    for venue in list(SPOT_VENUES) + list(PERP_VENUES):
        for s in ('MAPPED', 'AMBIGUOUS', 'MISSING'):
            out[f'{venue}_{s}'] = sum(r[f'{venue}_status'] == s for r in rows)
    for c in ('BINANCE_UM_HISTORY', 'AMBIGUOUS', 'ALT_VENUE_PERP_ONLY', 'SPOT_ONLY', 'NO_VENUE'):
        out[f'class_{c}'] = sum(r['coverage_class'] == c for r in rows)
    return out


# ---------------------------------------------------------------- network (fetch only)

def get(url, tries=6):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if (e.code != 429 and e.code < 500) or i == tries - 1:
                raise
            time.sleep(30 * (i + 1))
    raise RuntimeError(url)


def s3_list(prefix):
    marker, prefixes, keys = '', [], []
    while True:
        q = urllib.parse.urlencode({'delimiter': '/', 'prefix': prefix, 'marker': marker})
        root = ET.fromstring(get(f'{S3}?{q}'))
        prefixes += [p.find(S3_NS + 'Prefix').text for p in root.iter(S3_NS + 'CommonPrefixes')]
        keys += [c.find(S3_NS + 'Key').text for c in root.iter(S3_NS + 'Contents')]
        if root.find(S3_NS + 'IsTruncated').text != 'true':
            return prefixes, keys
        nm = root.find(S3_NS + 'NextMarker')
        marker = nm.text if nm is not None else (keys[-1] if keys else prefixes[-1])


def fetch(universe, cache):
    cache.mkdir(parents=True, exist_ok=True)
    ids = [u['coin_id'] for u in universe]
    cw_path = cache / 'coingecko_crosswalk.json'
    crosswalk = json.loads(cw_path.read_text()) if cw_path.exists() else {}
    for venue, ex in SPOT_VENUES.items():
        if venue in crosswalk:
            continue
        tickers = []
        for i in range(0, len(ids), 10):
            page = 1
            while True:
                q = urllib.parse.urlencode({'coin_ids': ','.join(ids[i:i + 10]), 'page': page})
                got = json.loads(get(f'{CG}/exchanges/{ex}/tickers?{q}')).get('tickers', [])
                tickers += got
                time.sleep(4)
                if len(got) < 100:
                    break
                page += 1
        crosswalk[venue] = [{k: t.get(k) for k in ('base', 'target', 'coin_id', 'target_coin_id', 'is_stale', 'is_anomaly')} for t in tickers]
        cw_path.write_text(json.dumps(crosswalk))
    for venue, ex in PERP_VENUES.items():
        if venue in crosswalk:
            continue
        d = json.loads(get(f'{CG}/derivatives/exchanges/{ex}?include_tickers=unexpired'))
        crosswalk[venue] = [{k: t.get(k) for k in ('symbol', 'base', 'target', 'coin_id', 'contract_type', 'expired_at')} for t in d.get('tickers', [])]
        cw_path.write_text(json.dumps(crosswalk))
        time.sleep(4)
    # Binance per-symbol file dates for mapped symbols only.
    idx_path = cache / 'binance_index.json'
    index = json.loads(idx_path.read_text()) if idx_path.exists() else {}
    wanted = {'um': set(), 'spot': set()}
    for u in universe:
        for venue, key in (('binance_um', 'um'), ('binance_spot', 'spot')):
            _, sym, _ = map_coin(u['coin_id'], u['symbol'], venue, crosswalk.get(venue, []))
            if sym:
                wanted[key].add(sym)
    for ds, prefix in BINANCE_DATASETS.items():
        index.setdefault(ds, {})
        for sym in sorted(wanted['spot' if ds.startswith('spot') else 'um']):
            if sym in index[ds]:
                continue
            _, keys = s3_list(f'{prefix}{sym}/')
            index[ds][sym] = file_dates(keys, sym)
            idx_path.write_text(json.dumps(index))
    by_path = cache / 'bybit_symbols.json'
    if not by_path.exists():
        html = {p: get(f'https://public.bybit.com/{p}/').decode() for p in ('trading', 'spot')}
        by_path.write_text(json.dumps({p: [h.rstrip('/') for h in re.findall(r'href="([^"?/][^"]*)"', v)] for p, v in html.items()}))
    meta = cache / 'fetch_meta.json'
    meta.write_text(json.dumps({'fetched_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}))


def load_universe(path, stable_ids=()):
    rows = list(csv.DictReader(open(path, encoding='utf-8')))
    for r in rows:
        r['stablecoin'] = int(r['coin_id'] in stable_ids)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('command', choices=('fetch', 'build'))
    ap.add_argument('--universe', required=True, type=Path)
    ap.add_argument('--cache', default=Path('data/dev019'), type=Path)
    ap.add_argument('--out', default=Path('docs/dev-019-universe-coverage.csv'), type=Path)
    ap.add_argument('--window', nargs=2, default=('2026-09-15', '2026-12-09'), metavar=('START', 'END'))
    a = ap.parse_args(argv)
    try:
        from crypto_radar.filters import DEFAULT_STABLECOINS as stables
    except Exception:  # noqa: BLE001 - optional enrichment only
        stables = ()
    universe = load_universe(a.universe, set(stables))
    if a.command == 'fetch':
        fetch(universe, a.cache)
        return 0
    crosswalk = json.loads((a.cache / 'coingecko_crosswalk.json').read_text())
    index = json.loads((a.cache / 'binance_index.json').read_text())
    bybit = json.loads((a.cache / 'bybit_symbols.json').read_text())
    dirs_path = a.cache / 'binance_symbols.json'
    dirs = json.loads(dirs_path.read_text()).get('data/futures/um/daily/metrics/', []) if dirs_path.exists() else []
    rows = build_rows(universe, crosswalk, index, bybit, tuple(a.window), dirs)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(json.dumps({'all': summarize(rows),
                      'last_scan': summarize(rows, lambda r: str(r['in_last_scan']) == '1'),
                      'last_scan_non_stable': summarize(rows, lambda r: str(r['in_last_scan']) == '1' and not r['stablecoin'])}, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
