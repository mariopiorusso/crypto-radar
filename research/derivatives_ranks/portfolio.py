"""DEV-022 weekly portfolio maths, block bootstrap, Holm and criteria (docs/prereg/dev-022-plan.json)."""
import math
import random
import statistics as st

from . import signals as sg

MIN_ELIGIBLE = 10
REPS = 2000
SEED = 7
BLOCK = 4
BASE_RT = 0.005
COSTS = [0.002, 0.005, 0.010]
HOLM_ALPHA = 0.05
M = 4


def cost_key(rt):
    return f'{rt * 100:.1f}%'


# ---------------------------------------------------------------- weekly books

def eligible(recs_by_coin, i):
    """Coins eligible at rebalance index i: aged >= 30 d, P and E defined, all four signals defined.
    (X is always defined when E is: the exit fallback includes E's own kline.)"""
    out = []
    for c, recs in recs_by_coin.items():
        r = recs[i]
        if r['aged'] and r['P'] is not None and r['E'] is not None \
                and all(r[s] is not None for s in sg.SIGNALS):
            out.append(c)
    return sorted(out)


def top_quintile(values, high_is_good):
    """values: {coin: signal}. k = ceil(N/5) best, ties by coin_id ascending."""
    n = len(values)
    k = math.ceil(n / 5)
    key = (lambda x: (-x[1], x[0])) if high_is_good else (lambda x: (x[1], x[0]))
    return [c for c, _ in sorted(values.items(), key=key)[:k]]


def weekly_selections(recs_by_coin, times, signal=None):
    """[{t, n_eligible, selected (list or None = cash), ret {coin: r}}]; signal None = universe."""
    weeks = []
    for i, t in enumerate(times):
        el = eligible(recs_by_coin, i)
        ret = {c: recs_by_coin[c][i]['X'] / recs_by_coin[c][i]['E'] - 1 for c in el}
        if len(el) < MIN_ELIGIBLE:
            sel = None
        elif signal is None:
            sel = el
        else:
            sel = top_quintile({c: recs_by_coin[c][i][signal] for c in el}, sg.HIGH_IS_GOOD[signal])
        weeks.append(dict(t=t, n_eligible=len(el), selected=sel, ret=ret))
    return weeks


def btc_weeks(btc_recs, times):
    weeks = []
    for i, t in enumerate(times):
        r = btc_recs[i]
        ok = r['E'] is not None and r['X'] is not None
        weeks.append(dict(t=t, n_eligible=1, selected=['bitcoin'] if ok else None,
                          ret={'bitcoin': r['X'] / r['E'] - 1} if ok else {}))
    return weeks


def simulate(weeks, rt):
    """Net weekly returns with turnover costs (plan 'costs.rule')."""
    prev, out = {}, []
    last = len(weeks) - 1
    for i, w in enumerate(weeks):
        sel = w['selected']
        target = {c: 1.0 / len(sel) for c in sel} if sel else {}
        turn = sum(abs(target.get(c, 0.0) - prev.get(c, 0.0)) for c in set(target) | set(prev))
        cost = turn * rt / 2
        gross = sum(wt * w['ret'][c] for c, wt in target.items())
        net = (1 + gross) * (1 - cost) - 1
        if i == last and target:
            net = (1 + net) * (1 - rt / 2) - 1
        prev = {c: wt * (1 + w['ret'][c]) / (1 + gross) for c, wt in target.items()} if target and gross > -1 else {}
        out.append(dict(t=w['t'], gross=gross, net=net, turnover=turn, cost=cost))
    return out


# ---------------------------------------------------------------- statistics

def block_boot_means(x, reps=REPS, seed=SEED, block=BLOCK):
    n = len(x)
    if n == 0:
        return []
    rnd = random.Random(seed)
    out = []
    for _ in range(reps):
        idx = []
        while len(idx) < n:
            s = rnd.randrange(n)
            idx.extend((s + j) % n for j in range(block))
        out.append(sum(x[i] for i in idx[:n]) / n)
    return out


def ci_and_p(x, reps=REPS, seed=SEED):
    vals = block_boot_means(x, reps, seed)
    if not vals:
        return None, 1.0
    s = sorted(vals)
    return [s[int(0.025 * reps)], s[int(0.975 * reps) - 1]], (1 + sum(v <= 0 for v in vals)) / (reps + 1)


def holm_adjusted(pvals):
    order = sorted(pvals, key=lambda h: (pvals[h], h))
    m, run, out = len(pvals), 0.0, {}
    for k, h in enumerate(order, start=1):
        run = max(run, min(1.0, (m - k + 1) * pvals[h]))
        out[h] = run
    return out


