"""Reproduce the CRADAR-SNAPSHOT-002 decision-value results with the validation bench.

Usage (workdir = output of research/cradar_snapshot_002/load_prices.py: episodes.json + paths.pkl):

    python -m research.validation_bench.snapshot002 C:/cradar-snap002/work [--out bench_results.json]

Exits non-zero unless the bench output equals research/cradar_snapshot_002/results.json exactly.
Read-only: never writes into the workdir unless --out points there. No downloads.
"""
from __future__ import annotations

import argparse
import json
import pickle
import statistics as st
import sys
from datetime import datetime
from pathlib import Path

from .bench import STUDY_RULES, PriceSource, RandomControl, SignalEvent, ci_pct, simulate_events

STUDY_DIR = Path(__file__).resolve().parents[1] / 'cradar_snapshot_002'
COMMITTED_RESULTS = STUDY_DIR / 'results.json'
CUTOFF = datetime.fromisoformat('2026-12-09T16:24:31.108124+00:00').timestamp()
NOV26 = datetime.fromisoformat('2026-11-26T19:47:11.507850+00:00').timestamp()


def _ts(s):
    return datetime.fromisoformat(s).timestamp() if s else None


def _first(e, k):
    return _ts(e[f'first_{k}_ts'])


def _mx(*v):
    return None if any(x is None for x in v) else max(v)


# Signal definitions copied verbatim from decision_value.py (frozen).
SIGNALS = {
    'market': lambda e: _first(e, 'market_anomaly'),
    'news': lambda e: _first(e, 'news_event'),
    'v11': lambda e: _first(e, 'v11_candidate'),
    'market_or_news': lambda e: min([x for x in (_first(e, 'market_anomaly'), _first(e, 'news_event')) if x] or [None]) if (_first(e, 'market_anomaly') or _first(e, 'news_event')) else None,
    'market_and_news': lambda e: _mx(_first(e, 'market_anomaly'), _first(e, 'news_event')),
    'market_and_news_and_v11': lambda e: _mx(_first(e, 'market_anomaly'), _first(e, 'news_event'), _first(e, 'v11_candidate')),
    'mn_with_v11_already': lambda e: (lambda t, v: t if t and v and v <= t else None)(_mx(_first(e, 'market_anomaly'), _first(e, 'news_event')), _first(e, 'v11_candidate')),
    'mn_without_v11_yet': lambda e: (lambda t, v: t if t and not (v and v <= t) else None)(_mx(_first(e, 'market_anomaly'), _first(e, 'news_event')), _first(e, 'v11_candidate')),
    'market_and_v11': lambda e: _mx(_first(e, 'market_anomaly'), _first(e, 'v11_candidate')),
}

TABLE_LABELS = {
    'market': 'Market anomaly', 'news': 'News', 'v11': 'V1.1 candidate', 'market_or_news': 'Market or news',
    'market_and_news': 'Market and news', 'market_and_news_and_v11': 'Market + news + V1.1',
    'mn_with_v11_already': 'M+N, V1.1 already fired', 'mn_without_v11_yet': 'M+N, V1.1 not yet fired',
}


def episode_events(episodes):
    """One long event per (episode, signal): the first time that signal fired in the episode."""
    out = []
    for e in episodes:
        move = _ts(e['significant_move_ts'])
        for name, f in SIGNALS.items():
            t = f(e)
            if t is None:
                continue
            out.append(SignalEvent(name, e['coin_id'], t, meta=dict(
                episode=e['id'], episode_move=move is not None, early_vs_move=(move is not None and t < move))))
    return out


def study_summary(rows, rules=STUDY_RULES):
    """Same fields and arithmetic as decision_value.summarize()."""
    rows = [r for r in rows if r['ctrl_hold'] is not None]
    n = len(rows)
    if not n:
        return dict(n=0)
    base = rules.base_cost
    hold_net = [r['hold'] - base for r in rows]
    tpsl_net = [r['tpsl'] - base for r in rows]
    edge_tpsl = lambda s: st.mean(r['tpsl'] - r['ctrl_tpsl'] for r in s)
    edge_hold = lambda s: st.mean(r['hold'] - r['ctrl_hold'] for r in s)
    return dict(
        alerts=n, days=len({r['day'] for r in rows}), coins=len({r['asset'] for r in rows}),
        episode_move_pct=round(100 * st.mean(r['meta']['episode_move'] for r in rows), 1),
        early_vs_move_pct=round(100 * st.mean(r['meta']['early_vs_move'] for r in rows), 1),
        hit5_from_entry_pct=round(100 * st.mean(r['hit5'] for r in rows), 1),
        control_hit5_same_hour_pct=round(100 * st.mean(r['ctrl_hit'] for r in rows), 1),
        hit5_lift_vs_control_pts_ci95=ci_pct(rows, lambda s: st.mean(r['hit5'] - r['ctrl_hit'] for r in s)),
        down5_from_entry_pct=round(100 * st.mean(r['down5'] for r in rows), 1),
        control_down5_same_hour_pct=round(100 * st.mean(r['ctrl_down'] for r in rows), 1),
        early_alerts_only_tpsl_net_pct=round(100 * st.mean([r['tpsl'] - base for r in rows if r['meta']['early_vs_move']] or [0]), 2),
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
        edge_vs_random_tpsl_ci95=ci_pct(rows, edge_tpsl),
        edge_vs_random_hold_pct=round(100 * edge_hold(rows), 2),
        edge_vs_random_hold_ci95=ci_pct(rows, edge_hold),
        tpsl_net_by_cost={k: round(100 * st.mean(r['tpsl'] - c for r in rows), 2) for k, c in rules.costs.items()},
        alerts_per_day=round(n / max(1, len({r['day'] for r in rows})), 2),
    )


