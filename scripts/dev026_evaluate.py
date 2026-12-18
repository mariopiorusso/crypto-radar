"""DEV-026 forward-test evaluator (pre-registered plan docs/prereg/dev-026-plan.json).

Judging run (on or after 2027-02-15, separate follow-up task):
    python scripts/dev026_evaluate.py --db PATH_TO_READONLY.db [--binance-dir DIR | --download-binance]
Dry run on pre-window history (never produces a verdict, never writes docs/):
    python scripts/dev026_evaluate.py --db snap.db --dry-run --window-start 2026-11-16 --window-end 2026-12-07

The plan hash is verified first. Every value used at decision time t is read with a
receipt timestamp strictly before t. The database is opened read-only.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import random
import sqlite3
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / 'docs' / 'prereg' / 'dev-026-plan.json'
PLAN_SHA256 = '457731d3a87195c94c29bf0ba7a668cb618390491031a8e20f6683df538ce308'
JUDGE = datetime(2027, 2, 15, tzinfo=timezone.utc)
WINDOW_END = datetime(2027, 2, 15, tzinfo=timezone.utc)
EARLIEST_FORWARD_START = datetime(2026, 12, 21, tzinfo=timezone.utc)  # first Monday after 2026-12-18
SOCIAL_FRESHNESS = timedelta(hours=2)
PRICE_LOOKBACK = timedelta(minutes=30)
WEEK = timedelta(days=7)
MIN_ELIGIBLE = 10
MIN_WEEKS = 6
COST = 0.0025            # per side = 0.5% round trip
PB1_COST = 0.0015        # DEV-025 cost model per side
SENSITIVITY = {'rt_0.2pct': 0.001, 'rt_1.0pct': 0.005}
BOOT_N, BOOT_BLOCK, BOOT_SEED = 10000, 2, 20270215
SIGNALS = ('S1_mention_growth', 'S2_rank_jump')


class Refused(SystemExit):
    pass


def plan_digest(path=PLAN):
    return hashlib.sha256(Path(path).read_bytes().replace(b'\r\n', b'\n')).hexdigest()


def verify_plan(path=PLAN, expected=PLAN_SHA256):
    digest = plan_digest(path)
    recorded = (Path(path).with_suffix('.sha256').read_text(encoding='utf-8').split() or [''])[0] \
        if Path(path).with_suffix('.sha256').exists() else None
    if digest != expected or (recorded is not None and recorded != expected):
        raise Refused(f'REFUSED: plan SHA-256 mismatch ({digest}); rules may not change after pre-registration')
    return json.loads(Path(path).read_text(encoding='utf-8'))


def utc(value):
    d = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def iso(t):
    return t.isoformat()


# ---------------------------------------------------------------- window
def forward_start_from_git(repo=ROOT):
    """First Monday 00:00 UTC strictly after the first first-parent commit on main containing the plan."""
    for ref in ('main', 'origin/main'):
        try:
            out = subprocess.run(['git', '-C', str(repo), 'log', ref, '--first-parent', '--reverse',
                                  '--format=%H %cI', '--', 'docs/prereg/dev-026-plan.json'],
                                 capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return None
        if out.returncode == 0 and out.stdout.strip():
            sha, when = out.stdout.strip().splitlines()[0].split(' ', 1)
            return next_monday(utc(when)), sha
    return None


def next_monday(t):
    """First Monday 00:00 UTC strictly after t."""
    t = t.astimezone(timezone.utc)
    day = datetime(t.year, t.month, t.day, tzinfo=timezone.utc)
    return day + timedelta(days=((7 - day.weekday()) % 7) or 7)


def decision_times(start, end):
    if start.weekday() != 0 or (start.hour, start.minute, start.second, start.microsecond) != (0, 0, 0, 0):
        raise Refused('REFUSED: window start must be a Monday 00:00 UTC')
    times, t = [], start
    while t + WEEK <= end:
        times.append(t); t += WEEK
    return times + [t] if times else []


# ---------------------------------------------------------------- point-in-time reads
class Data:
    def __init__(self, conn, universe):
        self.conn = conn
        self.universe = universe                                  # coin_id -> ticker
        self.by_ticker = {v.upper(): k for k, v in universe.items()}
        self._prices = {}
        self.reads = []                                           # (decision time, max timestamp read)

    def _log(self, t, stamps):
        if stamps:
            self.reads.append((iso(t), max(stamps)))

    def social(self, t):
        """Rows of the latest qualifying ApeWisdom run in [t-2h, t); only rows observed before t."""
        run = self.conn.execute(
            "SELECT id,observed_ts FROM attention_runs WHERE provider='apewisdom' AND complete=1 "
            "AND status IN ('available','repeated') AND observed_ts>=? AND observed_ts<? "
            "ORDER BY observed_ts DESC LIMIT 1", (iso(t - SOCIAL_FRESHNESS), iso(t))).fetchone()
        if not run:
            return None, {}
        rows = {}
        stamps = [run[1]]
        for ticker, obs, m, m24, rank, rank24 in self.conn.execute(
                "SELECT ticker,observed_ts,mentions,mentions_24h_ago,rank,rank_24h_ago FROM apewisdom_snapshots "
                "WHERE run_id=?", (run[0],)):
            if utc(obs) >= t:
                continue
            coin = self.by_ticker.get(ticker.upper())
            if coin:
                rows[coin] = dict(mentions=m, mentions_24h_ago=m24, rank=rank, rank_24h_ago=rank24)
                stamps.append(obs)
        self._log(t, stamps)
        return run[1], rows

    def prices(self, t):
        """Last price per coin with ts in [t-30min, t)."""
        if t not in self._prices:
            out, stamps = {}, []
            for coin, price, ts in self.conn.execute(
                    "SELECT coin_id,price,ts FROM market_observations WHERE ts>=? AND ts<? ORDER BY ts",
                    (iso(t - PRICE_LOOKBACK), iso(t))):
                if coin in self.universe and price is not None and price > 0 and utc(ts) < t:
                    out[coin] = price; stamps.append(ts)
            self._log(t, stamps)
            self._prices[t] = out
        return self._prices[t]

    def carry(self, coins, lo, hi):
        """Last observed price in [lo, hi) for coins without a price at hi."""
        out = {}
        if not coins:
            return out
        marks = ','.join('?' * len(coins))
        stamps = []
        for coin, price, ts in self.conn.execute(
                f"SELECT coin_id,price,ts FROM market_observations WHERE ts>=? AND ts<? AND coin_id IN ({marks}) ORDER BY ts",
                (iso(lo), iso(hi), *coins)):
            if price is not None and price > 0 and utc(ts) < hi:
                out[coin] = price; stamps.append(ts)
        self._log(hi, stamps)
        return out


def signal_value(name, row):
    if name == 'S1_mention_growth':
        if row['mentions'] is None or row['mentions_24h_ago'] is None:
            return None
        return math.log((row['mentions'] + 1) / (row['mentions_24h_ago'] + 1))
    if row['rank'] is None or row['rank_24h_ago'] is None:
        return None
    return float(row['rank_24h_ago'] - row['rank'])


def select(name, social_rows, prices):
    scored = [(signal_value(name, r), c) for c, r in social_rows.items() if c in prices]
    scored = [(v, c) for v, c in scored if v is not None]
    if len(scored) < MIN_ELIGIBLE or 'bitcoin' not in prices:
        return None, len(scored)
    scored.sort(key=lambda x: (-x[0], x[1]))
    top = [c for _, c in scored[:math.ceil(len(scored) / 5)]]
    return {c: 1 / len(top) for c in top}, len(scored)


# ---------------------------------------------------------------- simulation
def simulate(times, targets, price_at, carry, per_side):
    """targets[i]: dict weights, {} = cash, 'hold' = keep drifted weights (no trade)."""
    nav, w, navs, weekly, carried = 1.0, {}, [1.0], [], 0
    for i, t in enumerate(times[:-1]):
        nxt = times[i + 1]
        start = nav
        target = dict(w) if targets[i] == 'hold' else targets[i]
        traded = sum(abs(target.get(c, 0) - w.get(c, 0)) for c in set(target) | set(w))
        nav -= per_side * traded * nav
        p0, p1 = price_at(t), price_at(nxt)
        missing = [c for c in target if c not in p1]
        extra = carry(missing, t, nxt) if missing else {}
        rets = {}
        for c, wt in target.items():
            if c not in p0:                      # held coin without a fresh price at t: carry
                p0 = dict(p0, **carry([c], t - WEEK, t))
            if c not in p0:
                raise ValueError(f'no entry price for {c} at {iso(t)}')
            exit_ = p1.get(c, extra.get(c, p0[c]))
            carried += c not in p1
            rets[c] = exit_ / p0[c] - 1
        invested = sum(target.values())
        growth = sum(wt * (1 + rets[c]) for c, wt in target.items()) + (1 - invested)
        nav *= growth
        w = {c: wt * (1 + rets[c]) / growth for c, wt in target.items()}
        if i == len(times) - 2:                                   # closing sale at window end
            nav -= per_side * sum(w.values()) * nav
            w = {}
        weekly.append(nav / start - 1)
        navs.append(nav)
    return dict(net_return=nav - 1, weekly=weekly, nav=navs, carried_prices=carried,
                sharpe=sharpe(weekly), max_drawdown=max_dd(navs))


def sharpe(r):
    if len(r) < 2:
        return 0.0
    m = sum(r) / len(r)
    sd = math.sqrt(sum((x - m) ** 2 for x in r) / (len(r) - 1))
    return 0.0 if sd == 0 else m / sd * math.sqrt(52)


def max_dd(navs):
    peak, dd = navs[0], 0.0
    for v in navs:
        peak = max(peak, v); dd = min(dd, v / peak - 1)
    return dd


def bootstrap_p(excess, n=BOOT_N, block=BOOT_BLOCK, seed=BOOT_SEED):
    if len(excess) < 2:
        return None
    rng, k, hits = random.Random(seed), len(excess), 0
    for _ in range(n):
        sample = []
        while len(sample) < k:
            s = rng.randrange(k)
            sample.extend(excess[(s + j) % k] for j in range(block))
        hits += sum(sample[:k]) / k <= 0
    return (1 + hits) / (n + 1)


def pb2_targets(times, price_at):
    """70/30 BTC/ETH, Monday check, rebalance when BTC weight leaves [0.60, 0.80]."""
    out, w = [], None
    for i, t in enumerate(times[:-1]):
        p = price_at(t)
        if w is None:
            out.append({'bitcoin': 0.7, 'ethereum': 0.3}); w = (0.7, 0.3, p)
            continue
        b0, e0, q = w
        b, e = b0 * p['bitcoin'] / q['bitcoin'], e0 * p['ethereum'] / q['ethereum']
        bw = b / (b + e)
        if bw < 0.6 or bw > 0.8:
            out.append({'bitcoin': 0.7, 'ethereum': 0.3}); w = (0.7, 0.3, p)
        else:
            out.append('hold'); w = (bw, 1 - bw, p)
    return out


# ---------------------------------------------------------------- Binance PB1 prices
def binance_closes(directory, days, download=False):
    """BTCUSDT daily closes for the given dates from verified daily kline zips, or None."""
    directory = Path(directory); directory.mkdir(parents=True, exist_ok=True)
    closes = {}
    for d in days:
        name = f'BTCUSDT-1d-{d:%Y-%m-%d}.zip'
        z, chk = directory / name, directory / (name + '.CHECKSUM')
        if download and not (z.exists() and chk.exists()):
            import requests
            base = 'https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/'
            for target in (z, chk):
                r = requests.get(base + target.name, timeout=60)
                if r.status_code != 200:
                    return None
                target.write_bytes(r.content)
        if not (z.exists() and chk.exists()):
            return None
        if hashlib.sha256(z.read_bytes()).hexdigest() != chk.read_text().split()[0]:
            return None
        with zipfile.ZipFile(z) as zf:
            row = next(csv.reader(io.TextIOWrapper(zf.open(zf.namelist()[0]), encoding='utf-8')))
        closes[d] = float(row[4])
    return closes


# ---------------------------------------------------------------- evaluation
def evaluate(conn, plan, times, binance=None):
    data = Data(conn, plan['universe']['coins'])
    price_at, carry = data.prices, data.carry
    socials = [data.social(t) for t in times[:-1]]
    out = dict(decision_times=[iso(t) for t in times], weeks=len(times) - 1, strategies={}, benchmarks={})
    ew = []
    for t in times[:-1]:
        p = price_at(t)
        ew.append({c: 1 / len(p) for c in p} if p else {})
    out['benchmarks']['EW_basket'] = simulate(times, ew, price_at, carry, COST)
    btc = ['hold'] * (len(times) - 1)
    btc[0] = {'bitcoin': 1.0}
    out['benchmarks']['BTC_hold'] = simulate(times, btc, price_at, carry, COST)
    if binance:
        bprice = lambda t: {'bitcoin': binance[(t - timedelta(days=1)).date()]}
        pb1_source = 'binance_daily_close'
    else:
        bprice, pb1_source = price_at, 'market_observations_fallback'
    out['benchmarks']['PB1_official'] = dict(simulate(times, btc, bprice, carry, PB1_COST), price_source=pb1_source)
    out['benchmarks']['PB1_at_0.25pct'] = dict(simulate(times, btc, bprice, carry, COST), price_source=pb1_source)
    try:
        out['benchmarks']['PB2_reported'] = simulate(times, pb2_targets(times, price_at), price_at, carry, PB1_COST)
    except (KeyError, ValueError) as exc:
        out['benchmarks']['PB2_reported'] = dict(error=f'not computable: {type(exc).__name__}')
    out['benchmarks']['cash'] = dict(net_return=0.0, sharpe=0.0, max_drawdown=0.0)
    for name in SIGNALS:
        targets, weeks = [], []
        for t, (run_ts, rows) in zip(times, socials):
            sel, n = select(name, rows, price_at(t))
            targets.append(sel or {})
            weeks.append(dict(t=iso(t), social_run=run_ts, eligible=n, valid=sel is not None,
                              holdings=sorted(sel) if sel else []))
        res = simulate(times, targets, price_at, carry, COST)
        res['valid_weeks'] = sum(w['valid'] for w in weeks)
        res['weeks_detail'] = weeks
        res['sensitivity'] = {k: dict(strategy=simulate(times, targets, price_at, carry, c)['net_return'],
                                      EW_basket=simulate(times, ew, price_at, carry, c)['net_return'])
                              for k, c in SENSITIVITY.items()}
        for bench in ('EW_basket', 'PB1_official'):
            b = out['benchmarks'][bench]['weekly']
            res[f'bootstrap_p_vs_{bench}'] = bootstrap_p([a - x for a, x in zip(res['weekly'], b)])
        out['strategies'][name] = res
    out['point_in_time_check'] = all(utc(read) < utc(t) for t, read in data.reads)
    out['reads_checked'] = len(data.reads)
    return out


def verdict(strategy, benchmarks):
    """Pre-registered rule. Called only by a judging run (never by --dry-run)."""
    if strategy['valid_weeks'] < MIN_WEEKS:
        return 'INCONCLUSIVE'
    try:
        pb1, ew = benchmarks['PB1_official'], benchmarks['EW_basket']
        ok = (strategy['net_return'] > pb1['net_return'] and strategy['net_return'] > ew['net_return']
              and strategy['sharpe'] > pb1['sharpe'] and strategy['sharpe'] > ew['sharpe'])
    except (KeyError, TypeError):
        return 'FAIL'
    return 'PASS' if ok else 'FAIL'


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 22), b''):
            h.update(block)
    return h.hexdigest()


def pct(x):
    return 'n/a' if x is None else f'{x * 100:+.2f}%'


def markdown(res):
    lines = [f"# DEV-026 social forward test: {'DRY RUN (no verdict)' if res['dry_run'] else 'results'}", '',
             f"Plan SHA-256 `{res['plan_sha256']}` verified. Window {res['window']['start']} to "
             f"{res['window']['end']} ({res['weeks']} weeks, start source: {res['window']['start_source']}). "
             f"Point-in-time check: {'passed' if res['point_in_time_check'] else 'FAILED'}.", '']
    if res['dry_run']:
        lines += ['**Dry run on pre-window history. This file cannot carry a verdict.**', '']
    else:
        lines += [f"**Overall verdict (S1): {res['overall_verdict']}**", '']
    lines += ['| Series | Net return | Sharpe | Max DD | Valid weeks | Verdict |', '|---|---|---|---|---|---|']
    for name, s in res['strategies'].items():
        lines.append(f"| {name} | {pct(s['net_return'])} | {s['sharpe']:.2f} | {pct(s['max_drawdown'])} | "
                     f"{s['valid_weeks']} | {s.get('verdict', '-')} |")
    for name, b in res['benchmarks'].items():
        if 'net_return' in b:
            lines.append(f"| {name} | {pct(b['net_return'])} | {b['sharpe']:.2f} | {pct(b['max_drawdown'])} | | |")
    lines += ['', 'Bootstrap one-sided p (reported only): ' + ', '.join(
        f"{n} vs EW {s['bootstrap_p_vs_EW_basket']}, vs PB1 {s['bootstrap_p_vs_PB1_official']}"
        for n, s in res['strategies'].items()), '']
    return '\n'.join(lines) + '\n'


def main(argv=None, now=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument('--db', required=True)
    a.add_argument('--dry-run', action='store_true')
    a.add_argument('--window-start', help='Monday YYYY-MM-DD; dry run, or judging run without git history')
    a.add_argument('--window-end', help='dry run only')
    a.add_argument('--out-dir', help='dry run output directory (default data/dev026)')
    a.add_argument('--binance-dir', default=str(ROOT / 'data' / 'dev026' / 'binance'))
    a.add_argument('--download-binance', action='store_true')
    a.add_argument('--skip-db-hash', action='store_true', help='dry run only')
    args = a.parse_args(argv)
    now = now or datetime.now(timezone.utc)
    plan = verify_plan()

    git = forward_start_from_git()
    if args.dry_run:
        if not (args.window_start and args.window_end):
            raise Refused('REFUSED: a dry run needs --window-start and --window-end')
        start, end = utc(args.window_start), utc(args.window_end)
        limit = git[0] if git else max(EARLIEST_FORWARD_START, next_monday(now))
        if end > limit:
            raise Refused(f'REFUSED: dry run must end by {iso(limit)}; forward data is only read by the judging run')
        source = 'dry_run_argument'
        out_dir = Path(args.out_dir or ROOT / 'data' / 'dev026')
        if out_dir.resolve() == (ROOT / 'docs').resolve():
            raise Refused('REFUSED: a dry run may not write into docs/')
    else:
        if now < JUDGE:
            raise Refused(f'REFUSED: judging run only on or after {JUDGE.date()} (use --dry-run)')
        if args.window_end or args.skip_db_hash or args.out_dir:
            raise Refused('REFUSED: --window-end, --skip-db-hash and --out-dir are dry-run only')
        end = WINDOW_END
        if git:
            start, source = git[0], f'git first-parent commit {git[1]}'
            if args.window_start and utc(args.window_start) != start:
                raise Refused('REFUSED: --window-start disagrees with the git-derived start')
        elif args.window_start:
            start, source = utc(args.window_start), 'operator-supplied (git history unavailable)'
        else:
            raise Refused('REFUSED: cannot determine the window start; pass --window-start')
        out_dir = ROOT / 'docs'
    times = decision_times(start, end)
    binance = None
    if len(times) > 1:
        binance = binance_closes(args.binance_dir, [(t - timedelta(days=1)).date() for t in times],
                                 download=args.download_binance and not args.dry_run)
    conn = sqlite3.connect(f'file:{Path(args.db).resolve().as_posix()}?mode=ro', uri=True)
    try:
        conn.execute('PRAGMA query_only=ON')
        res = evaluate(conn, plan, times, binance) if len(times) > 1 else dict(
            decision_times=[], weeks=0, strategies={}, benchmarks={}, point_in_time_check=True)
    finally:
        conn.close()
    res.update(task='DEV-026', plan_sha256=PLAN_SHA256, dry_run=args.dry_run, generated=iso(now),
               window=dict(start=iso(start), end=iso(end), start_source=source),
               database=dict(path=str(Path(args.db).resolve()),
                             sha256=None if args.skip_db_hash else file_sha256(args.db)))
    if args.dry_run:
        res['verdict_note'] = 'dry run: no verdict is computed'
        name = 'dev-026-dryrun'
    else:
        for s in res['strategies'].values():
            s['verdict'] = verdict(s, res['benchmarks'])
        s1 = res['strategies'].get('S1_mention_growth')
        res['overall_verdict'] = s1['verdict'] if s1 else 'INCONCLUSIVE'
        if not res['point_in_time_check']:
            res['overall_verdict'] = 'FAIL'
            res['verdict_note'] = 'point-in-time check failed; FAIL is the default'
        name = 'dev-026-results'
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f'{name}.json').write_text(json.dumps(res, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    (out_dir / f'{name}.md').write_text(markdown(res), encoding='utf-8')
    print(json.dumps(dict(dry_run=args.dry_run, weeks=res['weeks'], out=str(out_dir / f'{name}.json'),
                          overall_verdict=res.get('overall_verdict'))))
    return res


if __name__ == '__main__':
    try:
        main()
    except Refused as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)
