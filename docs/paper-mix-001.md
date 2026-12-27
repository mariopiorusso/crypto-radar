# PAPER-MIX-001: forward paper test of the fund / bitcoin / cash mix

**Simulated money only.** The tracker reads public prices and writes text files. It cannot place orders and is separate from the scanner.

- **Plan:** `docs/prereg/paper-mix-001-plan.json`, written on 27 December 2026, before the first price (the close of 31 December 2026).
- **Portfolios:** 30% S&P 500 fund / 10% bitcoin / 60% cash, next to 15% bitcoin / 85% cash, the fund alone, and cash alone. Each starts with an invented EUR 10,000.
- **Rule for 30/10/60:** every four weeks, trade back to target only if the fund is outside 20-40% or bitcoin is outside 5-15%. The trade uses the next session's close, so it never uses a price from before the decision.
- **Costs:** 0.15% of each trade. Cash earns an assumed 2% a year. Tax uses the MIX-001 rates, with no allowances.
- **Review:** 2 July 2027. It judges whether the process works. Six months cannot show that one mix is better.

## Run it

    python research/paper_mix/tracker.py --dir <folder>

`prices.csv` in that folder is append-only and `report.md` is rebuilt from it each time. `--offline` rebuilds the report without downloading. The run stops and records nothing if prices are missing, incomplete or impossible.

## Check on past prices (not a result)

The same code was replayed on 12 January 2024 to 18 December 2026, 737 trading days. A separate calculation that counts fund and bitcoin units gave the same final value for the 30/10/60 mix (EUR 12,681.30, two trades, largest fall 9.8%). These were good years for both assets, so the figure says nothing about the future.

## Limits

- SPY and IBIT stand in for a European S&P 500 fund and for bitcoin itself. Their prices are taken at the US close.
- The free price service is slow and sometimes returns partial answers, which the tracker refuses. Exchange rates arrive about a week late, so reports lag by a similar amount.
