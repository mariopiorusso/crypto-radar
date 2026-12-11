"""CRADAR-SNAPSHOT-002 decision-value analysis (historical simulation, not realised P&L).

Inputs come from load_prices.py: episodes.json and paths.pkl extracted read-only from the
restored 9 Dec 2026 snapshot (cutoff 2026-12-09T16:24:31Z).

Each research episode yields at most one alert per signal: the first time that signal fired in
the episode. Combined alerts fire when the last required component has fired. Entry is the first
recorded market price strictly AFTER the alert time (next scan, ~5 min), so no price the scanner had
not yet seen is used. Every alert is kept, including ones whose coin never moved (false positives).

Usage: python decision_value.py <workdir>   (writes results.json and alerts.csv to <workdir>)
"""
import bisect, csv, json, pickle, random, statistics as st, sys
from datetime import datetime, timezone

W = sys.argv[1]
CUTOFF = datetime.fromisoformat('2026-12-09T16:24:31.108124+00:00').timestamp()
NOV26 = datetime.fromisoformat('2026-11-26T19:47:11.507850+00:00').timestamp()
H = 3600
ENTRY_TOL = 15 * 60      # entry price must be within 15 min after the alert
EXIT_TOL = 30 * 60       # horizon price must be within 30 min after the target time
HOLD = 24 * H
TP, SL = 0.05, -0.05     # take-profit / stop-loss on sampled prices, else exit at 24 h
COSTS = {'low_0.2pct': 0.002, 'base_0.5pct': 0.005, 'stressed_1.0pct': 0.010}  # round trip
BASE = COSTS['base_0.5pct']
STABLE_HINTS = ('usd', 'dai', 'tether', 'stable')

episodes = json.load(open(f'{W}/episodes.json'))
paths = pickle.load(open(f'{W}/paths.pkl', 'rb'))
times = {k: [p[0] for p in v] for k, v in paths.items()}
ts = lambda s: datetime.fromisoformat(s).timestamp() if s else None


def price_after(coin, t, tol):
    i = bisect.bisect_right(times[coin], t)
    if i < len(times[coin]) and times[coin][i] - t <= tol:
        return i
    return None


def trade(coin, t):
    """Simulate one long trade entered at the first observation after t. Returns None if not measurable."""
    if coin not in paths:
        return None
    i = price_after(coin, t, ENTRY_TOL)
    if i is None:
        return None
    t0, p0 = paths[coin][i]
    if t0 + HOLD > CUTOFF:
        return None  # follow-up incomplete at snapshot cutoff
    out = {'entry_ts': t0, 'entry_px': p0}
    for h in (1, 6, 24):
        j = price_after(coin, t0 + h * H - 1e-6, EXIT_TOL)
        out[f'r{h}h'] = paths[coin][j][1] / p0 - 1 if j is not None else None
    if out['r24h'] is None:
        return None
    end = bisect.bisect_right(times[coin], t0 + HOLD)
    window = paths[coin][i + 1:end]
    out['max24h'] = max((p for _, p in window), default=p0) / p0 - 1
    out['min24h'] = min((p for _, p in window), default=p0) / p0 - 1
    out['hit5'] = out['max24h'] >= 0.05
    out['down5'] = out['min24h'] <= -0.05
    exit_r, reason = out['r24h'], 'time'
    for _, p in window:
        r = p / p0 - 1
        if r >= TP:
            exit_r, reason = r, 'tp'
            break
        if r <= SL:
            exit_r, reason = r, 'sl'
            break
    out['tpsl'] = exit_r
    out['exit'] = reason
    return out


