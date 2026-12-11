"""Can news, social (ApeWisdom) or market features predict DIRECTION? Point-in-time coin-hour panel.

Every universe coin at every whole hour is one row. Features use only data observed at or before the
hour; entry is the first price strictly after the hour; outcome follows for 24 h. Train = rows before
TRAIN_END, test = rows after it (plus a 24 h embargo so no training outcome overlaps the test period).

Usage: python direction_study.py <workdir>   (needs market.pkl, news.pkl, ape.pkl, episodes.json)
"""
import json, re, sys
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge

W = sys.argv[1]
CUTOFF = pd.Timestamp('2026-12-09T16:24:31Z')
START = pd.Timestamp('2026-09-23T00:00Z')
TRAIN_END = pd.Timestamp('2026-11-16T00:00Z')
EMBARGO = pd.Timedelta(hours=24)
COST = 0.005
TP, SL = 0.05, -0.05
rng = np.random.default_rng(7)

m = pd.read_pickle(f'{W}/market.pkl').sort_values(['coin_id', 'ts'])
news = pd.read_pickle(f'{W}/news.pkl')
ape = pd.read_pickle(f'{W}/ape.pkl').sort_values('observed_ts')
universe = sorted({e['coin_id'] for e in json.load(open(f'{W}/episodes.json'))})
m['ts'] = m['ts'].dt.as_unit('ns')
news['first_observed_ts'] = news['first_observed_ts'].dt.as_unit('ns')
ape['observed_ts'] = ape['observed_ts'].dt.as_unit('ns')
hours = pd.date_range(START, CUTOFF - pd.Timedelta(hours=24), freq='h').as_unit('ns')
H = np.array(hours.asi8)

POS = re.compile(r'\b(surge|surges|soar|soars|jump|jumps|rall(y|ies)|gain|gains|rise|rises|climb|climbs|breakout|bull|bullish|record high|all-time high|ath|listing|lists|listed|partnership|partners|launch|launches|upgrade|approv\w*|etf|adopt\w*|integrat\w*|accumulat\w*|buy(s|ing)?)\b', re.I)
NEG = re.compile(r'\b(drop|drops|fall|falls|plunge|plunges|slump|slumps|crash|crashes|sink|sinks|tumble|tumbles|decline|declines|bear|bearish|sell-off|selloff|dump|dumps|hack|hacked|exploit|exploited|lawsuit|sue[sd]?|delist\w*|ban|bans|fraud|scam|outflow\w*|liquidat\w*|loss|losses|warning|risk)\b', re.I)
news['pos'] = news['title'].str.count(POS)
news['neg'] = news['title'].str.count(NEG)
news['known_cat'] = (news['catalyst_type'] != 'unknown').astype(int)


def at(ts, t, tol, side):
    """Index of last obs <= t (side='left') or first obs > t (side='right') within tol ns, else -1."""
    if side == 'left':
        i = np.searchsorted(ts, t, 'right') - 1
        ok = (i >= 0) & (t - ts[np.clip(i, 0, None)] <= tol)
    else:
        i = np.searchsorted(ts, t, 'right')
        ok = (i < len(ts)) & (ts[np.clip(i, 0, len(ts) - 1)] - t <= tol)
    return np.where(ok, i, -1)


