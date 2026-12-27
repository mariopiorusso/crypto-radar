# STK-001 amendment 1

Written after the development run (2020-2022) and **before** the test run (2023 onwards). It can only make a pass harder.

- **Why:** in development, S1 and S2 had bootstrap p-values below 0.001 while their 95% intervals still included zero.
  One month, March 2020, holds a large share of the trades, which skews the resampled averages and makes the centred
  p-value too optimistic.
- **Change:** criterion (a) also requires the lower end of the 95% interval of the mean excess to be above zero.
- **Unchanged:** rules, data, windows, costs, holding period, seed and every other criterion.
