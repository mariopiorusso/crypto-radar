"""DEV-028 health check for the flow collector output (read-only).

For the last 7 days (or since the first collected hour, if later) it prints per-coin hourly coverage, the missing
hours, disk used and growth per week. An hour counts as covered for a coin when its row exists and the collector
was connected for at least 90% of the hour (seconds_connected >= 3240).

Exit code 0 = healthy; 1 = some coin below 95% coverage or growth above 50 MB/week; 2 = no data.

    python scripts/dev028_health.py [--out C:/crypto-radar-data/dev028] [--days 7] [--json]
"""
import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dev028_flow_collector import DEFAULT_OUT, HOUR, UNIVERSE, iso, load_symbols, parse_iso  # noqa: E402

COVERED_MIN_SECONDS = 3240
MIN_COVERAGE = 0.95
MAX_GROWTH_MB_WEEK = 50.0
MB = 1024 ** 2


def day_of(path):
    return parse_iso(path.stem.split('_', 1)[1] + 'T00:00:00Z')


def ranges(hours):
    """Compress sorted hour timestamps into 'start..end' strings."""
    out, start, prev = [], None, None
    for h in hours:
        if start is None:
            start = prev = h
        elif h == prev + HOUR:
            prev = h
        else:
            out.append((start, prev))
            start = prev = h
    if start is not None:
        out.append((start, prev))
    return [iso(a) if a == b else '%s..%s' % (iso(a), iso(b)) for a, b in out]


def evaluate(out, now=None, days=7, symbols=None):
    """symbols: the frozen universe; a coin with no row at all in the window counts as 0% covered."""
    out = Path(out)
    now = time.time() if now is None else now
    end = int(now // HOUR) * HOUR             # first hour not yet complete
    flow_files = sorted(out.glob('flow_*.csv'))
    if not flow_files:
        return dict(status='NO_DATA', out=str(out))
    seen = {}
    first = None
    for p in flow_files:
        if day_of(p) + 86400 <= end - days * 86400:
            continue
        with open(p, encoding='utf-8', newline='') as f:
            for r in csv.DictReader(f):
                h = parse_iso(r['hour_utc'])
                first = h if first is None else min(first, h)
                if float(r['seconds_connected']) >= COVERED_MIN_SECONDS:
                    seen.setdefault(r['symbol'], set()).add(h)
                else:
                    seen.setdefault(r['symbol'], set())
    with open(flow_files[0], encoding='utf-8', newline='') as f:
        all_first = min((parse_iso(r['hour_utc']) for r in csv.DictReader(f)), default=end)
    start = max(end - days * 86400, all_first)
    hours = list(range(start, end, HOUR))
    universe = sorted(set(symbols or ()) | set(seen))
    for s in universe:
        seen.setdefault(s, set())
    coins = {}
    for s in universe:
        miss = [h for h in hours if h not in seen[s]]
        coins[s] = dict(coverage=round(1 - len(miss) / len(hours), 4) if hours else None,
                        missing_hours=len(miss), missing=ranges(miss))
    # disk: everything under the output folder; growth: data files dated inside the window, per 7 days
    used = sum(f.stat().st_size for f in out.rglob('*') if f.is_file())
    win_bytes = sum(p.stat().st_size for pat in ('flow_*.csv', 'hours_*.csv') for p in out.glob(pat)
                    if day_of(p) + 86400 > start and day_of(p) < end)
    gaps = out / 'gaps.csv'
    win_bytes += gaps.stat().st_size if gaps.exists() else 0
    span_h = max(len(hours), 1)
    growth = win_bytes / MB / span_h * 168
    covs = [c['coverage'] for c in coins.values() if c['coverage'] is not None]
    fails = []
    low = [s for s, c in coins.items() if c['coverage'] is not None and c['coverage'] < MIN_COVERAGE]
    if low:
        fails.append('coverage < 95%% for %d coins' % len(low))
    if growth > MAX_GROWTH_MB_WEEK:
        fails.append('growth %.1f MB/week > 50' % growth)
    if not hours:
        fails.append('no complete hour in window')
    return dict(status='FAIL' if fails else 'OK', reasons=fails, out=str(out), window_start=iso(start),
                window_end=iso(end), hours_in_window=len(hours), coins=len(coins),
                min_coverage=min(covs) if covs else None,
                mean_coverage=round(sum(covs) / len(covs), 4) if covs else None,
                disk_used_mb=round(used / MB, 2), growth_mb_per_week=round(growth, 2),
                extrapolated=len(hours) < days * 24, per_coin=coins)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', default=os.environ.get('DEV028_OUT', DEFAULT_OUT))
    ap.add_argument('--days', type=int, default=7)
    ap.add_argument('--universe', default=str(UNIVERSE))
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    r = evaluate(a.out, days=a.days, symbols=load_symbols(a.universe))
    if a.json:
        print(json.dumps(r, indent=1))
    elif r['status'] == 'NO_DATA':
        print('NO DATA in', r['out'])
    else:
        print('DEV-028 collector health: %s %s' % (r['status'], '; '.join(r['reasons'])))
        print('window %s .. %s (%d complete hours%s)' % (r['window_start'], r['window_end'], r['hours_in_window'],
                                                          ', shorter than %d days' % a.days if r['extrapolated'] else ''))
        print('coins %d, coverage min %s mean %s' % (r['coins'], r['min_coverage'], r['mean_coverage']))
        print('disk used %.2f MB, growth %.2f MB/week%s' % (r['disk_used_mb'], r['growth_mb_per_week'],
                                                         ' (extrapolated)' if r['extrapolated'] else ''))
        print('%-16s %8s %8s  missing' % ('symbol', 'coverage', 'missing'))
        for s, c in r['per_coin'].items():
            print('%-16s %8s %8d  %s' % (s, c['coverage'], c['missing_hours'], ', '.join(c['missing'][:6])
                                         + (' ...' if len(c['missing']) > 6 else '')))
    return {'OK': 0, 'FAIL': 1}.get(r['status'], 2)


if __name__ == '__main__':
    sys.exit(main())
