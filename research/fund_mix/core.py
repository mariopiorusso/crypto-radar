"""MIX-001 engine: weekly fund / BTC / cash portfolios over many paths at once (numpy)."""
from __future__ import annotations

import numpy as np


def block_index(n: int, block: int, paths: int, weeks: int, rng) -> np.ndarray:
    """Moving-block bootstrap (non-circular): paths x weeks row numbers into a history of n weeks."""
    if n < block:
        raise ValueError("history shorter than one block")
    k = -(-weeks // block)
    starts = rng.integers(0, n - block + 1, size=(paths, k))
    return (starts[:, :, None] + np.arange(block)).reshape(paths, k * block)[:, :weeks]


def simulate(rf, rb, wf, wb, *, every=4, cost=0.0015, interest=0.0,
             tax_fund=0.0, tax_btc=0.0, tax_interest=0.0):
    """rf, rb: paths x weeks simple returns. Returns (final value from 1.0, worst fall >= 0).

    With tax: average-cost basis, fund gains taxed at each sale with no loss offset, BTC losses
    carried forward, everything sold (and charged) at the end. Tax and costs come out of cash.
    """
    p, weeks = rf.shape
    f, b = np.full(p, wf, float), np.full(p, wb, float)
    c = 1.0 - f - b - cost * (f + b)
    basis_f, basis_b, pool = f.copy(), b.copy(), np.zeros(p)
    peak, worst = np.ones(p), np.zeros(p)
    weekly = (1 + interest) ** (7 / 365.25) - 1
    weekly *= 1 - tax_interest
    taxed = tax_fund > 0 or tax_btc > 0

    def trade(target_f, target_b):
        nonlocal f, b, c, basis_f, basis_b, pool
        df, db = target_f - f, target_b - b
        c = c - df - db - cost * (np.abs(df) + np.abs(db))
        if taxed:
            sf = np.divide(np.maximum(-df, 0), f, out=np.zeros(p), where=f > 0)
            sb = np.divide(np.maximum(-db, 0), b, out=np.zeros(p), where=b > 0)
            c = c - tax_fund * np.maximum(sf * (f - basis_f), 0)
            pool = pool + sb * (b - basis_b)
            c = c - tax_btc * np.maximum(pool, 0)
            pool = np.minimum(pool, 0)
            basis_f = basis_f * (1 - sf) + np.maximum(df, 0)
            basis_b = basis_b * (1 - sb) + np.maximum(db, 0)
        f, b = target_f, target_b

    for t in range(weeks):
        f, b, c = f * (1 + rf[:, t]), b * (1 + rb[:, t]), c * (1 + weekly)
        nav = f + b + c
        peak = np.maximum(peak, nav)
        worst = np.maximum(worst, 1 - nav / peak)
        if (t + 1) % every == 0 and t + 1 < weeks:
            trade(wf * nav, wb * nav)
    if taxed:
        trade(np.zeros(p), np.zeros(p))
    return f + b + c, worst


def shift_growth(r, *, to_zero=False, cut=0.0):
    """Weekly simple returns with average log growth set to zero, or cut by `cut` a year."""
    g = np.log1p(r)
    g = g - g.mean() if to_zero else g - cut * 7 / 365.25
    return np.expm1(g)


def largest_fund(ok: dict, btc: int):
    """Largest fund % such that it and every smaller fund share meets the limit (None if none)."""
    best = None
    for fund in sorted(f for f, b in ok if b == btc):
        if not ok[(fund, btc)]:
            break
        best = fund
    return best