rows = []
TOL = pd.Timedelta(minutes=15).value
HR = pd.Timedelta(hours=1).value
for coin, g in m.groupby('coin_id'):
    if coin not in universe:
        continue
    ts, px, vol = g['ts'].values.astype('int64'), g['price'].values, g['total_volume'].values
    now = at(ts, H, TOL, 'left')
    ent = at(ts, H, TOL, 'right')
    ok = (now >= 0) & (ent >= 0)
    d = pd.DataFrame({'hour': hours, 'coin': coin})
    d['p'] = np.where(ok, px[now], np.nan)
    for h in (1, 6, 24, 72):
        j = at(ts, H - h * HR, TOL * 2, 'left')
        d[f'mom{h}'] = np.where((j >= 0) & ok, px[now] / px[j] - 1, np.nan)
    j7 = at(ts, H - 168 * HR, TOL * 4, 'left')
    d['vol_now'] = np.where(ok, vol[now], np.nan)
    j1 = at(ts, H - HR, TOL * 2, 'left')
    d['dvol1'] = np.where((j1 >= 0) & ok, vol[now] / np.where(vol[j1] > 0, vol[j1], np.nan) - 1, np.nan)
    j24 = at(ts, H - 24 * HR, TOL * 2, 'left')
    d['dvol24'] = np.where((j24 >= 0) & ok, vol[now] / np.where(vol[j24] > 0, vol[j24], np.nan) - 1, np.nan)
    # realised volatility over past 24 h and distance to 7-day high (rolling, past only)
    s = pd.Series(px, index=pd.to_datetime(ts, utc=True))
    lr = np.log(s).diff()
    rv = lr.rolling('24h').std()
    hi7 = s.rolling('7D').max()
    d['rv24'] = np.where(ok, rv.values[np.clip(now, 0, None)], np.nan)
    d['dd_hi7'] = np.where(ok & (j7 >= 0), px[now] / hi7.values[np.clip(now, 0, None)] - 1, np.nan)
    # outcomes from the entry price
    pe = px[np.clip(ent, 0, None)]
    te = ts[np.clip(ent, 0, None)]
    k = at(ts, te + 24 * HR - 1, TOL * 2, 'right')
    d['y24'] = np.where(ok & (k >= 0), px[np.clip(k, 0, None)] / pe - 1, np.nan)
    y_tpsl, up5, dn5 = np.full(len(H), np.nan), np.full(len(H), np.nan), np.full(len(H), np.nan)
    for r in np.where(ok & (k >= 0))[0]:
        seg = px[ent[r] + 1:k[r] + 1] / pe[r] - 1
        up5[r], dn5[r] = seg.max() >= TP, seg.min() <= SL
        hit = np.where((seg >= TP) | (seg <= SL))[0]
        y_tpsl[r] = seg[hit[0]] if len(hit) else seg[-1]
    d['y_tpsl'], d['up5'], d['dn5'] = y_tpsl, up5, dn5
    # news counts in trailing windows (first_observed_ts <= hour)
    nc = news[news.coin_id == coin].sort_values('first_observed_ts')
    nt = nc['first_observed_ts'].values.astype('int64')
    for col in ('one', 'pos', 'neg', 'known_cat'):
        v = np.ones(len(nc)) if col == 'one' else nc[col].values
        cs = np.concatenate([[0], np.cumsum(v)])
        for h in (6, 24):
            hi = np.searchsorted(nt, H, 'right')
            lo = np.searchsorted(nt, H - h * HR, 'right')
            d[f'news_{col}_{h}h'] = cs[hi] - cs[lo]
    hi = np.searchsorted(nt, H, 'right'); lo = np.searchsorted(nt, H - 168 * HR, 'right')
    d['news_7d_avg6h'] = (np.concatenate([[0], np.cumsum(np.ones(len(nc)))])[hi] - np.concatenate([[0], np.cumsum(np.ones(len(nc)))])[lo]) / 28
    d['news_surprise'] = d['news_one_6h'] - d['news_7d_avg6h']
    d['news_tone_24h'] = (d['news_pos_24h'] - d['news_neg_24h']) / (d['news_one_24h'] + 1)
    # ApeWisdom: last snapshot <= hour, max 2 h old
    ac = ape[ape.coin_id == coin]
    if len(ac):
        at_ = ac['observed_ts'].values.astype('int64')
        j = at(at_, H, 2 * HR, 'left')
        okj = j >= 0
        jj = np.clip(j, 0, None)
        men, men24 = ac['mentions'].values.astype(float), ac['mentions_24h_ago'].values.astype(float)
        rk, rk24 = ac['rank'].values.astype(float), ac['rank_24h_ago'].values.astype(float)
        d['ape_mentions'] = np.where(okj, men[jj], np.nan)
        d['ape_mention_chg'] = np.where(okj, np.log1p(men[jj]) - np.log1p(men24[jj]), np.nan)
        d['ape_rank_improve'] = np.where(okj, rk24[jj] - rk[jj], np.nan)
        d['ape_upvotes'] = np.where(okj, ac['upvotes'].values.astype(float)[jj], np.nan)
    rows.append(d)

