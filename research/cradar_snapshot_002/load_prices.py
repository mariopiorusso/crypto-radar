"""Step 1: extract price paths and episodes from the restored CRADAR-SNAPSHOT-002 DB (read-only)."""
import sqlite3, json, pickle, sys
from datetime import datetime
DB = sys.argv[1]   # e.g. C:/cradar-snap002/snap002.db
OUT = sys.argv[2]  # output directory
c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
c.execute('PRAGMA query_only=1')
ep = [dict(zip([d[0] for d in cur.description], r)) for cur in [c.execute('SELECT * FROM research_episodes ORDER BY id')] for r in cur.fetchall()]
json.dump(ep, open(f'{OUT}/episodes.json', 'w'))
paths = {}
for ts, coin, price in c.execute('SELECT ts, coin_id, price FROM market_observations WHERE price > 0'):
    paths.setdefault(coin, []).append((datetime.fromisoformat(ts).timestamp(), price))
for v in paths.values():
    v.sort()
pickle.dump(paths, open(f'{OUT}/paths.pkl', 'wb'))
print(len(ep), 'episodes;', sum(map(len, paths.values())), 'priced observations;', len(paths), 'coins')