def sharpe(rets):
    if len(rets) < 2:
        return None
    sd = st.stdev(rets)
    return None if sd == 0 else st.mean(rets) / sd * math.sqrt(52)


def max_drawdown(rets):
    nav, peak, mdd = 1.0, 1.0, 0.0
    for r in rets:
        nav *= 1 + r
        peak = max(peak, nav)
        mdd = min(mdd, nav / peak - 1)
    return mdd


def compound(rets):
    v = 1.0
    for r in rets:
        v *= 1 + r
    return v - 1


def mean(x):
    return sum(x) / len(x) if x else None


# ---------------------------------------------------------------- per-signal evaluation

def evaluate_signal(recs_by_coin, btc_recs, times, signal, halves=None):
    """All reported numbers for one signal over `times`. halves: [(lo_ts, hi_ts), (lo_ts, hi_ts)] inclusive."""
    sel_top = weekly_selections(recs_by_coin, times, signal)
    sel_uni = weekly_selections(recs_by_coin, times, None)
    sel_btc = btc_weeks(btc_recs, times)
    out = dict(signal=signal, weeks=len(times),
               cash_weeks=sum(w['selected'] is None for w in sel_uni),
               mean_eligible=mean([w['n_eligible'] for w in sel_uni]),
               min_eligible=min((w['n_eligible'] for w in sel_uni), default=None),
               mean_top_k=mean([len(w['selected']) for w in sel_top if w['selected']]),
               by_cost={})
    weekly = []
    for rt in COSTS:
        top, uni, btc = simulate(sel_top, rt), simulate(sel_uni, rt), simulate(sel_btc, rt)
        tn, un, bn = [w['net'] for w in top], [w['net'] for w in uni], [w['net'] for w in btc]
        spread = [a - b for a, b in zip(tn, un)]
        ci, p = ci_and_p(spread)
        rec = dict(mean_weekly_spread=mean(spread), spread_ci95=ci, p_one_sided=p,
                   top_cum_net=compound(tn), universe_cum_net=compound(un), btc_cum_net=compound(bn),
                   top_sharpe=sharpe(tn), universe_sharpe=sharpe(un), btc_sharpe=sharpe(bn),
                   top_max_dd=max_drawdown(tn), universe_max_dd=max_drawdown(un), btc_max_dd=max_drawdown(bn),
                   top_mean_turnover=mean([w['turnover'] for w in top]),
                   universe_mean_turnover=mean([w['turnover'] for w in uni]))
        if halves:
            rec['halves'] = [mean([s for s, t in zip(spread, times) if lo <= t <= hi]) for lo, hi in halves]
            rec['halves_weeks'] = [sum(lo <= t <= hi for t in times) for lo, hi in halves]
        out['by_cost'][cost_key(rt)] = rec
        if rt == BASE_RT:
            weekly = [dict(t=sg.iso(t), n=s_u['n_eligible'], top=a, universe=b, btc=c, spread=a - b,
                           top_turnover=x['turnover'], selected=s_t['selected'])
                      for t, a, b, c, x, s_t, s_u in zip(times, tn, un, bn, top, sel_top, sel_uni)]
    out['gross_mean_weekly_spread'] = mean([a['gross'] - b['gross'] for a, b in
                                            zip(simulate(sel_top, 0.0), simulate(sel_uni, 0.0))])
    out['exit_fallbacks'] = sum(recs_by_coin[c][i]['X_fallback'] for i in range(len(times))
                                for c in (sel_top[i]['selected'] or []))
    return out, weekly


def criteria(res, holm_p, holdout_spread=None):
    b = res['by_cost'][cost_key(BASE_RT)]
    ci = b['spread_ci95']
    c = {
        'C1': b['mean_weekly_spread'] is not None and b['mean_weekly_spread'] > 0 and ci is not None and ci[0] > 0,
        'C2': holm_p < HOLM_ALPHA,
        'C3': bool(b.get('halves')) and all(h is not None and h > 0 for h in b['halves']),
        'C4': None not in (b['top_sharpe'], b['universe_sharpe'], b['btc_sharpe'])
              and b['top_sharpe'] > b['universe_sharpe'] and b['top_sharpe'] > b['btc_sharpe'],
        'C5': abs(b['top_max_dd']) <= abs(b['universe_max_dd']),
        'C6': 'PENDING' if holdout_spread is None else holdout_spread > 0,
    }
    history = 'PASS' if all(c[k] for k in ('C1', 'C2', 'C3', 'C4', 'C5')) else 'FAIL'
    if history == 'FAIL' or c['C6'] is False:
        final = 'FAIL'
    elif c['C6'] == 'PENDING':
        final = 'PASS_HISTORY_HOLDOUT_PENDING'
    else:
        final = 'PASS'
    return c, history, final
