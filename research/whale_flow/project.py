"""DEV-031 step 1: project transfer and processing time of candidate subsets from sizes and listing dates only.

Time model from the 3 timed samples (data/dev031/sizing.json): t = A + B * bytes per file, fitted by least
squares. Daily files: one file per coin-day; monthly files: one per coin-month (same trades). Coins are
ranked by total 2024-01..2026-11 bytes (cheapest first); only coins with a full monthly series are eligible.
Writes docs/dev-031-sizing.json."""
import json
import sys

from . import common as cm

BUDGET_MIN = 70.0


def fit(samples):
    xs = [s['bytes'] for s in samples]
    ys = [s['seconds'] for s in samples]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    return my - b * mx, b


def project(sz, coins, months, a, b, days_per_month=30.4):
    by = sum(sz[s][m] for s in coins for m in months)
    n_daily = len(coins) * len(months) * days_per_month
    n_monthly = len(coins) * len(months)
    return dict(n_coins=len(coins), n_months=len(months), transfer_gb=round(by / 1e9, 2),
                daily_files=round(n_daily), minutes_daily_files=round((a * n_daily + b * by) / 60, 1),
                minutes_monthly_files=round((a * n_monthly + b * by) / 60, 1))


def main():
    d = json.loads((cm.DATA / 'sizing.json').read_text())
    sz, lst = d['monthly_sizes'], d['listing']
    allm = list(cm.months('2024-01', '2026-11'))
    a, b = fit(d['samples'])
    full = sorted(s for s in sz if lst[s] and lst[s] <= '2023-11-30'
                  and all((sz[s].get(m) or 0) > 0 for m in allm))
    cost = {s: sum(sz[s][m] for m in allm) for s in full}
    ranked = sorted(full, key=lambda s: (cost[s], s))
    total = sum(v for m in sz.values() for v in m.values() if v and v > 0)
    out = dict(
        free_bytes_at_start=d['free_bytes_at_start'], universe_coins=d['n_coins'],
        universe_bytes_2024_01_2026_11=total, head_requests=sum(len(m) for m in sz.values()),
        head_missing_or_error=sum(1 for m in sz.values() for v in m.values() if v in (None, -1)),
        samples=d['samples'], time_model=dict(seconds_per_file=round(a, 3), seconds_per_mb=round(b * 1e6, 3)),
        coins_with_full_history=len(full), cheapest_order=ranked, projections={})
    for n in (20, 30):
        cs = ranked[:n]
        for label, ms in (('13m_2025-11_2026-11', allm[-13:]), ('35m_2024-01_2026-11', allm)):
            out['projections'][f'{n}coins_{label}'] = project(sz, cs, ms, a, b)
    # largest month count for 20 cheapest coins that fits BUDGET_MIN with daily files
    cs = ranked[:20]
    fit_m = 0
    for k in range(1, len(allm) + 1):
        if project(sz, cs, allm[-k:], a, b)['minutes_daily_files'] <= BUDGET_MIN:
            fit_m = k
    out['max_months_20_cheapest_daily_in_70min'] = fit_m
    out['max_months_note'] = 'includes the 30-day threshold warm-up month, so usable signal months = this - 1'
    (cm.ROOT / 'docs' / 'dev-031-sizing.json').write_text(json.dumps(out, indent=1) + '\n')
    print(json.dumps({k: v for k, v in out.items() if k not in ('samples', 'cheapest_order')}, indent=1))
    print('cheapest 20:', ranked[:20])
    return 0


if __name__ == '__main__':
    sys.exit(main())
