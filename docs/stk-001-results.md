# STK-001 results: buying sharp stock falls that company insiders buy

**Date:** 2026-12-27. Offline historical simulation only: no trading, keys, capital or spending. Not investment advice.
**Realised profit or loss: none.** Plan: `docs/prereg/stk-001-plan.json` (PR-STK001-v1) and
`docs/prereg/stk-001-amendment-1.md`, both committed before the test run. Full numbers: `docs/stk-001-results.json` and
`docs/stk-001-dev-results.json`. Code: `research/stocks_dip/`.

## Answer

1. **No.** Buying a US stock after a one-day fall of 15% or more, once an officer or director had bought too, did worse
   than an S&P 500 fund. Over 60 trading days it made 2.2% after costs, and the fund made 5.1% over the same days.
2. **Insider buying helped, but not enough.** Falls without an insider purchase did worse still: 8.0 points behind the
   fund, against 2.9 points behind with one. This comparison was not a pass/fail rule.
3. **Falls with no company filing were the worst to buy**, 11.6 points behind the fund.

## Test, events from January 2023 to September 2026 (run once)

| Rule | Trades | Average after costs | S&P 500 fund, same days | Difference [95% interval] | Holm p | Verdict |
|---|---|---|---|---|---|---|
| S1 any fall, insider buys | 624 | +2.2% | +5.1% | −2.9 [−6.5, +0.4] | 1.0 | **FAIL** |
| S2 no filing, insider buys | 95 | −0.5% | +5.7% | −6.2 [−14.7, +4.2] | 1.0 | **INCONCLUSIVE** (needs 100) |
| S3 earnings fall, insider buys | 461 | +4.0% | +5.2% | −1.2 [−5.3, +3.0] | 1.0 | **FAIL** |
| S4 no filing, no insider condition | 1,285 | −6.3% | +5.3% | −11.6 [−19.1, −4.1] | 1.0 | **FAIL** |

- S1, S3 and S4 fail every criterion from (a) to (e).
- Against a fund of smaller companies (IWM), S1 was 2.3 points behind, so company size does not explain the result.
- S1 as a portfolio made 12.9% in total, or 8.9% after the flat 31% tax parameter. The S&P 500 fund made 92.7%, or 64.0%
  after tax. The portfolio's deepest loss was 37.4%, against 18.8% for the fund.
- Holding for 20 or 120 trading days did not beat the fund for any of the four rules.

## Development, 2020 to 2022 (code check, no verdict)

S1 was 12.4 points ahead of the fund on 690 trades. Without February to April 2020 it was 2.5 points behind on 342 trades.
The gain came from one market crash, which is one event and not evidence of a repeatable edge.

## Checks

- **Prices:** for 616 of the 624 S1 trades, a second price source gives an average return of 2.7% before costs, against 2.9%
  here. Two trades differ by more than 10 points. The same check on 1,243 S4 trades gives −5.4% in both.
- **Extreme days:** leaving out trades with a daily move beyond −60% or +150% changes S1 to −2.7 and S4 to −10.5 points.
- **Final losses:** 3 S1 trades and 25 S4 trades ended early because the stock stopped trading. The plan's rule set the last return.

## Limits

- News articles were not used. "No filing" means no 8-K, not that there was no news.
- One period, 2023 to 2026, in which the index rose strongly. Large companies led it.
- The price source leaves out some small companies, mostly over-the-counter. It states no licence, so raw prices are not
  included here.
- S1 and S3 overlap, and trades cluster in time. The interval resamples blocks of three months to allow for this.

## Rule count

This adds 4 rules to the project's count: 36 since DEV-021, with 0 passes.

## Ranked next steps

1. **Test insider buying on its own**, without needing a fall first, for example several insiders buying within a month. The
   data and most of the code are ready. It needs a new plan, because these years have now been used once for S1 to S4.
2. **Check the news behind 200 falls.** It now has to turn an average 8-point shortfall into a gain, so it is less promising.
3. **Do not retune this rule** on the same years: fall size, holding period and purchase size stay as they are.

## Reproduce

Input locations and file names are in `research/stocks_dip/run.py`; sources are in the plan.

```
python -m unittest tests.test_stk001_stocks_dip
python -m research.stocks_dip.run build --data DIR
python -m research.stocks_dip.run test --data DIR --out FILE
```
