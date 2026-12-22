"""DEV-027 weekly paper log for F1 (BTC 200-day trend filter) and R1 (stablecoin-growth filter).

Governed by docs/prereg/dev-027-plan.json (PR-DEV027-v1); refuses to run if its SHA-256 differs.
PAPER ONLY: no orders, no exchange account or keys, no real capital. Free keyless data only.

Weekly (any time after Monday's daily BTC candle file is published, e.g. Monday >= 06:00 UTC):
    python scripts/dev027_paper_log.py
Appends one row per strategy for every not-yet-logged Monday decision time t (Mondays from the
log start 2026-12-28 up to now), computed only from data timestamped strictly before t. Past rows
are never rewritten: the file carries a SHA-256 hash chain that is verified before each append.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "docs" / "prereg" / "dev-027-plan.json"
PLAN_SHA_FILE = ROOT / "docs" / "prereg" / "dev-027-plan.sha256"
PLAN_SHA256 = "fe430e465ea8aedfe99c0dcfefbf549d29e0a8e8b7ae3dd6dcaa021c966f490b"
SOURCE_HASHES = {
    "docs/prereg/dev-024-plan.json": "467acc0d34dd4c7e976256b664eca74a887e193cf231d88884008bae27f5a009",
    "docs/prereg/dev-023-plan.json": "40ecf09ae55ae7bea11a0a36429d129cf49ecb737ca1781833a53fbb0305983b",
    "docs/benchmarks/passive-default-v1.json": "a0a24eb0feffed9a60be35fd68b74d11ab20a7cbaf97a5155c43505528dbce7f",
}
LOG = ROOT / "research" / "dev027" / "paper_log.csv"
DATA = ROOT / "data" / "dev027"

LOG_START = dt.date(2026, 12, 28)
SHAKEDOWN = dt.date(2026, 12, 21)
R1_WEEKLY_START = dt.date(2018, 3, 5)   # first Monday on/after the DEV-023 simulation start
R1_DAILY_START = dt.date(2018, 3, 1)    # DEV-023 daily state path start
SMA_N = 200
MIN_STAY_DAYS = 7
DAY = dt.timedelta(days=1)
WEEK = dt.timedelta(days=7)
ON, OFF = "ON", "OFF"

BV = "https://data.binance.vision/"
LLAMA = "https://stablecoins.llama.fi/stablecoincharts/all"
UA = {"User-Agent": "research-client"}

COLUMNS = [
    "decision_utc", "strategy", "row_type", "decision",
    "f1_close_prev", "f1_sma200", "f1_n_closes", "f1_ffilled",
    "r1_s_prev", "r1_s_prev31", "r1_g30", "r1_raw", "r1_prev_state", "r1_daily_state",
    "btc_last_candle_open_utc", "btc_last_candle_close_utc", "stable_last_row_utc", "fetched_utc",
    "inputs_sha256", "plan_sha256", "code_commit", "logged_utc", "late",
    "prev_row_sha256", "row_sha256",
]
GENESIS = "0" * 64


# ---------------------------------------------------------------- hashes
def file_sha256(path: Path) -> str:
    """SHA-256 of the bytes with CRLF normalised to LF (robust to git autocrlf checkouts)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_hashes(root: Path = ROOT, plan_sha: str = PLAN_SHA256) -> str:
    plan = root / "docs" / "prereg" / "dev-027-plan.json"
    digest = file_sha256(plan)
    recorded = (root / "docs" / "prereg" / "dev-027-plan.sha256").read_text().split()[0]
    if not (digest == recorded == plan_sha):
        raise SystemExit(f"REFUSED: plan hash {digest} != recorded {recorded} / expected {plan_sha}")
    for rel, want in SOURCE_HASHES.items():
        if not source_matches(root / rel, want):
            raise SystemExit(f"REFUSED: {rel} hash {file_sha256(root / rel)} != {want} cited in the plan")
    return digest


def source_matches(path: Path, want: str) -> bool:
    """Cited digests are of the raw checkout bytes (this repo uses core.autocrlf=true, so some
    checkouts are CRLF). Accept the digest of the raw, LF or CRLF form of the same text."""
    raw = path.read_bytes()
    lf = raw.replace(b"\r\n", b"\n")
    forms = (raw, lf, lf.replace(b"\n", b"\r\n"))
    return want in {hashlib.sha256(b).hexdigest() for b in forms}