def reproduce(episodes, paths, rules=STUDY_RULES):
    """Return results in the exact results.json format of the study."""
    prices = PriceSource(paths)
    universe = sorted({e['coin_id'] for e in episodes if e['coin_id'] in prices})
    start = min(_ts(e['started_ts']) for e in episodes)
    control = RandomControl(prices, universe, start, CUTOFF, rules)
    rows, _ = simulate_events(episode_events(episodes), prices, control, rules, CUTOFF)
    by = lambda s, extra=lambda r: True: [r for r in rows if r['signal'] == s and extra(r)]
    return dict(
        snapshot='CRADAR-SNAPSHOT-002', cutoff='2026-12-09T16:24:31Z',
        rules=dict(entry='first price after alert (<=15 min)', exit='+5% TP / -5% SL on sampled prices, else 24 h',
                   base_round_trip_cost=rules.base_cost, cost_scenarios=dict(rules.costs),
                   control='every universe coin entered at every whole hour, same rules',
                   ci='95% day-block bootstrap, 2000 reps'),
        control=control.summary(),
        signals={s: study_summary(by(s)) for s in SIGNALS},
        signals_after_nov26={s: study_summary(by(s, lambda r: r['entry_ts'] > NOV26)) for s in SIGNALS},
    )


def _sign(x, dp=2):
    return f"{'−' if x < 0 else '+'}{abs(x):.{dp}f}"


def render_table(results):
    """Markdown results table in the format of research/cradar_snapshot_002/README.md."""
    lines = ['| Signal | Alerts | +5% within 24 h | Same-hour random coin | −5% within 24 h | Random −5% | '
             'Net per trade (TP/SL, 0.5% cost) | Edge vs random (95% CI) |',
             '|---|---:|---:|---:|---:|---:|---:|---:|']
    for key, label in TABLE_LABELS.items():
        s = results['signals'][key]
        lo, hi = s['edge_vs_random_tpsl_ci95']
        lines.append(f"| {label} | {s['alerts']:,} | {s['hit5_from_entry_pct']:.1f}% | {s['control_hit5_same_hour_pct']:.1f}% | "
                     f"{s['down5_from_entry_pct']:.1f}% | {s['control_down5_same_hour_pct']:.1f}% | {_sign(s['tpsl_mean_net_pct'])}% | "
                     f"{_sign(s['edge_vs_random_tpsl_pct'])}% ({_sign(lo)}, {_sign(hi)}) |")
    c = results['control']
    lines.append(f"| Random coin-hour control | {c['trades']:,} | {c['hit5_pct']:.1f}% | — | {c['down5_pct']:.1f}% | — | "
                 f"{_sign(c['tpsl_mean_net_pct'])}% | — |")
    return '\n'.join(lines)


def load_workdir(workdir):
    w = Path(workdir)
    episodes = json.loads((w / 'episodes.json').read_text())
    with open(w / 'paths.pkl', 'rb') as f:
        paths = pickle.load(f)  # trusted: produced locally by load_prices.py from the verified snapshot
    return episodes, paths


def diff(a, b, path=''):
    """List of paths where two JSON-like values differ."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = [f'{path}/{k}: missing on one side' for k in sorted(set(a) ^ set(b))]
        for k in sorted(set(a) & set(b)):
            out += diff(a[k], b[k], f'{path}/{k}')
        return out
    return [] if a == b else [f'{path}: {a!r} != {b!r}']


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('workdir', help='directory with episodes.json and paths.pkl (from load_prices.py)')
    ap.add_argument('--expected', default=str(COMMITTED_RESULTS), help='results.json to compare against')
    ap.add_argument('--out', help='optional path to write the bench results.json')
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')  # table uses U+2212 minus signs
    got =json.loads(json.dumps(reproduce(*load_workdir(a.workdir))))
    if a.out:
        Path(a.out).write_text(json.dumps(got, indent=1))
    print(render_table(got))
    d = diff(got, json.loads(Path(a.expected).read_text()))
    print('\nREPRODUCED EXACTLY' if not d else '\nMISMATCH:\n' + '\n'.join(d[:50]))
    return 0 if not d else 1


if __name__ == '__main__':
    sys.exit(main())
