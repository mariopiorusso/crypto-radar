"""DEV-026 step 1: read-only ApeWisdom coverage diagnosis.

Opens the SQLite database with mode=ro, makes no provider calls and writes a
small JSON summary. 'cooldown' rows in collector_runs are scheduler throttling
(poll not yet due), never missing data, and are excluded from every gap count.

    python scripts/dev026_coverage.py --db PATH.db --json docs/dev-026-coverage.json
"""
import argparse
import collections
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

EXPECTED_PER_DAY = 48          # 86400 / poll_seconds 1800
GAP_SECONDS = 7200
WITH_DATA = ('available', 'repeated')   # runs that persisted a complete snapshot


def ts(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(timezone.utc)


def asset_map(config_path):
    cfg = yaml.safe_load(Path(config_path).read_text(encoding='utf-8'))
    return cfg['v12']['social']['provider_options']['apewisdom']['asset_map']


def open_ro(path):
    return sqlite3.connect(f'file:{Path(path).resolve().as_posix()}?mode=ro', uri=True)


def gaps(times, start, end, limit=GAP_SECONDS):
    """Intervals longer than limit between consecutive times, window edges included."""
    points = [start] + sorted(times) + [end]
    out = []
    for a, b in zip(points, points[1:]):
        if (b - a).total_seconds() > limit:
            out.append({'from': a.isoformat(), 'to': b.isoformat(),
                        'hours': round((b - a).total_seconds() / 3600, 2)})
    return out


def diagnose(conn, mapping, end, days=14):
    start = end - timedelta(days=days)
    lo, hi = start.isoformat(), end.isoformat()
    runs = conn.execute(
        "SELECT id,observed_ts,status,complete,pages,resources,error FROM attention_runs "
        "WHERE provider='apewisdom' AND observed_ts>=? AND observed_ts<? ORDER BY observed_ts",
        (lo, hi)).fetchall()
    sched = collections.Counter(r[0] for r in conn.execute(
        "SELECT status FROM collector_runs WHERE collector='social:apewisdom' "
        "AND observed_ts>=? AND observed_ts<?", (lo, hi)))
    per_day = collections.defaultdict(collections.Counter)
    partial_reasons = collections.Counter()
    for _id, obs, status, complete, pages, resources, error in runs:
        per_day[obs[:10]][status] += 1
        if status == 'partial':
            e = json.loads(error) if error else {}
            partial_reasons[json.dumps({'reason': e.get('reason'), 'scope': e.get('duplicate_scope'),
                                        'page': e.get('page'), 'first_page': e.get('first_page'),
                                        'reported_pages': e.get('reported_pages'),
                                        'rows_persisted': resources}, sort_keys=True)] += 1
    days_out = []
    d = start.date()
    while d <= (end - timedelta(microseconds=1)).date():
        c = per_day.get(d.isoformat(), collections.Counter())
        days_out.append({'day': d.isoformat(), 'polls': sum(c.values()), 'expected': EXPECTED_PER_DAY,
                         'with_data': sum(c[s] for s in WITH_DATA), 'partial': c['partial'],
                         'failed': c['failed'], 'partial_day_is_window_edge':
                         d in (start.date(), end.date())})
        d += timedelta(days=1)

    # Sequence after a partial: was the next poll successful? (transient vs persistent)
    seq = [r[2] for r in runs]
    after_partial = collections.Counter(b for a, b in zip(seq, seq[1:]) if a == 'partial')

    data_ids = {r[0] for r in runs if r[2] in WITH_DATA}
    complete_ids = {r[0] for r in runs if r[3] == 1}
    tickers = collections.defaultdict(set)
    for run_id, ticker in conn.execute(
            "SELECT run_id,ticker FROM apewisdom_snapshots WHERE observed_ts>=? AND observed_ts<?", (lo, hi)):
        if run_id in complete_ids:
            tickers[ticker.upper()].add(run_id)
    symbols = {}
    for coin, sym in conn.execute(
            "SELECT coin_id,symbol FROM market_observations WHERE ts>=? AND ts<? GROUP BY coin_id",
            ((end - timedelta(days=1)).isoformat(), hi)):
        symbols[coin] = sym
    n_complete = len(complete_ids)
    coins = []
    for coin, ticker in sorted(mapping.items()):
        hits = len(tickers.get(ticker.upper(), ()))
        sym = symbols.get(coin)
        candidate = (sym.upper() + '.X') if sym else None
        cand_hits = len(tickers.get(candidate, ())) if candidate and candidate != ticker.upper() else None
        if hits:
            cause = 'present'
        elif candidate and candidate != ticker.upper() and cand_hits:
            cause = 'mapping_mismatch_candidate_seen'
        elif candidate and candidate != ticker.upper():
            cause = 'mapping_differs_from_market_symbol_neither_seen'
        else:
            cause = 'not_in_ranked_pages'
        coins.append({'coin_id': coin, 'ticker': ticker, 'market_symbol': sym,
                      'complete_polls_present': hits, 'share_present': round(hits / n_complete, 3) if n_complete else None,
                      'candidate_ticker': candidate if candidate != ticker.upper() else None,
                      'candidate_polls_present': cand_hits, 'cause': cause})
    max_reported = conn.execute(
        "SELECT max(pages) FROM attention_runs WHERE provider='apewisdom' AND complete=1 "
        "AND observed_ts>=? AND observed_ts<?", (lo, hi)).fetchone()[0]
    real = [r for r in runs]
    return {
        'window': {'start': lo, 'end': hi, 'days': days},
        'scheduler_statuses': dict(sched),
        'cooldown_note': "cooldown = poll not yet due under poll_seconds 1800; throttling, not missing data",
        'polls': len(real), 'expected_polls': EXPECTED_PER_DAY * days,
        'status_counts': dict(collections.Counter(r[2] for r in real)),
        'partial_share': round(sum(r[2] == 'partial' for r in real) / len(real), 4) if real else None,
        'partial_rows_persisted': sum(r[5] or 0 for r in real if r[2] == 'partial'),
        'partial_reasons': {k: v for k, v in partial_reasons.most_common()},
        'status_after_partial': dict(after_partial),
        'max_pages_in_complete_runs': max_reported,
        'complete_polls': n_complete,
        'per_day': days_out,
        'gaps_over_2h_between_polls': gaps([ts(r[1]) for r in real], start, end),
        'gaps_over_2h_between_polls_with_data': gaps([ts(r[1]) for r in real if r[0] in data_ids], start, end),
        'mapped_coins': coins,
    }


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('--db', required=True)
    p.add_argument('--config', default='config.yaml')
    p.add_argument('--end', help='window end (UTC ISO); default = latest attention run')
    p.add_argument('--days', type=int, default=14)
    p.add_argument('--json', required=True)
    a = p.parse_args(argv)
    conn = open_ro(a.db)
    end = ts(a.end) if a.end else ts(conn.execute(
        "SELECT max(observed_ts) FROM attention_runs WHERE provider='apewisdom'").fetchone()[0]) + timedelta(seconds=1)
    out = diagnose(conn, asset_map(a.config), end, a.days)
    Path(a.json).parent.mkdir(parents=True, exist_ok=True)
    Path(a.json).write_text(json.dumps(out, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({k: out[k] for k in ('window', 'polls', 'expected_polls', 'status_counts',
                                          'partial_share', 'partial_reasons', 'status_after_partial')}, indent=1))


if __name__ == '__main__':
    main()
