"""Follow-up checks on panel.pkl from direction_study.py.
1) Day-block CIs for model picks over all hours and for a market-neutral long-short spread.
2) The one stable feature (72 h reversal) as a fixed rule on the test period.
3) Time-series: does yesterday's market-wide news volume/tone or BTC trend predict tomorrow's market?
Usage: python direction_followup.py <workdir>"""
import json, sys
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge

W = sys.argv[1]
COST = 0.005
P = pd.read_pickle(f'{W}/panel.pkl')
FEATS = ['mom1', 'mom6', 'mom24', 'mom72', 'xs_mom6', 'xs_mom24', 'rv24', 'dd_hi7', 'dvol1', 'dvol24',
         'news_one_6h', 'news_one_24h', 'news_surprise', 'news_pos_24h', 'news_neg_24h', 'news_tone_24h', 'news_known_cat_24h']
tr, te = P[P.split == 'train'], P[P.split == 'test'].copy()


def ci(series, days, reps=2000):
    dm = series.groupby(days).mean()
    b = [dm.sample(frac=1, replace=True, random_state=i).mean() for i in range(reps)]
    return [round(100 * float(np.percentile(b, 2.5)), 2), round(100 * float(np.percentile(b, 97.5)), 2)]


out = {}
mu, sd = tr[FEATS].mean(), tr[FEATS].std().replace(0, 1)
z = lambda d: ((d[FEATS].fillna(tr[FEATS].median()) - mu) / sd).clip(-5, 5)
preds = {'ridge': Ridge(alpha=10).fit(z(tr), tr['tpsl_x']).predict(z(te)),
         'boosted_trees': HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05, max_leaf_nodes=15,
                          min_samples_leaf=200, random_state=7).fit(tr[FEATS], tr['tpsl_x']).predict(te[FEATS])}
for name, p in preds.items():
    te['p'] = p
    te['r_top'] = te.groupby('hour')['p'].rank(ascending=False)
    te['r_bot'] = te.groupby('hour')['p'].rank(ascending=True)
    top = te[te.r_top <= 3]
    bot = te[te.r_bot <= 3]
    ls = top.groupby('hour')['y24'].mean() - bot.groupby('hour')['y24'].mean()
    ls_days = pd.Series(ls.index.strftime('%Y-%m-%d'), index=ls.index)
    out[name] = dict(
        long_top3_net_pct=round(100 * (top['y_tpsl'].mean() - COST), 2),
        long_top3_edge_vs_random_pct=round(100 * top['tpsl_x'].mean(), 2), long_top3_edge_ci95=ci(top['tpsl_x'], top['day']),
        long_short_24h_gross_pct=round(100 * ls.mean(), 2), long_short_net_after_1pct=round(100 * (ls.mean() - 2 * COST), 2),
        long_short_gross_ci95=ci(ls, ls_days))

# fixed reversal rule: buy the 3 biggest 72 h losers each hour (no fitting at all)
for s in ('train', 'test'):
    d = P[P.split == s].copy()
    d['r'] = d.groupby('hour')['mom72'].rank(ascending=True)
    pick = d[d.r <= 3]
    out[f'reversal_72h_losers_{s}'] = dict(trades=int(len(pick)), net_pct=round(100 * (pick['y_tpsl'].mean() - COST), 2),
        edge_vs_random_pct=round(100 * pick['tpsl_x'].mean(), 2), edge_ci95=ci(pick['tpsl_x'], pick['day']),
        up5=round(100 * pick['up5'].mean(), 1), dn5=round(100 * pick['dn5'].mean(), 1))

# market timing: daily (00:00 UTC) market-average features vs next-24h market return
d0 = P[P.hour.dt.hour == 0]
daily = d0.groupby('day').agg(mkt_next24=('y24', 'mean'), news24=('news_one_24h', 'sum'), tone=('news_tone_24h', 'mean'),
                              mom24=('mom24', 'mean'), btc24=('btc_mom24', 'first'))
out['market_timing'] = dict(days=int(len(daily)), spearman_vs_next24={c: round(float(daily[c].corr(daily['mkt_next24'], method='spearman')), 3)
                                                                         for c in ('news24', 'tone', 'mom24', 'btc24')},
                            note='~77 daily observations; |rho| below ~0.23 is not distinguishable from zero at 5%')
json.dump(out, open(f'{W}/direction_followup.json', 'w'), indent=1)
print(json.dumps(out, indent=1))
