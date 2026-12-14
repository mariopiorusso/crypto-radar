"""Step 1 of DEV-023: confirm free, keyless access and history depth.

Writes data/dev023/access_check.json. No API key, no sign-up, plain GET requests.
Usage: python -m research.regime_filter.access_check
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import urllib.error
import urllib.request

OUT = pathlib.Path("data/dev023/access_check.json")
UA = {"User-Agent": "crypto-radar-research/1.0"}

SOURCES = {
    "fear_greed": "https://api.alternative.me/fng/?limit=0&format=json",
    "defillama_stablecoins": "https://stablecoins.llama.fi/stablecoincharts/all",
}
# Binance public data (keyless): probe early funding coverage and spot daily klines.
PROBES = {
    "binance_um_funding_2019_09": "https://data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2019-09.zip",
    "binance_um_funding_2020_01": "https://data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2020-01.zip",
    "binance_um_funding_2023_11": "https://data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2023-11.zip",
    "binance_fapi_funding_first": "https://fapi.binance.com/fapi/v1/fundingRate?symbol=BTCUSDT&startTime=1546300800000&limit=3",
    "binance_spot_1d_2018_01": "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-2018-01.zip",
}


def get(url: str, timeout: int = 60) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:500]
    except Exception as e:  # network error: record, do not crash
        return -1, repr(e).encode()


def _day(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).date().isoformat()


def main() -> None:
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    out: dict = {"checked_at_utc": now, "sources": {}, "probes": {}}

    st, body = get(SOURCES["fear_greed"])
    fg = {"url": SOURCES["fear_greed"], "http_status": st, "bytes": len(body), "key_required": False}
    if st == 200:
        data = json.loads(body)["data"]
        ts = sorted(int(d["timestamp"]) for d in data)
        fg.update(rows=len(ts), first_utc=_day(ts[0]), last_utc=_day(ts[-1]))
    out["sources"]["fear_greed"] = fg

    st, body = get(SOURCES["defillama_stablecoins"])
    dl = {"url": SOURCES["defillama_stablecoins"], "http_status": st, "bytes": len(body), "key_required": False}
    if st == 200:
        data = json.loads(body)
        ts = sorted(int(d["date"]) for d in data)
        dl.update(rows=len(ts), first_utc=_day(ts[0]), last_utc=_day(ts[-1]),
                  sample_keys=sorted(data[-1].keys()))
    out["sources"]["defillama_stablecoins"] = dl

    for name, url in PROBES.items():
        st, body = get(url)
        rec = {"url": url, "http_status": st, "bytes": len(body)}
        if "fapi" in url:
            rec["head"] = body[:300].decode("latin-1")
        out["probes"][name] = rec

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
