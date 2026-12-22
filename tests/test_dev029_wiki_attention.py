import datetime as dt
import hashlib
import json
import pathlib
import unittest

from research.slow_strategies import core as sc
from research.wiki_attention import core, mapping

ROOT = pathlib.Path(__file__).resolve().parents[1]
T = dt.date(2024, 1, 8)  # a Monday


def flat(n=100, days=60):
    return {T - dt.timedelta(days=j): n for j in range(0, days)}


def asset(name):
    return sc.Asset(name, name, dt.date(2020, 1, 1), dt.date(2025, 1, 1), [1.0], [1.0])


def test_signal_flat_is_one():
    assert core.attention_change(flat(), T) == 1.0


def test_signal_ignores_t_minus_1_and_later():
    v = flat()
    v[T - dt.timedelta(days=1)] = 10**9   # Sunday: not yet published at Monday 00:00
    v[T] = 10**9
    v[T + dt.timedelta(days=3)] = 10**9
    assert core.attention_change(v, T) == 1.0


def test_signal_uses_t_minus_2_and_window_bounds():
    v = flat()
    v[T - dt.timedelta(days=2)] = 100 + 700  # recent window mean +100
    assert abs(core.attention_change(v, T) - 2.0) < 1e-12
    w = flat()
    w[T - dt.timedelta(days=37)] = 10**9  # outside both windows
    assert core.attention_change(w, T) == 1.0


def test_signal_undefined_below_min_prior_mean_and_missing_days_zero():
    assert core.attention_change(flat(n=9), T) is None
    assert core.attention_change({}, T) is None


def test_quintiles_and_filter():
    univ = [asset(f"C{i}USDT") for i in range(12)]
    rows = sorted([(float(i), a.name, a) for i, a in enumerate(univ[:10])], key=lambda x: (x[0], x[1]))
    q = core.quiet_target(rows)
    assert set(q) == {"C0USDT", "C1USDT"} and abs(sum(q.values()) - 1) < 1e-12
    assert core.loud_names(rows) == {"C8USDT", "C9USDT"}
    f = core.filtered_target(univ, rows)
    assert len(f) == 10 and "C9USDT" not in f and "C11USDT" in f  # unmapped coins stay
    assert core.quiet_target([]) == {} and core.ewm_target([]) == {}


def test_mapped_members_requires_article_and_signal():
    univ = [asset("BTCUSDT"), asset("FOOUSDT"), asset("ETHUSDT")]
    views = {"Bitcoin": flat(), "Ethereum": flat(n=5)}
    rows = core.mapped_members(univ, T, {"BTC": "Bitcoin", "ETH": "Ethereum"}, views)
    assert [r[1] for r in rows] == ["BTCUSDT"]


def test_bootstrap_and_halves():
    b = core.bootstrap([0.01] * 50, b=500)
    assert b["ci95"][0] > 0 and b["p_one_sided"] < 0.01
    import random
    rng = random.Random(1)
    noise = [rng.gauss(0, 0.02) for _ in range(200)]
    m = sum(noise) / len(noise)
    b2 = core.bootstrap([x - m for x in noise], b=500)
    assert b2["ci95"][0] < 0 < b2["ci95"][1]
    assert core.halves([1, 1, -1, -1]) == [1, -1]


def test_verdicts():
    good = {"mean": 0.01, "ci95": [0.001, 0.02], "p_one_sided": 0.001}
    assert core.verdict_a(good, 0.01, [0.01, 0.02], 20)["verdict"] == "PASS"
    assert core.verdict_a(good, 0.01, [0.01, -0.02], 20)["verdict"] == "FAIL"
    assert core.verdict_a(good, 0.01, [0.01, 0.02], 14.9)["verdict"] == "INCONCLUSIVE"
    yrs = {y: {"sharpe": 1.0} for y in sc.TEST_YEARS}
    yrs_lo = {y: {"sharpe": 0.5} for y in sc.TEST_YEARS}
    mdd_f = {y: -0.2 for y in sc.TEST_YEARS}
    mdd_u = {"2022": -0.3, "2023": -0.3, "2024": -0.1, "2025": -0.1, "2026": -0.3}
    v = core.verdict_b({"years": yrs}, {"years": yrs_lo}, mdd_f, mdd_u, 20)
    assert v["years_better"] == 3 and v["verdict"] == "PASS"
    mdd_u["2026"] = -0.1
    assert core.verdict_b({"years": yrs}, {"years": yrs_lo}, mdd_f, mdd_u, 20)["verdict"] == "FAIL"


def test_yearly_mdd():
    nav = [(dt.date(2022, 12, 30), 1.0), (dt.date(2022, 12, 31), 2.0),
           (dt.date(2023, 1, 1), 1.0), (dt.date(2023, 1, 2), 1.5)]
    m = core.yearly_mdd(nav)
    assert m["2022"] == 0.0 and m["2023"] == -0.5


def test_redirect_rule():
    assert not mapping.redirect_ok("Dogwifhat", "Meme coin")
    assert not mapping.redirect_ok("Memecoin", "Meme coin")
    assert not mapping.redirect_ok("Optimism", "Ethereum")
    assert mapping.redirect_ok("Worldcoin", "World (blockchain)")
    assert mapping.redirect_ok("Cardano", "Cardano (blockchain platform)")


def test_plan_hash_and_frozen_mapping():
    plan = ROOT / "docs" / "prereg" / "dev-029-plan.json"
    rec = (ROOT / "docs" / "prereg" / "dev-029-plan.sha256").read_text().split()[0]
    assert hashlib.sha256(plan.read_bytes()).hexdigest() == rec
    p = json.loads(plan.read_bytes().decode("utf-8"))
    tab = p["mapping"]["frozen_table"]
    assert tab["BTC"] == "Bitcoin" and tab["WIF"] is None
    assert p["mapping"]["n_mapped"] == sum(1 for v in tab.values() if v)


class Dev029Tests(unittest.TestCase):
    """unittest wrapper so the suite also runs without pytest."""


for _n, _f in list(globals().items()):
    if _n.startswith("test_") and callable(_f):
        setattr(Dev029Tests, _n, lambda self, _f=_f: _f())
