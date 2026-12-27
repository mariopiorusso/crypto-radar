"""DEV-042 step 1b: flows-only vintage comparison by year (CSV May-2026 vintage vs API Dec-2026 vintage).

  python -m research.netflow_eth.vintage

No prices or returns are read. Adds `vintage_by_year` to docs/dev-042-step1-access.json.
"""
from __future__ import annotations

import collections
import csv
import io
import json

from .fetch import ACCESS, RAW


def by_year(csv_rows: list[dict], api_rows: list[dict]) -> dict:
    c = {r["time"][:10]: r for r in csv_rows if r.get("FlowInExNtv") and r.get("FlowOutExNtv")}
    a = {r["time"][:10]: r for r in api_rows if r.get("FlowInExNtv") and r.get("FlowOutExNtv")}
    groups = collections.defaultdict(list)
    for d in sorted(set(c) & set(a)):
        ci, co = float(c[d]["FlowInExNtv"]), float(c[d]["FlowOutExNtv"])
        ai, ao = float(a[d]["FlowInExNtv"]), float(a[d]["FlowOutExNtv"])
        groups[d[:4]].append({"rel_in": abs(ai / ci - 1) if ci else 0.0, "dnf": abs((ai - ao) - (ci - co)),
                              "nf": abs(ci - co), "ai": ai, "ci": ci, "ao": ao, "co": co})
    out = {}
    for y, v in sorted(groups.items()):
        n = len(v)
        med = lambda k: sorted(x[k] for x in v)[n // 2]  # noqa: E731
        out[y] = {"days": n, "median_rel_diff_inflow": med("rel_in"), "max_rel_diff_inflow": max(x["rel_in"] for x in v),
                  "median_abs_netflow_diff_eth": med("dnf"), "median_abs_netflow_csv_eth": med("nf"),
                  "sum_inflow_api_over_csv": sum(x["ai"] for x in v) / sum(x["ci"] for x in v),
                  "sum_outflow_api_over_csv": sum(x["ao"] for x in v) / sum(x["co"] for x in v),
                  "days_netflow_differs_gt_1pct_of_median_abs_nf": sum(x["dnf"] > 0.01 * med("nf") for x in v)}
    return out


def main() -> None:
    crow = list(csv.DictReader(io.StringIO((RAW / "coinmetrics_eth.csv").read_text("utf-8"))))
    arow = json.loads((RAW / "coinmetrics_eth_flows_api.json").read_text("utf-8"))["data"]
    res = by_year(crow, arow)
    rec = json.loads(ACCESS.read_text("utf-8"))
    rec["vintage_by_year_flows_only"] = res
    ACCESS.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8", newline="\n")
    for y, v in res.items():
        print(y, v["days"], "relIn med %.4f max %.3f" % (v["median_rel_diff_inflow"], v["max_rel_diff_inflow"]),
              "|dNF| med %.0f vs |NF| med %.0f" % (v["median_abs_netflow_diff_eth"], v["median_abs_netflow_csv_eth"]),
              "in ratio %.3f out ratio %.3f" % (v["sum_inflow_api_over_csv"], v["sum_outflow_api_over_csv"]),
              "big", v["days_netflow_differs_gt_1pct_of_median_abs_nf"])


if __name__ == "__main__":
    main()