P = pd.concat(rows, ignore_index=True)
P = P[P['y24'].notna()].copy()
for c in ('ape_mentions', 'ape_mention_chg', 'ape_rank_improve', 'ape_upvotes'):
    if c not in P:
        P[c] = np.nan
btc = P[P.coin == 'bitcoin'].set_index('hour')[['mom1', 'mom24']].add_prefix('btc_')
P = P.join(btc, on='hour')
g = P.groupby('hour')
P['xs_mom24'] = P['mom24'] - g['mom24'].transform('median')
P['xs_mom6'] = P['mom6'] - g['mom6'].transform('median')
P['y_x'] = P['y24'] - g['y24'].transform('mean')          # cross-sectional excess
P['tpsl_x'] = P['y_tpsl'] - g['y_tpsl'].transform('mean')
P['day'] = P['hour'].dt.strftime('%Y-%m-%d')
P['split'] = np.where(P['hour'] < TRAIN_END - EMBARGO, 'train', np.where(P['hour'] >= TRAIN_END, 'test', 'embargo'))
P.to_pickle(f'{W}/panel.pkl')

FEATS = ['mom1', 'mom6', 'mom24', 'mom72', 'xs_mom6', 'xs_mom24', 'rv24', 'dd_hi7', 'dvol1', 'dvol24',
         'btc_mom1', 'btc_mom24', 'news_one_6h', 'news_one_24h', 'news_surprise', 'news_pos_24h', 'news_neg_24h',
         'news_tone_24h', 'news_known_cat_24h', 'ape_mentions', 'ape_mention_chg', 'ape_rank_improve', 'ape_upvotes']


def daily_ic(df, f, target):
    """Mean of per-hour cross-sectional Spearman ICs, aggregated to days; t-stat from day means."""
    x = df[['hour', 'day', f, target]].dropna()
    x = x[x.groupby('hour')[f].transform('nunique') > 2]
    if len(x) < 200:
        return dict(n=len(x), ic=None, t=None, days=0)
    r = x.groupby('hour').apply(lambda s: s[f].rank().corr(s[target].rank()), include_groups=False).dropna()
    dm = r.groupby(pd.to_datetime(r.index).strftime('%Y-%m-%d')).mean()
    t = dm.mean() / (dm.std(ddof=1) / np.sqrt(len(dm))) if len(dm) > 2 else None
    return dict(n=len(x), ic=round(float(dm.mean()), 4), t=round(float(t), 2) if t is not None else None, days=len(dm))


def bucket(df, f, target='y_x', q=5):
    x = df[[f, target, 'up5', 'dn5']].dropna()
    if x[f].nunique() < q:
        b = (x[f] > 0).astype(int)
    else:
        b = pd.qcut(x[f].rank(method='first'), q, labels=False)
    return x.groupby(b).agg(n=(target, 'size'), excess_24h_pct=(target, lambda v: round(100 * v.mean(), 2)),
                            up5=('up5', lambda v: round(100 * v.mean(), 1)), dn5=('dn5', lambda v: round(100 * v.mean(), 1))).to_dict('index')


out = dict(rows=int(len(P)), coins=int(P.coin.nunique()), train_rows=int((P.split == 'train').sum()),
           test_rows=int((P.split == 'test').sum()), train_end=str(TRAIN_END), ic={}, buckets={})
for f in FEATS:
    out['ic'][f] = {s: daily_ic(P[P.split == s], f, 'y_x') for s in ('train', 'test')}
    out['ic'][f]['abs_direction_test'] = daily_ic(P[P.split == 'test'], f, 'y24')
