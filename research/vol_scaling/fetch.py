"""DEV-036 data access: Coin Metrics community BTC PriceUSD (free, keyless).

  python -m research.vol_scaling.fetch

Downloads to data/dev036/raw/ (gitignored) and writes docs/dev-036-step1-access.json with
metadata only (hash, size, field presence, first/last day, gaps, CSV-vs-API equality of the
price itself). It does NOT compute any return, volatility or strategy figure.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import pathlib

from research.regime_filter.fetch import UA, get, sha256

ROOT = pathlib.Path(__file__).resolve().parents[2]
RAW = ROOT / "data/dev036/raw"
ACCESS = ROOT / "docs/dev-036-step1-access.json"
CM_CSV = "https://raw.githubusercontent.com/coinmetrics/data/master/csv/btc.csv"
CM_LICENSE = "https://raw.githubusercontent.com/coinmetrics/data/master/LICENSE"
CM_README = "https://raw.githubusercontent.com/coinmetrics/data/master/README.md"
CM_API = ("https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc"
          "&metrics=PriceUSD&frequency=1d&start_time=2009-01-01&page_size=10000")
CM_CATALOG = "https://community-api.coinmetrics.io/v4/catalog-v2/asset-metrics?assets=btc&metrics=PriceUSD"


def gaps(days: list[str]) -> list[list[str]]:
    ds = [dt.date.fromisoformat(d) for d in days]
    return [[a.isoformat(), b.isoformat()] for a, b in zip(ds, ds[1:]) if (b - a).days != 1]


def csv_prices(b: bytes) -> dict[str, float]:
    out = {}
    for r in csv.DictReader(io.StringIO(b.decode("utf-8"))):
        v = r.get("PriceUSD")
        if v not in (None, ""):
            out[r["time"][:10]] = float(v)
    return out


def api_prices(rows: list[dict]) -> dict[str, float]:
    return {r["time"][:10]: float(r["PriceUSD"]) for r in rows if r.get("PriceUSD") not in (None, "")}


def describe(p: dict[str, float]) -> dict:
    days = sorted(p)
    return {"price_days": len(days), "first_day": days[0], "last_day": days[-1], "gaps": gaps(days),
            "non_positive_days": sum(v <= 0 for v in p.values()),
            "days_2011_2016": sum("2011-01-01" <= d <= "2016-12-31" for d in days)}


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    out: dict = {"task": "DEV-036", "step": 1,
                 "checked_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                 "user_agent": UA["User-Agent"],
                 "note": "Metadata only. No return, volatility or strategy figure was computed in this step."}
    b = get(CM_CSV)
    p = RAW / "coinmetrics_btc.csv"
    p.write_bytes(b)
    head = next(csv.reader(io.StringIO(b.decode("utf-8")[:20000])))
    cp = csv_prices(b)
    out["csv"] = {"url": CM_CSV, "path": p.relative_to(ROOT).as_posix(), "bytes": len(b), "sha256": sha256(p),
                  "has_PriceUSD_column": "PriceUSD" in head, **describe(cp)}
    for key, url, name in (("licence_file", CM_LICENSE, "coinmetrics_LICENSE.txt"),
                           ("readme_file", CM_README, "coinmetrics_README.md"),
                           ("api_catalog", CM_CATALOG, "coinmetrics_api_catalog_priceusd.json")):
        bb = get(url)
        q = RAW / name
        q.write_bytes(bb)
        out[key] = {"url": url, "path": q.relative_to(ROOT).as_posix(), "bytes": len(bb), "sha256": sha256(q)}
    out["licence_text"] = (RAW / "coinmetrics_LICENSE.txt").read_text("utf-8").strip()
    rows, url, pages = [], CM_API, 0
    while url and pages < 5:
        d = json.loads(get(url))
        rows.extend(d.get("data", []))
        url, pages = d.get("next_page_url"), pages + 1
    q = RAW / "coinmetrics_api_priceusd.json"
    q.write_text(json.dumps({"url": CM_API, "fetched_utc": out["checked_utc"], "pages": pages, "data": rows}))
    ap = api_prices(rows)
    statuses = sorted({str(r.get("PriceUSD-status")) for r in rows})
    out["api"] = {"url": CM_API, "path": q.relative_to(ROOT).as_posix(), "pages": pages, "rows": len(rows),
                  "bytes": q.stat().st_size, "sha256": sha256(q), **describe(ap),
                  "status_counts": {s: sum(1 for r in rows if str(r.get("PriceUSD-status")) == s) for s in statuses}}
    common = sorted(set(cp) & set(ap))
    rel = [abs(ap[d] / cp[d] - 1) for d in common if cp[d] > 0]
    out["vintage_compare_price_only"] = {
        "common_days": len(common),
        "days_rel_diff_gt_1e-9": sum(x > 1e-9 for x in rel),
        "days_rel_diff_gt_1e-4": sum(x > 1e-4 for x in rel),
        "max_abs_rel_diff": max(rel) if rel else None}
    ACCESS.write_text(json.dumps(out, indent=1) + "\n", newline="\n")
    print(json.dumps({k: v for k, v in out.items() if k != "licence_text"}, indent=1))


if __name__ == "__main__":
    main()
