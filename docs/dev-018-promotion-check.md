# DEV-018: Promotion check for a forward collector: NOT APPLICABLE

**Decision, 12 December 2026:** DEV-018 does **not** proceed. Instruction 1 says to build a forward
collector only if DEV-019 lists at least one `NEEDS_FORWARD_COLLECTION` input that a DEV-020 hypothesis
requires. No DEV-020 hypothesis requires one. So this change adds **no collector code, no gate checklist for a
new venue and no activation plan**: there is nothing to activate. Nothing was collected and no network call
was made. No scanner, scoring, alert, trading, deployment or snapshot-workflow file changed.

## Inputs checked

| Source | Version read |
|---|---|
| DEV-019 classification | `docs/dev-019-derivatives-history-inventory.md`, "Input classification" (main `3073014`) |
| DEV-020 plan | `docs/prereg/dev-020-plan.json`, SHA-256 `0b952856032646bc0ca6313bbcf2e7bc53e6c28655bf9f9fe15e7a26d8cbf6bb` (recomputed; matches `dev-020-plan.sha256`) |
| DEV-014 gate checklist | `docs/dev-014-coinbase-feasibility.md` (only relevant if a venue had to be chosen) |

## DEV-019 inputs classed NEEDS_FORWARD_COLLECTION

1. **Liquidations, USD-M (all venues checked)**: `NEEDS_FORWARD_COLLECTION`, "which is not authorized".
2. **Open interest for the 8 Bybit/OKX-only perps**: `UNAVAILABLE` as files, so
   `NEEDS_FORWARD_COLLECTION` *or* a separately approved REST backfill.

(Funding for the same 8 coins is `UNAVAILABLE`, with forward collection named only as one option in the
summary.)

## What the DEV-020 hypotheses require

The plan's universe is the 73 coins with `binance_um_status = MAPPED` and `stablecoin != 1`. Its only data
source is "Binance USD-M perpetuals, data.binance.vision public files only". The Bybit/OKX-only coins are
**outside** the universe by construction.

| Hypothesis | Inputs (plan `features`) | DEV-019 class | Needs forward collection? |
|---|---|---|---|
| H1 `H1_funding_neg_extreme` | `fundingRate` (F8) | AVAILABLE_HISTORY | No |
| H2 `H2_oi_price_up` | `metrics` OI + Pm (5 min) | AVAILABLE_HISTORY | No |
| H3 `H3_large_taker_buy` | `aggTrades` (T, LTP24, N) | AVAILABLE_HISTORY (download size needs owner approval; not a collection issue) | No |
| H4 `H4_top3_72h_gainer` | 5m klines (P, R72) | price history | No |
| H5 `H5_flow_and_position` | H1/H2/H3 inputs | as above | No |

No hypothesis uses liquidations, and none uses a Bybit/OKX open-interest or funding series. **The promotion
condition is not met.**

## Consequences

- **AC-01:** Promotion condition checked and documented: not met. There is no venue to choose, so the
  DEV-014 gate checklist (identity, rights, retention, limits, continuity, approval) is not applied to a new
  venue. The DEV-014 Coinbase gates stay UNKNOWN, and its no-go stands.
- **AC-02 / AC-03:** Not applicable. No collector was written, so there are no offline fixture tests and no
  activation/rollback plan. No live collection was authorized or attempted.
- The open DEV-020 data question is the **H3/H5 aggTrades download budget** (about 100–250 GB). That needs an
  owner decision before DEV-021. Forward collection would not help: aggTrades history already exists.

## What would reopen DEV-018

A **new pre-registered plan version** (DEV-020 v2 or a new task) with a hypothesis that needs either of:

- liquidations, for example a liquidation-cascade reversal rule; or
- funding or OI for coins that have only a Bybit or OKX perpetual.

If that happens, re-run this check first. Then pick the venue from DEV-019 evidence, apply the six DEV-014
gates to that venue, and build the bounded, disabled-by-default collector this task describes. Note DEV-019's
caveat: Binance's liquidation stream is a 1000 ms snapshot, so it is not a complete liquidation record. Any
liquidation hypothesis would have to be written for that limitation.
