"""DEV-035 data download (free, keyless sources only) and manifest.

Usage: python -m research.funding_carry.fetch

Downloads into data/dev035/raw/ (gitignored):
  * Binance spot daily klines, BTCUSDT and ETHUSDT, monthly archives 2020-01..2026-11
  * Binance USD-M perpetual daily klines, same symbols and months
  * Binance USD-M funding-rate archives, same symbols and months
  * US Treasury "Daily Treasury Bill Rates" CSV (home.treasury.gov), one file per year 2019..2026
Every data.binance.vision file is verified against its published .CHECKSUM.
Writes docs/dev-035-data-manifest.json with the SHA-256 of every file. Computes no returns.
"""
from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import pathlib
import time
import urllib.error
import urllib.request

RAW = pathlib.Path("data/dev035/raw")
MANIFEST = pathlib.Path("docs/dev-035-data-manifest.json")
UA = {"User-Agent": "crypto-radar-research/1.0"}
BV = "https://data.binance.vision/"
TREASURY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
            "daily-treasury-rates.csv/{y}/all?type=daily_treasury_bill_rates"
            "&field_tdr_date_value={y}&page&_format=csv")
SYMBOLS = ("BTCUSDT", "ETHUSDT")
FIRST, LAST = "2020-01", "2026-11"
BILL_YEARS = range(2019, 2027)
MAX_BYTES = 100 * 1024 * 1024


def months(start: str, end: str) -> list[str]:
    """Inclusive list of YYYY-MM between start and end."""
    y, m = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    out = []
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def get(url: str, timeout: int = 90, tries: int = 4) -> bytes:
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise
            last = e
        except Exception as e:  # transient network error
            last = e
        time.sleep(2 * (i + 1))
    raise RuntimeError(f"GET failed {url}: {last!r}")


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def binance_targets() -> list[tuple[str, pathlib.Path]]:
    out = []
    for s in SYMBOLS:
        for ym in months(FIRST, LAST):
            out.append((f"data/spot/monthly/klines/{s}/1d/{s}-1d-{ym}.zip",
                        RAW / "spot_1d" / f"{s}-1d-{ym}.zip"))
            out.append((f"data/futures/um/monthly/klines/{s}/1d/{s}-1d-{ym}.zip",
                        RAW / "um_1d" / f"{s}-1d-{ym}.zip"))
            out.append((f"data/futures/um/monthly/fundingRate/{s}/{s}-fundingRate-{ym}.zip",
                        RAW / "um_funding" / f"{s}-fundingRate-{ym}.zip"))
    return out


def fetch_binance(rel: str, dest: pathlib.Path) -> dict:
    """Download a data.binance.vision zip and verify it against its .CHECKSUM."""
    try:
        expected = get(BV + rel + ".CHECKSUM").decode().split()[0].lower()
    except urllib.error.HTTPError as e:
        return {"url": BV + rel, "status": f"HTTP_{e.code}"}
    if not (dest.exists() and sha256(dest) == expected):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(get(BV + rel))
    got = sha256(dest)
    return {"url": BV + rel, "status": "VERIFIED" if got == expected else "CHECKSUM_MISMATCH",
            "published_sha256": expected}


def fetch_bills(year: int) -> tuple[pathlib.Path, dict]:
    p = RAW / "treasury_bills" / f"daily_treasury_bill_rates_{year}.csv"
    url = TREASURY.format(y=year)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(get(url))
    return p, {"url": url, "status": "DOWNLOADED"}


def main() -> None:
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    entries: dict[str, dict] = {}
    with cf.ThreadPoolExecutor(8) as ex:
        futs = {ex.submit(fetch_binance, rel, p): p for rel, p in binance_targets()}
        bills = [ex.submit(fetch_bills, y) for y in BILL_YEARS]
        for f in cf.as_completed(futs):
            entries[futs[f].as_posix()] = f.result()
        for f in bills:
            p, e = f.result()
            entries[p.as_posix()] = e
    total = 0
    for path, e in entries.items():
        fp = pathlib.Path(path)
        if fp.exists():
            e["bytes"] = fp.stat().st_size
            e["sha256"] = sha256(fp)
            total += e["bytes"]
    entries = dict(sorted(entries.items()))
    manifest = {"task": "DEV-035", "created_utc": now,
                "sources": {
                    "binance": "https://data.binance.vision/ (spot + USD-M futures monthly archives, keyless)",
                    "bill_rate": "US Treasury Daily Treasury Bill Rates CSV, home.treasury.gov (keyless); "
                                 "column '13 WEEKS COUPON EQUIVALENT'"},
                "months": [FIRST, LAST], "symbols": list(SYMBOLS),
                "bill_years": [min(BILL_YEARS), max(BILL_YEARS)],
                "total_bytes": total, "cap_bytes": MAX_BYTES, "under_cap": total <= MAX_BYTES,
                "n_files": len(entries),
                "status_counts": {s: sum(1 for e in entries.values() if e["status"] == s)
                                  for s in sorted({e["status"] for e in entries.values()})},
                "files": entries}
    MANIFEST.write_text(json.dumps(manifest, indent=1) + "\n", newline="\n")
    print(json.dumps({k: v for k, v in manifest.items() if k != "files"}, indent=1))


if __name__ == "__main__":
    main()
