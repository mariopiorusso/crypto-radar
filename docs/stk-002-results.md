# STK-002 results: several insiders buying within a month

**Date:** 2026-12-27. Offline historical simulation only: no trading, keys, capital or spending. Not investment advice.
**Realised profit or loss: none.** Plan: `docs/prereg/stk-002-plan.json` (PR-STK002-v1), committed before the run. Full
numbers: `docs/stk-002-results.json`. Code: `research/stocks_dip/insiders.py`.

## Answer

**No. FAIL.** Buying a US stock after three or more of its officers and directors bought shares within 30 days did worse than
holding an S&P 500 fund. In the deciding years, 2018 and 2019, it lost 2.3% per trade after costs, while the fund made 6.0% over
the same days. It was behind the fund in every period tested.

## Rule

At least three different officers or directors each buy $10,000 or more, with all filings inside 30 days. Buy at the close of
the next trading day and hold for 120 trading days, about six months. One definition was tested, with no variants.

## Results (run once)

| Signals from | Role | Trades | Average after costs | S&P 500 fund, same days | Difference [95% interval] |
|---|---|---|---|---|---|
| Apr 2018 to Dec 2019 | decides, not used before | 501 | −2.3% | +6.0% | −8.3 [−14.4, −3.9] |
| 2020 to 2022 | later check | 901 | +11.9% | +12.5% | −0.6 [−6.6, +6.7] |
| 2023 to Jul 2026 | later check, not unseen | 803 | +6.1% | +9.9% | −3.7 [−6.5, −1.2] |
| 2012 to 2017 | information only | 868 | +5.7% | +6.0% | −0.3 [−3.4, +3.1] |

- Criteria (a) to (e) and (g) all fail. The minimum of 100 trades (f) is met.
- Against a fund of smaller companies (IWM), the deciding window was 2.8 points behind. Company size explains much of the
  8.3-point gap, but not all of it.
- As a portfolio in the deciding window, it lost 33.5%. The S&P 500 fund made 20.3%, or 14.0% after the flat 31% tax parameter.
- Trades from late 2019 ran into the early 2020 crash. The first half of the window, up to February 2019, was also behind, by 4.5 points.
- In 2012 to 2017 the price source is missing many companies that later disappeared, which flatters the rule. It still didn't
  beat the fund.

## Checks

- **Prices:** 335 of the 501 deciding trades also have prices in a second source. The average return there is −1.4% without
  dividends, against −0.4% here with dividends, both before costs. Six trades differ by more than 10 points.
- **Missing failures:** 7% of the issuers with insider purchases in 2018 and 2019 have no prices. Missing failed companies would
  make the rule look better, not worse.
- **Outside evidence:** the publisher of the insider data also reports that copying insider purchases did not beat the S&P 500 in
  2023 to 2025.

## Limits

- The deciding window is under two years and trades overlap, so the size of the gap is uncertain. Its direction is the same in
  every period.
- Only one definition was tested. Trying others on the same years would be searching for luck.

## Rule count

37 rules since DEV-021, with 0 passes.

## Ranked next steps

1. **Stop testing stock-picking signals on free data.** Falls, insider purchases and filings have now failed.
2. **Study a simple mix of index fund, bitcoin and cash** within a set loss limit, extending DEV-038 and DEV-039, which did not
   include an index fund.
3. **News behind sharp falls** stays possible, but it would have to turn a large average shortfall into a gain.

Insider data: [Arkanum Data](https://arkanumdata.com), "US Insider Trades (SEC Form 4), 2012 to today", CC BY-NC 4.0.
