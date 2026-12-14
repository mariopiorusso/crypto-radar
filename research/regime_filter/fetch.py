"""DEV-023 data download (free, keyless sources only) and manifest.

Usage: python -m research.regime_filter.fetch [--dev021 PATH_TO_dev021_DIR]

Writes raw files under data/dev023/raw/ (gitignored) and docs/dev-023-data-manifest.json
(SHA-256 of every file). Binance archive files are checked against their published .CHECKSUM.
Files already present and verified are not downloaded again.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import shutil
import time
import urllib.error
import urllib.request

RAW = pathlib.Path("data/dev023/raw")
MANIFEST = pathlib.Path("docs/dev-023-data-manifest.json")
DEFAULT_DEV021 = pathlib.Path(
    "C:/crypto-radar-worker/orchestration_worker/workspaces/dev-021-a1/data/dev021")
UA = {"User-Agent": "crypto-radar-research/1.0"}
BV = "https://data.binance.vision/"
FNG_URL = "https://api.alternative.me/fng/?limit=0&format=json"
LLAMA_URL = "https://stablecoins.llama.fi/stablecoincharts/all"
FAPI = "https://fapi.binance.com/fapi/v1/fundingRate"
MAX_BYTES = 50 * 1024 * 1024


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


def get(url: str, timeout: int = 60, tries: int = 3) -> bytes:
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


def fetch_binance(rel: str, dest: pathlib.Path) -> dict:
    """Download a data.binance.vision zip and verify it against its .CHECKSUM."""
    expected = get(BV + rel + ".CHECKSUM").decode().split()[0].lower()
    if not (dest.exists() and sha256(dest) == expected):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(get(BV + rel))
    got = sha256(dest)
    return {"url": BV + rel, "status": "VERIFIED" if got == expected else "CHECKSUM_MISMATCH",
            "published_sha256": expected}


def fetch_fapi_2019(dest: pathlib.Path) -> dict:
    start = int(dt.datetime(2019, 9, 1, tzinfo=dt.timezone.utc).timestamp() * 1000)
    end = int(dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc).timestamp() * 1000) - 1
    url = f"{FAPI}?symbol=BTCUSDT&startTime={start}&endTime={end}&limit=1000"
    rows = json.loads(get(url))
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(rows))
    return {"url": url, "status": "DOWNLOADED", "rows": len(rows)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev021", type=pathlib.Path, default=DEFAULT_DEV021)
    a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    entries: dict[str, dict] = {}

    for name, url in (("fear_greed.json", FNG_URL), ("stablecoincharts_all.json", LLAMA_URL)):
        p = RAW / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(get(url))
        entries[str(p.as_posix())] = {"url": url, "status": "DOWNLOADED"}

    for ym in months("2018-01", "2026-11"):
        rel = f"data/spot/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-{ym}.zip"
        p = RAW / "spot_1d" / f"BTCUSDT-1d-{ym}.zip"
        entries[p.as_posix()] = fetch_binance(rel, p)

    p = RAW / "funding_fapi" / "BTCUSDT-funding-2019.json"
    entries[p.as_posix()] = fetch_fapi_2019(p)

    for ym in months("2020-01", "2023-11"):
        rel = f"data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-{ym}.zip"
        p = RAW / "funding_bv" / f"BTCUSDT-fundingRate-{ym}.zip"
        entries[p.as_posix()] = fetch_binance(rel, p)

    src_dir = a.dev021 / "dl" / "um_fundingRate" / "BTCUSDT"
    for ym in months("2023-12", "2026-11"):
        src = src_dir / f"BTCUSDT-fundingRate-{ym}.zip"
        p = RAW / "funding_dev021" / src.name
        p.parent.mkdir(parents=True, exist_ok=True)
        if src.exists():
            shutil.copyfile(src, p)  # read-only use of the DEV-021 file
            entries[p.as_posix()] = {"source": src.as_posix(), "status": "COPIED_FROM_DEV021",
                                     "source_sha256": sha256(src)}
        else:
            entries[p.as_posix()] = {"source": src.as_posix(), "status": "MISSING"}

    total = 0
    for path, e in entries.items():
        fp = pathlib.Path(path)
        if fp.exists():
            e["bytes"] = fp.stat().st_size
            e["sha256"] = sha256(fp)
            total += e["bytes"]
    manifest = {"task": "DEV-023", "plan": "docs/prereg/dev-023-plan.json", "created_utc": now,
                "total_bytes": total, "cap_bytes": MAX_BYTES, "under_cap": total <= MAX_BYTES,
                "n_files": len(entries),
                "status_counts": {s: sum(1 for e in entries.values() if e["status"] == s)
                                  for s in sorted({e["status"] for e in entries.values()})},
                "files": entries}
    MANIFEST.write_text(json.dumps(manifest, indent=1) + "\n", newline="\n")
    print(json.dumps({k: v for k, v in manifest.items() if k != "files"}, indent=1))


if __name__ == "__main__":
    main()
