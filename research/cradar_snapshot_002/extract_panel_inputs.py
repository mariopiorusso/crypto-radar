"""Extract raw inputs for the direction study from the restored snapshot (read-only).
Usage: python extract_panel_inputs.py <db> <outdir>   -> market.pkl, news.pkl, ape.pkl (pandas)"""
import sqlite3, sys
import pandas as pd

DB, OUT = sys.argv[1], sys.argv[2]
c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
c.execute('PRAGMA query_only=1')
m = pd.read_sql('SELECT ts, coin_id, price, total_volume, market_cap FROM market_observations WHERE price > 0', c)
m['ts'] = pd.to_datetime(m['ts'], utc=True, format='ISO8601')
m.to_pickle(f'{OUT}/market.pkl')
n = pd.read_sql('SELECT coin_id, first_observed_ts, publication_ts, title, source, catalyst_type, relevance, event_key FROM news_evidence', c)
n['first_observed_ts'] = pd.to_datetime(n['first_observed_ts'], utc=True, format='ISO8601')
n.to_pickle(f'{OUT}/news.pkl')
a = pd.read_sql('SELECT coin_id, observed_ts, mentions, upvotes, rank, mentions_24h_ago, rank_24h_ago FROM apewisdom_snapshots WHERE coin_id IS NOT NULL', c)
a['observed_ts'] = pd.to_datetime(a['observed_ts'], utc=True, format='ISO8601')
a.to_pickle(f'{OUT}/ape.pkl')
print(len(m), len(n), len(a))
