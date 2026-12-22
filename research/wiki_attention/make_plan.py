"""Writes docs/prereg/dev-029-plan.json (+ .sha256) from the frozen mapping. Run once, before pageviews."""
from __future__ import annotations

import hashlib
import json
import pathlib

from . import mapping

ROOT = pathlib.Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs" / "prereg" / "dev-029-plan.json"
SHA = ROOT / "docs" / "prereg" / "dev-029-plan.sha256"


def build() -> dict:
    res = json.loads((ROOT / "data" / "dev029" / "mapping_resolved.json").read_text(encoding="utf-8"))
    members = json.loads((ROOT / "data" / "dev029" / "universe_members.json").read_text(encoding="utf-8"))
    table = {b: v["article"] for b, v in res["table"].items()}
    mapped = {b: a for b, a in table.items() if a}
    return {
        "id": "PR-DEV029-v1",
        "task": "DEV-029",
        "title": "N1: Wikipedia attention as a weekly rank (quiet coins) and an avoid filter, 2022-2026",
        "written_utc": "2026-12-22",
        "status": ("Pre-registered before any pageview download. Written after step 1 (API access check: one "
                   "request of 5 days of the 'Bitcoin' article in July 2015, outside every study period) and "
                   "after building the coin-to-article mapping from article titles/page metadata only. No "
                   "pageviews and no returns of any period have been computed or seen."),
        "step1_access": {
            "checked_utc": "2026-12-22",
            "endpoint": ("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/"
                         "all-access/user/<ARTICLE>/daily/<YYYYMMDD>/<YYYYMMDD>"),
            "key_required": False,
            "user_agent": mapping.UA,
            "earliest_date": "2015-07-01 (request from 2015-01-01 returned first item 2015070100)",
            "http_status": 200,
            "note": "Mapping lookup used https://en.wikipedia.org/w/api.php (action=query, redirects, pageprops); "
                    "keyless; rate-limited with HTTP 429 + Retry-After, which the client honours.",
        },
        "mapping": {
            "rule": ("Coins = every base asset that enters the DEV-024 top-50 universe on any Monday "
                     "2018-01-01..2026-11-23 (universe built by the DEV-024 volume rule only). Each base gets a "
                     "project name (research/wiki_attention/names.py, written from tickers/project names). "
                     "Candidate titles in order: name + ' (cryptocurrency)', ' (blockchain)', "
                     "' (blockchain platform)', ' (token)', ' (payment network)', ' (distributed ledger)', "
                     "' (network)', ' (platform)', ' (company)', then the bare name. Accept the first candidate "
                     "that exists on en.wikipedia after following redirects, is not a disambiguation page, whose "
                     "redirect (if any) keeps a distinctive word of the name (research/wiki_attention/mapping.py "
                     "redirect_ok), and whose final title or Wikidata short description matches the crypto "
                     "keyword regex mapping.CRYPTO_RE. The stored title is the final post-redirect title. "
                     "Otherwise UNMAPPED: excluded from both uses' attention ranking and counted."),
            "inputs_used": "article titles, redirect targets, disambiguation flag, short description; never pageviews or returns",
            "n_bases": len(table),
            "n_mapped": len(mapped),
            "n_unmapped": len(table) - len(mapped),
            "n_distinct_articles": len(set(mapped.values())),
            "shared_articles": "Several bases share an article (e.g. BCH/BCC/BCHABC, LUNA/LUNC, MATIC/POL, AAVE/LEND); each gets the same signal.",
            "frozen_table": table,
            "universe_weeks_per_base": {b: v["weeks"] for b, v in members.items()},
        },
        "pageviews": {
            "fields": "daily views, en.wikipedia, access=all-access, agent=user (excludes spiders/automated)",
            "download_range": "2017-11-01..2026-11-30 per mapped article (holdout days not downloaded until the holdout evaluation)",
            "missing_days": "A day absent from the API response counts as 0 views.",
            "storage": "data/dev029/pageviews/ (gitignored); SHA-256 of each file recorded in docs/dev-029-data-manifest.json",
        },
        "signal": {
            "definition": ("At Monday t (00:00 UTC): A = mean daily views over days t-8..t-2 (7 days); "
                           "B = mean daily views over days t-36..t-9 (the prior 28 days). attention_change = A / B."),
            "t_minus_1": ("Uses data up to day t-1 only, and in fact ends at t-2: a day's pageview count is "
                          "published by Wikimedia only after that UTC day ends, so Sunday (t-1) views are not "
                          "reliably available at Monday 00:00. Skipping t-1 removes this lookahead."),
            "defined_when": "B >= 10 views/day; otherwise the coin has no signal that week and is treated as unmapped that week.",
            "ties": "Ranked ascending by attention_change, ties broken by asset name.",
        },
        "universe_and_execution": {
            "universe": "DEV-024 rule exactly (docs/prereg/dev-024-plan.json, PR-DEV024-v1): every Monday, top 50 USDT pairs by median 30-day quote volume, eligibility, exclusions, segments.",
            "prices_and_execution": "DEV-024 simulator (research/slow_strategies/core.py simulate): trades at the Monday 00:00 price (Sunday close), weekly rebalance, drift within week, forced exits at segment ends.",
            "mapped_universe": "M_t = members of the DEV-024 universe at t whose base is mapped and whose signal is defined at t.",
            "data": "DEV-024 Binance 1d archive, every file re-verified against docs/dev-024-file-checksums.csv.",
        },
        "uses": {
            "A_quiet_long": ("Long the bottom quintile of attention_change in M_t (k = max(1, floor(|M_t|/5)), "
                             "lowest ratios), equal-weighted, Monday to Monday. Benchmark EWM = equal weight over "
                             "all of M_t. Weekly spread = weekly net return of A minus weekly net return of EWM "
                             "(both simulated with the same cost). Weeks with |M_t| = 0: both in cash."),
            "B_avoid_filter": ("Unfiltered basket EW = DEV-024 equal weight over the full top-50 universe. Filtered "
                               "basket EWF = EW minus the top quintile of attention_change in M_t (k = max(1, "
                               "floor(|M_t|/5)) highest ratios; ties by name), equal weight over the rest. "
                               "Unmapped coins stay in both baskets."),
        },
        "splits": {
            "in_sample": ["2018-01-01", "2021-12-31"],
            "test": ["2022-01-01", "2026-11-30"],
            "holdout": ["2026-12-01", "2027-02-28"],
            "week_assignment": "As DEV-024: Mondays 2018-01-01..2021-12-20 (in-sample), 2022-01-03..2026-11-23 (test), 2026-12-07..2027-02-22 (holdout, reported later, PENDING).",
            "in_sample_role": "Run once to check the code; descriptive only; nothing tuned.",
            "test_runs": "Exactly once, enforced by a lock file.",
            "halves": "Test weeks split chronologically into the first floor(n/2) weeks and the remaining weeks.",
            "years": "Calendar year of the Monday; test years 2022, 2023, 2024, 2025, 2026 (partial).",
        },
        "costs": {
            "main": 0.005,
            "sensitivity": [0.002, 0.01],
            "definition": "DEV-024: round-trip c, c/2 per unit traded (buys plus sells), entry from cash charged, no final liquidation charge.",
        },
        "statistics": {
            "bootstrap": "Circular block bootstrap of the mean weekly series, block 4 weeks, 10,000 resamples, seed 20261222.",
            "ci95": "2.5th and 97.5th percentiles of the 10,000 resampled means.",
            "p_one_sided": "(1 + #{resampled mean <= 0}) / (10000 + 1).",
            "holm": "Holm step-down across m = 2 tests in this plan: A (spread A - EWM) and B (weekly EWF - EW). Computed per cost; verdicts use 0.5%.",
            "metrics": "DEV-024 definitions (Sharpe = mean/stdev weekly * sqrt(52); max drawdown on daily NAV; CAGR on 7*weeks days). Per-year max drawdown on that year's daily NAV path.",
        },
        "pass_fail_verbatim": (
            "Judged on the test period at 0.5% cost. (a) long the bottom quintile of attention change (quiet coins) "
            "vs the equal-weight mapped universe; PASS if the weekly spread is > 0 with bootstrap 95% CI lower bound "
            "> 0, Holm-adjusted p < 0.05 across the tests in the plan, and positive in both chronological halves. "
            "(b) avoid filter: drop the top quintile of attention change from the equal-weight basket; PASS if the "
            "filtered basket's Sharpe is higher than the unfiltered basket with no deeper max drawdown, in at least "
            "3 of the 5 test years. Minimum coverage: if fewer than 15 mapped coins per week on average in the test "
            "period, the result is INCONCLUSIVE, not PASS."),
        "pass_fail_operational": {
            "coverage": "mean over test weeks of |M_t| < 15 -> both uses INCONCLUSIVE (results still reported).",
            "A": ["mean weekly spread > 0", "bootstrap CI95 lower bound > 0", "Holm-adjusted p (A) < 0.05",
                  "mean spread > 0 in the first half and in the second half"],
            "B": "count of years y in 2022..2026 with Sharpe_EWF,y > Sharpe_EW,y AND MDD_EWF,y >= MDD_EW,y (negative numbers) >= 3",
            "verdict": "PASS if all hold at 0.5% cost; else FAIL; INCONCLUSIVE overrides per coverage. 0.2% and 1.0% reported only.",
        },
        "pb1_comparison": {
            "benchmark": "docs/benchmarks/passive-default-v1.json PB1 = 100% BTCUSDT buy-and-hold over the test weeks, 0.15% per side on entry and on the final sale.",
            "beat_rule": "DEV-025: strategy net CAGR > PB1, Sharpe > PB1, max drawdown no deeper than PB1, and Sharpe above PB1 in >= 3 of the 5 test years; strategy at 0.5% cost.",
            "tax": "Only tax case a (no tax) is computed here; cases b and c are not computed, so a 'beats PB1' result is provisional.",
            "compared": "Use A basket and use B filtered basket EWF.",
            "label": "A use that PASSES but does not beat PB1 is a 'filter candidate only, not a strategy'.",
        },
        "holdout": "2026-12..2027-02 reported later; status PENDING in this run.",
        "nothing_tuned": True,
    }


def main() -> None:
    if PLAN.exists():
        raise SystemExit("plan already exists; frozen")
    text = json.dumps(build(), indent=1, ensure_ascii=False) + "\n"
    PLAN.write_bytes(text.encode("utf-8"))
    digest = hashlib.sha256(PLAN.read_bytes()).hexdigest()
    SHA.write_text(f"{digest}  dev-029-plan.json\n", encoding="utf-8", newline="\n")
    print(digest)


if __name__ == "__main__":
    main()