for f in ('mom24', 'xs_mom24', 'dd_hi7', 'news_tone_24h', 'news_surprise', 'ape_mention_chg', 'rv24'):
    out['buckets'][f] = {s: bucket(P[P.split == s], f) for s in ('train', 'test')}

# ---- Combined models, trained on train only, evaluated as a trading rule on test ----
tr, te = P[P.split == 'train'], P[P.split == 'test'].copy()
mf = [f for f in FEATS if not f.startswith('ape_')]
models = {'boosted_trees': HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=200, random_state=7),
          'ridge': Ridge(alpha=10.0)}
for name, mdl in models.items():
    Xtr = tr[mf].fillna(tr[mf].median()) if name == 'ridge' else tr[mf]
    Xte = te[mf].fillna(tr[mf].median()) if name == 'ridge' else te[mf]
    if name == 'ridge':
        mu, sd = Xtr.mean(), Xtr.std().replace(0, 1)
        Xtr, Xte = ((Xtr - mu) / sd).clip(-5, 5), ((Xte - mu) / sd).clip(-5, 5)
    mdl.fit(Xtr, tr['tpsl_x'])
    te['pred_' + name] = mdl.predict(Xte)

res = {}
for name in models:
    col = 'pred_' + name
    te['rank'] = te.groupby('hour')[col].rank(ascending=False)
    ic = daily_ic(te, col, 'y_x')
    for k in (1, 3):
        pick = te[te['rank'] <= k]
        # one trade per day at 00:00 UTC to avoid overlapping 24 h holds
        daily = pick[pick.hour.dt.hour == 0]
        edge = daily['tpsl_x']
        boots = [edge.groupby(daily['day']).mean().sample(frac=1, replace=True, random_state=i).mean() for i in range(2000)]
        res[f'{name}_top{k}'] = dict(
            test_ic=ic, trades_daily=int(len(daily)),
            net_per_trade_pct=round(100 * (daily['y_tpsl'].mean() - COST), 2),
            random_same_hour_net_pct=round(100 * (daily['y_tpsl'].mean() - daily['tpsl_x'].mean() - COST), 2),
            edge_vs_random_pct=round(100 * edge.mean(), 2),
            edge_ci95=[round(100 * np.percentile(boots, 2.5), 2), round(100 * np.percentile(boots, 97.5), 2)],
            hit_up5_pct=round(100 * daily['up5'].mean(), 1), hit_dn5_pct=round(100 * daily['dn5'].mean(), 1),
            all_hours_edge_pct=round(100 * pick['tpsl_x'].mean(), 3))
out['models'] = res
out['test_market'] = dict(mean_24h_all_coins_pct=round(100 * te['y24'].mean(), 2), btc_24h_pct=round(100 * te[te.coin == 'bitcoin']['y24'].mean(), 2))

# ---- ApeWisdom on its own window (Nov 11+, 41 mapped coins), split in halves ----
A = P[P['ape_mentions'].notna()].copy()
mid = A['hour'].min() + (A['hour'].max() - A['hour'].min()) / 2
A['half'] = np.where(A['hour'] < mid - EMBARGO, 'first', np.where(A['hour'] >= mid, 'second', 'gap'))
out['apewisdom'] = dict(rows=int(len(A)), coins=int(A.coin.nunique()), start=str(A['hour'].min()), mid=str(mid),
                        ic={f: {h: daily_ic(A[A.half == h], f, 'y_x') for h in ('first', 'second')}
                            for f in ('ape_mentions', 'ape_mention_chg', 'ape_rank_improve', 'ape_upvotes')},
                        buckets_mention_chg={h: bucket(A[A.half == h], 'ape_mention_chg', q=3) for h in ('first', 'second')})
json.dump(out, open(f'{W}/direction_results.json', 'w'), indent=1, default=str)
print(json.dumps(out, indent=1, default=str))
