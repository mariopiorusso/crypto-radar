"""Run the DEV-011 false-positive analysis on the CRADAR-SNAPSHOT-002 extract (read-only).

Usage (workdir = output of research/cradar_snapshot_002/load_prices.py: episodes.json + paths.pkl):

    python -m research.false_positive.snapshot002 C:/cradar-snap002/work --out data/dev011_false_positive.json
        [--archive C:/cradar-snap002/snap002.zip]   # optional: re-verify the archive SHA-256
        [--universe episodes|all] [--reps 1000]

Never writes into the workdir unless --out points there. No downloads, no network, no database writes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import sys
from datetime import datetime
from pathlib import Path

from research.validation_bench.snapshot002 import SIGNALS as FROZEN_SIGNALS, _first, _mx

from .denominator import analyse, iso, make_period

SNAPSHOT = 'CRADAR-SNAPSHOT-002'
CUTOFF = datetime.fromisoformat('2026-12-09T16:24:31.108124+00:00').timestamp()
NOV26 = datetime.fromisoformat('2026-11-26T19:47:11.507850+00:00').timestamp()
ARCHIVE_SHA256 = '6359004fec7f6b81fb13833893c1a7582bf83626ae9ddd276cc431e1a1b52205'
EXPECTED_EPISODES = 1053          # research/cradar_snapshot_002/README.md (verified 10 Dec 2026 on the owner PC)
BASELINE_ARCHIVE_SHA256 = 'afa96325bd9f365a466d62fac8220d6814107e7141be2f14122b6232b5592262'  # 26 Nov (docs/candidate-shadow-report.md)


def _without(a, b):
    """a fired and b had not fired yet at that moment (decided point-in-time)."""
    def f(e):
        ta, tb = _first(e, a), _first(e, b)
        return ta if ta is not None and not (tb is not None and tb <= ta) else None
    return f


# The five requested strategies use the frozen study definitions unchanged; two point-in-time exclusive
# variants are added as a secondary reading of "market-only" / "news-only".
STRATEGIES = {
    'market_only': FROZEN_SIGNALS['market'],
    'news_only': FROZEN_SIGNALS['news'],
    'market_or_news': FROZEN_SIGNALS['market_or_news'],
    'market_and_news': FROZEN_SIGNALS['market_and_news'],
    'v11': FROZEN_SIGNALS['v11'],
    'market_without_news_yet': _without('market_anomaly', 'news_event'),
    'news_without_market_yet': _without('news_event', 'market_anomaly'),
}
PRIMARY = ('market_only', 'news_only', 'market_or_news', 'market_and_news', 'v11')
LABELS = {'market_only': 'Market only', 'news_only': 'News only', 'market_or_news': 'Market OR news',
          'market_and_news': 'Market AND news', 'v11': 'V1.1 candidate',
          'market_without_news_yet': 'Market, no news yet', 'news_without_market_yet': 'News, no market yet'}


def _ts(s):
    return datetime.fromisoformat(s).timestamp() if s else None


def episode_alerts(episodes, strategies=STRATEGIES):
    """[(strategy, asset, ts)]: at most one alert per (episode, strategy), the first time it fired."""
    out = []
    for e in episodes:
        for name, f in strategies.items():
            t = f(e)
            if t is not None:
                out.append((name, e['coin_id'], t))
    return out


def periods():
    return [make_period('all'),
            make_period('baseline_to_nov26', horizon_end=NOV26),
            make_period('after_nov26', start=NOV26)]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def provenance(episodes, paths, archive=None):
    obs = sum(len(v) for v in paths.values())
    p = dict(snapshot=SNAPSHOT, cutoff='2026-12-09T16:24:31.108124Z', baseline_cutoff='2026-11-26T19:47:11.507850Z',
             expected_archive_sha256=ARCHIVE_SHA256, baseline_archive_sha256=BASELINE_ARCHIVE_SHA256,
             episodes=len(episodes), episodes_expected=EXPECTED_EPISODES, episodes_match=len(episodes) == EXPECTED_EPISODES,
             priced_observations=obs, assets_with_prices=len(paths),
             latest_price_ts=iso(max(v[-1][0] for v in paths.values() if v)) if paths else None,
             archive_verified=None)
    if archive:
        digest = sha256_file(archive)
        p['archive_sha256'] = digest
        p['archive_verified'] = digest == ARCHIVE_SHA256
    return p


def run(workdir, universe_mode='episodes', reps=1000, archive=None):
    w = Path(workdir)
    episodes = json.load(open(w / 'episodes.json'))
    paths = pickle.load(open(w / 'paths.pkl', 'rb'))
    prov = provenance(episodes, paths, archive)
    late = [v[-1][0] for v in paths.values() if v and v[-1][0] > CUTOFF]
    if late:
        raise SystemExit(f'{len(late)} price series extend past the cutoff; refusing to run (look-ahead risk)')
    episode_assets = {e['coin_id'] for e in episodes}
    universe = sorted(episode_assets & set(paths)) if universe_mode == 'episodes' else sorted(set(paths) | episode_assets)
    start = min(_ts(e['started_ts']) for e in episodes)
    report, grid, kept, events = analyse(episode_alerts(episodes), paths, universe=universe, start_ts=start,
                                         cutoff=CUTOFF, periods=periods(), strategies=STRATEGIES, reps=reps)
    report['provenance'] = prov
    report['universe'] = dict(mode=universe_mode, assets=len(universe),
                              episode_assets_without_prices=sorted(episode_assets - set(paths)),
                              priced_assets_outside_universe=len(set(paths) - set(universe)))
    report['missing_denominator_evidence'] = MISSING_EVIDENCE
    return report


MISSING_EVIDENCE = [
    'Only the FIRST firing of each signal per research episode is stored (research_episodes.first_*_ts); later '
    're-firings inside an episode are not in the snapshot, so raw alert volume is unknown and the analysis is '
    'necessarily on de-duplicated alerts.',
    'Episodes exist only where some signal fired. The asset universe over time (which assets the scanner '
    'evaluated each scan) is not stored; the denominator uses assets with an episode and a price series '
    '(--universe all widens it to every priced asset).',
    'Cells with no price within 15 min before the hour (scanner downtime / asset not tracked) are excluded as '
    'no_reference_price: the signals could not fire there, and moves there are uncounted (recall upper bound).',
    'Cells whose forward 24 h window has a >60 min price gap are excluded as data_gap, never counted as negatives.',
    'Cells whose 24 h horizon is not complete before the cutoff are excluded as incomplete_horizon.',
    'Prices are 5-minute samples; an intra-sample +5% touch can be missed (labels are on sampled prices).',
    'Signal timestamps are the recorded scan times, not provider publication or receipt times.',
]


def render_table(report, period='all', strategies=PRIMARY):
    rows = ['| Strategy | Alerts | TP | FP | Precision (95% CI) | Same-hour base rate | Event recall | '
            'False alerts/day | Median lead (h) | Mean 24 h return | False alerts: mean 24 h return |',
            '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    def pct(v):
        return 'n/a' if v is None else f'{v}%'

    def num(v):
        return 'n/a' if v is None else str(v)

    for s in strategies:
        m = report['periods'][period]['strategies'][s]
        ci = m['precision_ci95']
        rows.append('| {} | {:,} | {:,} | {:,} | {} ({}) | {} | {} ({}/{}) | {} | {} | {} | {} |'.format(
            LABELS[s], m['alerts'], m['confusion']['tp'], m['confusion']['fp'], pct(m['precision_pct']),
            f'{ci[0]}, {ci[1]}' if ci else 'n/a', pct(m['same_hour_baseline_up_pct']), pct(m['recall_events_pct']),
            m['events_detected'], m['events'], num(m['false_alerts_per_day']), num(m['lead_time_h']['median']),
            pct(m['returns']['all_alerts'].get('mean_r24h_pct')), pct(m['returns']['false_alerts'].get('mean_r24h_pct'))))
    return '\n'.join(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('workdir')
    ap.add_argument('--out', default='data/dev011_false_positive.json')
    ap.add_argument('--universe', choices=('episodes', 'all'), default='episodes')
    ap.add_argument('--reps', type=int, default=1000)
    ap.add_argument('--archive', help='optional reconstructed snapshot archive to re-verify its SHA-256')
    a = ap.parse_args(argv)
    report = run(a.workdir, a.universe, a.reps, a.archive)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1))
    for p in report['periods']:
        print(f'\n## {p}\n')
        print(render_table(report, p))
    print('\nprovenance:', json.dumps(report['provenance']))
    if report['provenance']['archive_verified'] is False:
        print('ARCHIVE SHA-256 MISMATCH', file=sys.stderr)
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