def canonical_sha256(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


# ---------------------------------------------------------------- download
def http_get(url: str, timeout: int = 60, tries: int = 3) -> Optional[bytes]:
    """GET a public keyless URL. Returns None on 404 (file not published)."""
    last = None
    for _ in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            last = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
    raise RuntimeError(f"download failed: {url}: {last}")


def _norm_seconds(t: int) -> float:
    """Binance timestamps: ms before 2025, microseconds in spot files from 2025."""
    return t / 1e6 if t > 10**14 else t / 1e3


def _date_of(ts_s: float) -> dt.date:
    return dt.datetime.fromtimestamp(ts_s, dt.timezone.utc).date()


def _iso(ts_s: float) -> str:
    return dt.datetime.fromtimestamp(ts_s, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_kline_zip(data: bytes) -> dict:
    """{open_date: (close, open_time_s, close_time_s)}"""
    out = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        text = z.read(z.namelist()[0]).decode()
    for row in csv.reader(io.StringIO(text)):
        if not row or not row[0].strip().isdigit():
            continue  # header line
        o, c = _norm_seconds(int(row[0])), _norm_seconds(int(row[6]))
        close = float(row[4])
        if close > 0:
            out[_date_of(o)] = (close, o, c)
    return out


def _verified(rel: str, get: Callable, cache: Path, manifest: list) -> Optional[bytes]:
    """Download (or reuse a cached, verified copy of) a data.binance.vision file; check .CHECKSUM."""
    p = cache / rel.replace("/", "_")
    if p.exists():
        data = p.read_bytes()
        manifest.append({"file": rel, "sha256": hashlib.sha256(data).hexdigest(), "cached": True})
        return data
    data = get(BV + rel)
    if data is None:
        return None
    chk = get(BV + rel + ".CHECKSUM")
    sha = hashlib.sha256(data).hexdigest()
    if chk is None or chk.decode().split()[0].lower() != sha:
        raise RuntimeError(f"checksum mismatch or missing .CHECKSUM for {rel}")
    cache.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    manifest.append({"file": rel, "sha256": sha, "cached": False, "matches_published": True})
    return data


def fetch_btc(start: dt.date, end: dt.date, today: dt.date, get: Callable = http_get,
              cache: Path = DATA / "cache") -> tuple[dict, list]:
    """BTCUSDT 1d candles with open dates in [start, end]. Monthly files for months that ended
    before today, falling back to daily files if a monthly file is not yet published."""
    candles: dict = {}
    manifest: list = []
    m = dt.date(start.year, start.month, 1)
    while m <= end:
        nxt = dt.date(m.year + (m.month == 12), m.month % 12 + 1, 1)
        got = None
        if nxt <= today:
            got = _verified(f"data/spot/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-{m:%Y-%m}.zip", get, cache, manifest)
        if got is not None:
            candles.update(parse_kline_zip(got))
        else:
            d = max(m, start)
            while d < nxt and d <= end and d < today:
                b = _verified(f"data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-{d:%Y-%m-%d}.zip", get, cache, manifest)
                if b is None:
                    manifest.append({"file": f"daily {d}", "missing": True})
                else:
                    candles.update(parse_kline_zip(b))
                d += DAY
        m = nxt
    return {d: v for d, v in candles.items() if start <= d <= end}, manifest


def fetch_stable(get: Callable = http_get) -> tuple[dict, bytes]:
    """DefiLlama total stablecoin supply: {date: (S, row_ts_s)} (DEV-023 series definition)."""
    raw = get(LLAMA)
    if raw is None:
        raise RuntimeError("DefiLlama stablecoincharts/all returned 404")
    out = {}
    for r in json.loads(raw):
        v = (r.get("totalCirculatingUSD") or {}).get("peggedUSD")
        if v is not None:
            out[_date_of(int(r["date"]))] = (float(v), int(r["date"]))
    return out, raw


# ---------------------------------------------------------------- rules (point-in-time)
def f1_decide(candles: dict, t: dt.date) -> dict:
    """DEV-024 F1 at Monday t using only candles with open date <= t-1 and close time < t."""
    t_s = dt.datetime(t.year, t.month, t.day, tzinfo=dt.timezone.utc).timestamp()
    pit = {d: v for d, v in candles.items() if d <= t - DAY and v[2] < t_s}
    if t - DAY not in pit:
        raise LookupError(f"BTC candle {t - DAY} not published yet")
    first = min(pit)
    closes, ffilled, prev = [], 0, None
    for j in range(SMA_N, 0, -1):          # open dates t-200 .. t-1, oldest first
        d = t - j * DAY
        if d in pit:
            prev = pit[d][0]
        elif prev is not None:
            ffilled += 1                     # DEV-024 short-gap rule: carry the last close
        closes.append([d.isoformat(), prev])
    n = sum(1 for _, c in closes if c is not None)
    enough = first <= t - SMA_N * DAY and n == SMA_N
    sma = sum(c for _, c in closes) / SMA_N if enough else None
    last = pit[t - DAY]
    decision = ON if enough and last[0] > sma else OFF
    return {"decision": decision, "f1_close_prev": repr(last[0]), "f1_sma200": "" if sma is None else repr(sma),
            "f1_n_closes": str(n), "f1_ffilled": str(ffilled),
            "btc_last_candle_open_utc": _iso(last[1]), "btc_last_candle_close_utc": _iso(last[2]),
            "_inputs": {"strategy": "F1", "t": t.isoformat(), "closes": closes}}


def _g30(stable: dict, d: dt.date) -> Optional[float]:
    a, b = stable.get(d - DAY), stable.get(d - 31 * DAY)
    if a is None or b is None or a[0] <= 0 or b[0] <= 0:
        return None
    return a[0] / b[0] - 1


def _raw(stable: dict, d: dt.date) -> Optional[str]:
    g = _g30(stable, d)
    return None if g is None else (OFF if g < 0 else ON)


def r1_decide(stable_all: dict, t: dt.date) -> dict:
    """DEV-023 R1 on the weekly (Monday) cadence, plus the informational DEV-023 daily-path state."""
    stable = {d: v for d, v in stable_all.items() if d <= t - DAY}   # rows dated t or later discarded
    if t - DAY not in stable:
        raise LookupError(f"stablecoin row {t - DAY} not available")
    state, last_switch, prev_state = ON, R1_WEEKLY_START, None
    m = R1_WEEKLY_START
    while m <= t:
        if m == t:
            prev_state = state
        r = _raw(stable, m)
        if r is not None and r != state and (m - last_switch).days >= MIN_STAY_DAYS:
            state, last_switch = r, m
        m += WEEK
    dstate, dlast, d = ON, R1_DAILY_START, R1_DAILY_START
    while d <= t:
        r = _raw(stable, d)
        if r is not None and r != dstate and (d - dlast).days >= MIN_STAY_DAYS:
            dstate, dlast = r, d
        d += DAY
    g = _g30(stable, t)
    a, b = stable.get(t - DAY), stable.get(t - 31 * DAY)
    return {"decision": state, "r1_s_prev": "" if a is None else repr(a[0]),
            "r1_s_prev31": "" if b is None else repr(b[0]), "r1_g30": "" if g is None else repr(g),
            "r1_raw": _raw(stable, t) or "UNDEFINED", "r1_prev_state": prev_state, "r1_daily_state": dstate,
            "stable_last_row_utc": _iso(stable[max(stable)][1]),
            "_inputs": {"strategy": "R1", "t": t.isoformat(),
                        "S_t_minus_1": None if a is None else [(t - DAY).isoformat(), a[0]],
                        "S_t_minus_31": None if b is None else [(t - 31 * DAY).isoformat(), b[0]],
                        "prev_weekly_state": prev_state}}


# ---------------------------------------------------------------- log file
def row_hash(row: dict) -> str:
    body = "|".join(str(row.get(c, "")) for c in COLUMNS if c != "row_sha256")
    return hashlib.sha256(body.encode()).hexdigest()


def read_log(path: Path = LOG) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        rd = csv.DictReader(f)
        if rd.fieldnames != COLUMNS:
            raise SystemExit(f"REFUSED: {path} header differs from the expected columns")
        return list(rd)


def verify_chain(rows: list[dict]) -> None:
    prev = GENESIS
    seen = set()
    for i, r in enumerate(rows):
        if r["prev_row_sha256"] != prev or row_hash(r) != r["row_sha256"]:
            raise SystemExit(f"REFUSED: hash chain broken at data row {i + 1}: a past row was changed, "
                             "removed or reordered")
        key = (r["decision_utc"], r["strategy"])
        if key in seen:
            raise SystemExit(f"REFUSED: duplicate row {key}")
        seen.add(key)
        prev = r["row_sha256"]


def append_rows(path: Path, rows: list[dict]) -> None:
    new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not new:
        data = path.read_bytes()
        if data and not data.endswith(b"\n"):
            raise SystemExit(f"REFUSED: {path} does not end with a newline (truncated?)")
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        if new:
            w.writeheader()
        for r in rows:
            w.writerow(r)
        f.flush()


def mondays_due(now: dt.datetime, logged: set, log_empty: bool) -> list[tuple[dt.date, str]]:
    today = now.date()
    out = []
    if log_empty and today < LOG_START and today >= SHAKEDOWN:
        out.append((SHAKEDOWN, "shakedown"))
    t = LOG_START
    while t <= today:
        if t not in logged:
            out.append((t, "forward"))
        t += WEEK
    return out


def _git_head() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=30).stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def build_rows(t: dt.date, row_type: str, candles: dict, stable: dict, now: dt.datetime,
               fetched_utc: str, plan_sha: str, commit: str, prev_hash: str) -> list[dict]:
    rows = []
    t_dt = dt.datetime(t.year, t.month, t.day, tzinfo=dt.timezone.utc)
    late = (now - t_dt) > WEEK
    for strat, res in (("F1", f1_decide(candles, t)), ("R1", r1_decide(stable, t))):
        row = {c: "" for c in COLUMNS}
        row.update({k: v for k, v in res.items() if not k.startswith("_")})
        row.update({"decision_utc": t_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "strategy": strat,
                    "row_type": row_type, "fetched_utc": fetched_utc,
                    "inputs_sha256": canonical_sha256(res["_inputs"]), "plan_sha256": plan_sha,
                    "code_commit": commit, "logged_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "late": "true" if late else "false", "prev_row_sha256": prev_hash})
        row["row_sha256"] = row_hash(row)
        prev_hash = row["row_sha256"]
        rows.append(row)
    return rows


# ---------------------------------------------------------------- main
def main(argv=None, get: Callable = http_get, root: Path = ROOT, now: Optional[dt.datetime] = None) -> list[dict]:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--log", type=Path, default=None)
    ap.add_argument("--data-dir", type=Path, default=None)
    a = ap.parse_args(argv)
    plan_sha = verify_hashes(root)                     # refuses on any mismatch
    log = a.log or root / "research" / "dev027" / "paper_log.csv"
    data = a.data_dir or root / "data" / "dev027"
    now = now or dt.datetime.now(dt.timezone.utc)      # `now` is injectable from tests only
    rows = read_log(log)
    verify_chain(rows)
    logged = {dt.date.fromisoformat(r["decision_utc"][:10]) for r in rows}
    due = mondays_due(now, logged, not rows)
    if not due:
        print("nothing to log: every Monday up to now is already logged")
        return []
    first = min(t for t, _ in due)
    candles, manifest = fetch_btc(first - (SMA_N + 5) * DAY, max(t for t, _ in due) - DAY, now.date(), get,
                                  data / "cache")
    stable, stable_raw = fetch_stable(get)
    fetched = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_dir = data / "runs" / fetched.replace(":", "")
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "stablecoincharts_all.json").write_bytes(stable_raw)
    manifest.append({"file": LLAMA, "sha256": hashlib.sha256(stable_raw).hexdigest()})
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=1))
    commit = _git_head()
    prev = rows[-1]["row_sha256"] if rows else GENESIS
    written = []
    for t, row_type in sorted(due):
        try:
            new = build_rows(t, row_type, candles, stable, now, fetched, plan_sha, commit, prev)
        except LookupError as e:
            print(f"stop at {t}: {e}; rerun later (no row written for {t} or later Mondays)")
            break
        append_rows(log, new)                       # saved incrementally, one Monday at a time
        prev = new[-1]["row_sha256"]
        written += new
        for r in new:
            print(f"logged {r['decision_utc']} {r['strategy']} {r['row_type']}: {r['decision']}"
                  f"{' (LATE)' if r['late'] == 'true' else ''}")
    return written


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        if e.code not in (None, 0):
            print(e, file=sys.stderr)
        raise
