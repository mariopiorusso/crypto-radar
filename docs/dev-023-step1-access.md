# DEV-023 step 1: data access check

Checked 2026-12-14T13:24:17Z with `python -m research.regime_filter.access_check`
(plain HTTPS GET, no API key, no account, nothing paid). Raw output: `data/dev023/access_check.json` (gitignored).

| Source | Endpoint | HTTP | Key / payment | History |
|---|---|---|---|---|
| Crypto Fear & Greed (alternative.me) | `https://api.alternative.me/fng/?limit=0&format=json` | 200 | none | 3,235 daily rows, 2018-02-01 to 2026-12-14 (305 KB) |
| DefiLlama stablecoin supply | `https://stablecoins.llama.fi/stablecoincharts/all` | 200 | none | 3,303 daily rows, 2017-11-29 to 2026-12-14 (1.4 MB); fields `totalCirculatingUSD`, `totalCirculating`, ... |

Verdict: **both free and keyless; history covers the 2019-2022 development and 2023-2026-11 test periods.** Step 1 not BLOCKED.

## Coverage gap found for R2 (blocks the plan as written)

The task names the DEV-021 files as the source for BTCUSDT funding/OI. The DEV-021 downloads
(`dev-021-a1/data/dev021/dl/um_fundingRate/BTCUSDT/`, also `um_metrics`) cover only **2023-12 to 2026-11**
(dev-021-a2 has no earlier funding files). R2 (7-day mean funding in the top decile of the trailing 365 days) therefore cannot be computed for:

- the whole 2019-2022 development period, and
- 2023-01 to 2023-11 of the test period, plus a lookback that starts no earlier than 2022-01 (365 + 7 days).

The DEV-021 5m klines also start 2023-11, so a daily BTC price series for 2019-2023 is not in DEV-021 either.

Free, keyless sources that would close the gap (probed on the same date):

| Probe | HTTP |
|---|---|
| `data.binance.vision` um monthly fundingRate BTCUSDT 2019-09 | 404 (perpetual launched 2019-09-10; the monthly files start later) |
| `data.binance.vision` um monthly fundingRate BTCUSDT 2020-01 | 200 |
| `data.binance.vision` um monthly fundingRate BTCUSDT 2023-11 | 200 |
| `fapi.binance.com/fapi/v1/fundingRate` (first record) | 200, first funding 2019-09-10 |
| `data.binance.vision` spot monthly klines BTCUSDT 1d 2018-01 | 200 |

No test-period or development-period computation has been done. The pre-registered plan has not been written yet,
because the R2 data source and BTC price source must be settled first (owner clarification raised).