# ---- Random-entry control: every universe coin at every whole hour (same rules, same costs) ----
universe = sorted({e['coin_id'] for e in episodes if e['coin_id'] in paths})
start = min(ts(e['started_ts']) for e in episodes)
control = {}  # hour -> list of trades
hour = int(start // H + 1) * H
while hour + HOLD <= CUTOFF:
    rows = [r for r in (trade(c, hour) for c in universe) if r]
    if rows:
        control[hour] = rows
    hour += H
ctrl_all = [r for v in control.values() for r in v]
ctrl_by_hour = {h: dict(hold=st.mean(r['r24h'] for r in v), tpsl=st.mean(r['tpsl'] for r in v),
                        hit=st.mean(r['hit5'] for r in v), down=st.mean(r['down5'] for r in v)) for h, v in control.items()}


def ctrl_for(t):
    h = int(t // H) * H
    for k in (h, h + H, h - H):
        if k in ctrl_by_hour:
            return ctrl_by_hour[k]
    return None


# ---- Alert definitions ----
def first(e, k):
    return ts(e[f'first_{k}_ts'])


def mx(*v):
    return None if any(x is None for x in v) else max(v)


SIGNALS = {
    'market': lambda e: first(e, 'market_anomaly'),
    'news': lambda e: first(e, 'news_event'),
    'v11': lambda e: first(e, 'v11_candidate'),
    'market_or_news': lambda e: min([x for x in (first(e, 'market_anomaly'), first(e, 'news_event')) if x] or [None]) if (first(e, 'market_anomaly') or first(e, 'news_event')) else None,
    'market_and_news': lambda e: mx(first(e, 'market_anomaly'), first(e, 'news_event')),
    'market_and_news_and_v11': lambda e: mx(first(e, 'market_anomaly'), first(e, 'news_event'), first(e, 'v11_candidate')),
    # V1.1 as a filter on market+news, decided at the moment market+news fires (no waiting):
    'mn_with_v11_already': lambda e: (lambda t, v: t if t and v and v <= t else None)(mx(first(e, 'market_anomaly'), first(e, 'news_event')), first(e, 'v11_candidate')),
    'mn_without_v11_yet': lambda e: (lambda t, v: t if t and not (v and v <= t) else None)(mx(first(e, 'market_anomaly'), first(e, 'news_event')), first(e, 'v11_candidate')),
    'market_and_v11': lambda e: mx(first(e, 'market_anomaly'), first(e, 'v11_candidate')),
}

alerts = []
for e in episodes:
    move = ts(e['significant_move_ts'])
    for name, f in SIGNALS.items():
        t = f(e)
        if t is None:
            continue
        r = trade(e['coin_id'], t)
        if r is None:
            continue
        c = ctrl_for(r['entry_ts'])
        alerts.append(dict(signal=name, episode=e['id'], coin=e['coin_id'], alert_ts=t, **r,
                           episode_move=move is not None, early_vs_move=(move is not None and t < move),
                           ctrl_hold=c and c['hold'], ctrl_tpsl=c and c['tpsl'], ctrl_hit=c and c['hit'], ctrl_down=c and c['down'],
                           day=datetime.fromtimestamp(r['entry_ts'], timezone.utc).strftime('%Y-%m-%d')))


def boot_ci(rows, fn, reps=2000, seed=7):
    """95% CI by resampling whole UTC days (alerts on the same day are correlated)."""
    days = {}
    for r in rows:
        days.setdefault(r['day'], []).append(r)
    keys = sorted(days)
    rnd = random.Random(seed)
    vals = []
    for _ in range(reps):
        sample = [x for k in (rnd.choice(keys) for _ in keys) for x in days[k]]
        vals.append(fn(sample))
    vals.sort()
    return [round(vals[int(0.025 * reps)] * 100, 2), round(vals[int(0.975 * reps) - 1] * 100, 2)]


def summarize(rows):
    rows = [r for r in rows if r['ctrl_hold'] is not None]
    n = len(rows)
    if not n:
        return dict(n=0)
    hold_net = [r['r24h'] - BASE for r in rows]
    tpsl_net = [r['tpsl'] - BASE for r in rows]
    edge_tpsl = lambda s: st.mean(r['tpsl'] - r['ctrl_tpsl'] for r in s)
    edge_hold = lambda s: st.mean(r['r24h'] - r['ctrl_hold'] for r in s)
    out = dict(
        alerts=n, days=len({r['day'] for r in rows}), coins=len({r['coin'] for r in rows}),
        episode_move_pct=round(100 * st.mean(r['episode_move'] for r in rows), 1),
        early_vs_move_pct=round(100 * st.mean(r['early_vs_move'] for r in rows), 1),
        hit5_from_entry_pct=round(100 * st.mean(r['hit5'] for r in rows), 1),
        control_hit5_same_hour_pct=round(100 * st.mean(r['ctrl_hit'] for r in rows), 1),
        hit5_lift_vs_control_pts_ci95=boot_ci(rows, lambda s: st.mean(r['hit5'] - r['ctrl_hit'] for r in s)),
        down5_from_entry_pct=round(100 * st.mean(r['down5'] for r in rows), 1),
        control_down5_same_hour_pct=round(100 * st.mean(r['ctrl_down'] for r in rows), 1),
        early_alerts_only_tpsl_net_pct=round(100 * st.mean([r['tpsl'] - BASE for r in rows if r['early_vs_move']] or [0]), 2),
        mean_r1h_pct=round(100 * st.mean(r['r1h'] for r in rows if r['r1h'] is not None), 2),
        mean_r6h_pct=round(100 * st.mean(r['r6h'] for r in rows if r['r6h'] is not None), 2),
        hold24_mean_net_pct=round(100 * st.mean(hold_net), 2),
        hold24_median_net_pct=round(100 * st.median(hold_net), 2),
        hold24_win_pct=round(100 * st.mean(x > 0 for x in hold_net), 1),
        tpsl_mean_net_pct=round(100 * st.mean(tpsl_net), 2),
        tpsl_win_pct=round(100 * st.mean(x > 0 for x in tpsl_net), 1),
        tpsl_exits={k: sum(r['exit'] == k for r in rows) for k in ('tp', 'sl', 'time')},
        worst_24h_drawdown_pct=round(100 * min(r['min24h'] for r in rows), 1),
        edge_vs_random_tpsl_pct=round(100 * edge_tpsl(rows), 2),
        edge_vs_random_tpsl_ci95=boot_ci(rows, edge_tpsl),
        edge_vs_random_hold_pct=round(100 * edge_hold(rows), 2),
        edge_vs_random_hold_ci95=boot_ci(rows, edge_hold),
        tpsl_net_by_cost={k: round(100 * st.mean(r['tpsl'] - c for r in rows), 2) for k, c in COSTS.items()},
        alerts_per_day=round(n / max(1, len({r['day'] for r in rows})), 2),
    )
    return out


results = dict(
    snapshot='CRADAR-SNAPSHOT-002', cutoff='2026-12-09T16:24:31Z',
    rules=dict(entry='first price after alert (<=15 min)', exit='+5% TP / -5% SL on sampled prices, else 24 h',
               base_round_trip_cost=BASE, cost_scenarios=COSTS, control='every universe coin entered at every whole hour, same rules',
               ci='95% day-block bootstrap, 2000 reps'),
    control=dict(trades=len(ctrl_all), hit5_pct=round(100 * st.mean(r['hit5'] for r in ctrl_all), 1),
                 down5_pct=round(100 * st.mean(r['down5'] for r in ctrl_all), 1),
                 hold24_mean_gross_pct=round(100 * st.mean(r['r24h'] for r in ctrl_all), 2),
                 tpsl_mean_gross_pct=round(100 * st.mean(r['tpsl'] for r in ctrl_all), 2),
                 tpsl_mean_net_pct=round(100 * (st.mean(r['tpsl'] for r in ctrl_all) - BASE), 2)),
    signals={s: summarize([a for a in alerts if a['signal'] == s]) for s in SIGNALS},
    signals_after_nov26={s: summarize([a for a in alerts if a['signal'] == s and a['entry_ts'] > NOV26]) for s in SIGNALS},
)
json.dump(results, open(f'{W}/results.json', 'w'), indent=1)
with open(f'{W}/alerts.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(alerts[0].keys()))
    w.writeheader()
    w.writerows(alerts)
print(json.dumps(results, indent=1))
