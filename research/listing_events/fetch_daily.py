"""DEV-030: Binance spot USDT 1d monthly klines (keyless, data.binance.vision), 2021-08..2026-11.

Used for (a) the event eligibility check "already trades on Binance spot USDT at the
announcement" (candle dates only, no prices) and (b) the DEV-024 top-50 universe (median
daily quote volume of the prior 30 days). Zips are parsed in memory; only
{symbol: {date: [close, quote_volume]}} is kept in data/dev030/daily.json, with each zip's
SHA-256 in data/dev030/daily_manifest.json.

Usage: python -m research.listing_events.fetch_daily
"""
from __future__ import annotations

import concurrent.futures as cf
import csv
import datetime as dt
import hashlib
import io
import json
import pathlib
import urllib.parse
import zipfile

from research.slow_strategies import core as d24
from research.slow_strategies.inventory import BV, get, months_of, s3_list

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "dev030" / "daily.json"
MANIFEST = ROOT / "data" / "dev030" / "daily_manifest.json"
FIRST_MONTH, LAST_MONTH = "2021-08", "2026-11"


def ts_to_date(ms: int) -> str:
    if ms > 10 ** 14:  # microseconds (2025+ archives)
        ms //= 1000
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).date().isoformat()


def parse_kline_zip(body: bytes) -> list[list[str]]:
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        rows = list(csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]), "utf-8")))
    return [r for r in rows if r and r[0].isdigit()]


def one(sym: str, m: str):
    rel = urllib.parse.quote(f"data/spot/monthly/klines/{sym}/1d/{sym}-1d-{m}.zip")
    st, body = get(BV + rel)
    if st != 200:
        return sym, m, None, f"HTTP_{st}"
    out = {ts_to_date(int(r[0])): [float(r[4]), float(r[7])] for r in parse_kline_zip(body)}
    return sym, m, out, hashlib.sha256(body).hexdigest()


def main() -> None:
    prefixes, _ = s3_list("data/spot/monthly/klines/")
    usdt = sorted(p.rstrip("/").rsplit("/", 1)[-1] for p in prefixes if p.rstrip("/").endswith("USDT"))
    with cf.ThreadPoolExecutor(16) as ex:
        months = dict(zip(usdt, ex.map(lambda s: months_of(s3_list(f"data/spot/monthly/klines/{s}/1d/")[1]), usdt)))
    todo = []
    excluded = {}
    for s, ms in months.items():
        if not ms:
            continue
        r = d24.exclusion_reason(s, ms[0])
        if r in ("stablecoin", "fiat", "leveraged_token"):
            excluded[s] = r
            continue
        todo += [(s, m) for m in ms if FIRST_MONTH <= m <= LAST_MONTH]
    print(len(usdt), "usdt symbols;", len(todo), "zips", flush=True)
    data: dict = {}
    files = {}
    with cf.ThreadPoolExecutor(32) as ex:
        for i, (s, m, out, h) in enumerate(ex.map(lambda t: one(*t), todo)):
            files[f"{s}/{m}"] = h
            if out:
                data.setdefault(s, {}).update(out)
            if i % 2000 == 0:
                print(i, flush=True)
    OUT.write_text(json.dumps(data))
    digest = hashlib.sha256("".join(f"{k} {v}\n" for k, v in sorted(files.items())).encode()).hexdigest()
    MANIFEST.write_text(json.dumps({"first_month": FIRST_MONTH, "last_month": LAST_MONTH, "n_zips": len(files),
                                    "n_symbols": len(data), "excluded": excluded,
                                    "first_month_by_symbol": {s: ms[0] for s, ms in months.items() if ms},
                                    "combined_sha256": digest, "files": files}, indent=0))
    print("done", len(data), digest)


if __name__ == "__main__":
    main()
