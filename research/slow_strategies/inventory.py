"""Step 1 of DEV-024: keyless access check and archive inventory of Binance spot 1d klines.

Plain GET requests only (no key, no sign-up). Lists every symbol under
data/spot/monthly/klines/ in the public data.binance.vision bucket, keeps the USDT
quote pairs, lists the 1d monthly files of each, and compares with the live (keyless)
exchangeInfo endpoint to count pairs that are in the archive but no longer trading.

Writes data/dev024/inventory.json (full per-symbol month lists, used by fetch.py) and
docs/dev-024-step1-access.json (summary).
Usage: python -m research.slow_strategies.inventory
"""
from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import json
import pathlib
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "dev024" / "inventory.json"
SUMMARY = ROOT / "docs" / "dev-024-step1-access.json"
UA = {"User-Agent": "crypto-radar-research/1.0"}
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
BV = "https://data.binance.vision/"
EXINFO = ("https://data-api.binance.vision/api/v3/exchangeInfo",
          "https://api.binance.com/api/v3/exchangeInfo")
NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"
MONTH_RE = re.compile(r"-1d-(\d{4}-\d{2})\.zip$")


def get(url: str, timeout: int = 60, tries: int = 4) -> tuple[int, bytes]:
    last: object = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 451):
                return e.code, e.read()[:500]
            last = e
        except Exception as e:  # transient network error
            last = e
        time.sleep(1.5 * (i + 1))
    return -1, repr(last).encode()


def s3_list(prefix: str) -> tuple[list[str], list[str]]:
    """All (common prefixes, keys) under prefix, following pagination."""
    prefixes, keys, marker = [], [], ""
    while True:
        q = urllib.parse.urlencode({"delimiter": "/", "prefix": prefix, "marker": marker})
        st, body = get(f"{S3}?{q}")
        if st != 200:
            raise RuntimeError(f"listing {prefix} failed: {st} {body[:200]!r}")
        root = ET.fromstring(body)
        prefixes += [e.text for e in root.iter(NS + "Prefix") if e.text != prefix and e.text]
        keys += [e.text for e in root.iter(NS + "Key")]
        if root.findtext(NS + "IsTruncated") != "true":
            return prefixes, keys
        marker = root.findtext(NS + "NextMarker") or (keys[-1] if keys else prefixes[-1])


def months_of(keys: list[str]) -> list[str]:
    return sorted({m.group(1) for k in keys if (m := MONTH_RE.search(k))})


def main() -> None:
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    prefixes, _ = s3_list("data/spot/monthly/klines/")
    symbols = sorted(p.rstrip("/").rsplit("/", 1)[-1] for p in prefixes)
    usdt = [s for s in symbols if s.endswith("USDT")]
    print(f"{len(symbols)} spot symbols in archive, {len(usdt)} USDT", flush=True)

    def one(sym: str):
        _, keys = s3_list(f"data/spot/monthly/klines/{sym}/1d/")
        return sym, months_of(keys)

    per: dict[str, list[str]] = {}
    with cf.ThreadPoolExecutor(16) as ex:
        for i, (sym, ms) in enumerate(ex.map(one, usdt)):
            per[sym] = ms
            if i % 100 == 0:
                print(i, sym, len(ms), flush=True)

    live: dict[str, str] = {}
    ex_src = None
    for url in EXINFO:
        st, body = get(url)
        if st == 200:
            live = {s["symbol"]: s["status"] for s in json.loads(body)["symbols"]}
            ex_src = url
            break
    with_1d = {s: m for s, m in per.items() if m}
    trading = {s for s, st in live.items() if st == "TRADING"}
    not_trading = sorted(s for s in with_1d if s not in trading)
    last_month = max(m[-1] for m in with_1d.values())
    ended_early = sorted(s for s, m in with_1d.items() if m[-1] < last_month)
    first = min(m[0] for m in with_1d.values())

    probe_rel = f"data/spot/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-{first}.zip"
    st_zip, body_zip = get(BV + probe_rel)
    st_ck, body_ck = get(BV + probe_rel + ".CHECKSUM")
    summary = {
        "task": "DEV-024", "step": 1, "checked_at_utc": now, "key_required": False,
        "payment_or_signup_required": False,
        "listing_endpoint": S3 + "?delimiter=/&prefix=data/spot/monthly/klines/",
        "probe": {"url": BV + probe_rel, "http_status": st_zip, "bytes": len(body_zip),
                  "checksum_http_status": st_ck, "checksum_text": body_ck.decode("latin-1")[:120]},
        "n_spot_symbols_in_archive": len(symbols), "n_usdt_symbols_in_archive": len(usdt),
        "n_usdt_with_1d_monthly": len(with_1d), "earliest_month": first, "latest_month": last_month,
        "btcusdt_first_month": per.get("BTCUSDT", [None])[0],
        "exchange_info_source": ex_src, "n_live_usdt_trading": len([s for s in trading if s.endswith("USDT")]),
        "n_usdt_in_archive_not_trading_now": len(not_trading) if ex_src else None,
        "n_usdt_last_file_before_latest_month": len(ended_early),
        "total_1d_monthly_files_usdt": sum(len(m) for m in with_1d.values()),
        "definition": ("delisted = USDT pair with 1d monthly files in the archive whose status in the "
                       "live keyless exchangeInfo is not TRADING (or which is absent from it); the "
                       "second count uses 'last monthly file earlier than the latest month'"),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"checked_at_utc": now, "months": with_1d,
                               "live_status": {s: live.get(s) for s in with_1d}}, indent=0))
    SUMMARY.write_text(json.dumps(summary, indent=1) + "\n", newline="\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
