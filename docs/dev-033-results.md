# DEV-033 (N6): scanner alert count as a volatility forecast and a BTC half-exposure rule

**Plan:** `docs/prereg/dev-033-plan.json` (PR-DEV033-v1). SHA-256 (LF-normalised)
`f86061ec1509f4f2299cdd3c1e6726c6bf2189c84728b238ea1296ecb011d807`. It was committed in `ad2c5ba` before any
computation related alerts to volatility or returns. The only earlier output was the step-1 alert counts and scan
coverage (`docs/dev-033-step1-alert-counts.json`). No rule was changed after that commit.

**Short answer:** No. Over about 11 weeks of history, adding the alert count from day t-1 made the out-of-sample
forecast of BTC's day-t volatility **worse** than the 1/7/30-day realised-volatility baseline. The 95% interval
lies entirely on the "worse" side. The plan's decision rule therefore says **drop the forward test**. The
evaluator is built and dry-run tested anyway, so the owner can still choose to run it.

> **Label:** DESCRIPTIVE ONLY. This uses about 11 weeks of scanner history (alert days 2026-09-22 to 2026-12-08,
> 61 usable forecast rows, 21 test days). That is far too short for a financial verdict.

## 1. Data, alert counts and outages

- Source: the CRADAR-SNAPSHOT-002 work dir (cutoff 2026-12-09T16:24:31Z), read-only. It has `episodes.json`
  (1,053 research episodes) and `paths.pkl` (a scanner price for each coin on every ~5-minute scan). Nothing was
  downloaded, and no snapshot data is committed.
- Alert count A(d) = episodes whose first market anomaly falls on UTC day d, plus episodes whose first news event
  falls on day d. Over the 78 alert days: mean 20.6 a day, median 16, range 2 to 63.
- Outages: a day is an outage if bitcoin was priced in fewer than 20 distinct UTC hours (bitcoin is priced on
  every scan). On an outage day the count is **missing, not zero**. Two days were flagged:
  - **2026-09-29**: only 5 hours covered and 0 alerts. The scanner was down (a gap of about 21 h ran into
    09-30); it was not a quiet day. Counting it as zero would have put a false "calm" day into the series.
  - 2026-12-09: the snapshot cutoff falls on this day, so it is incomplete and excluded.
  - All other 76 days had 24/24 hours covered.

## 2. Descriptive result: out-of-sample error of the log-RV forecast

Method (as in the plan): target log RV(t), where RV is from hourly returns. The baseline is HAR with log RV(t-1),
log mean RV over t-7..t-1 and log mean RV over t-30..t-1. The augmented model adds log(1 + A(t-1)). Both models
were fitted once by OLS on the first two-thirds of the rows (2026-10-09 to 11-17, 40 rows) and scored on the last
third (2026-11-18 to 12-08, 21 rows). The interval is a moving-block bootstrap of the mean loss difference (blocks
of 5 days, 2,000 resamples, seed 33).

| Asset | MSE baseline | MSE + alerts | Ratio | Mean loss diff (aug − base) | 95% CI | Improves? |
|---|---|---|---|---|---|---|
| **BTC** (decides) | 0.496 | 0.603 | 1.215 | +0.107 | [+0.030, +0.188] | **No, worse** |
| EW50 (supporting) | 1.572 | 1.634 | 1.039 | +0.062 | [+0.017, +0.122] | No, worse |

Context, not part of the decision rule:
- In the training rows the alert coefficient is positive for BTC (+0.22 on log(1+A)) and about zero for EW50
  (−0.015). Across all rows, A(t-1) correlates only weakly with log RV(t) (BTC 0.06, EW50 0.11). Its correlation
  with the HAR residual is also weak (0.18 and 0.10). Whatever volatility signal the alerts carry, recent realised
  volatility already contains most of it. The rest did not hold up out of sample.
- The models are fragile: 40 training rows, and the RV30 coefficient is negative. A longer history could change
  the numbers. That is the reason the plan made the forward test conditional, not a reason to rerun it with
  different settings now.
- **Limitation of the EW50 basket (rule frozen in the plan):** the plan's stablecoin filter did not catch several
  stable or yield tokens in the coverage-ranked basket, such as `gho`, `global-dollar`, `hashnote-usyc` and
  `ondo-us-dollar-yield`. They damp the basket's volatility. EW50 was only supporting evidence; the BTC result,
  which decides, is unaffected.

## 3. Decision on the forward test

Plan rule: *if BTC shows no improvement, recommend dropping the forward test.* BTC shows no improvement; the
alerts made the forecast significantly worse on the test days. **Recommendation: drop the ALERT-HALF forward
test.** Running it would mostly measure BTC's path, not the scanner's value. Criterion C3 (beating the free
VOL-HALF rule) is also unlikely to pass when the alerts add nothing beyond realised volatility.

### Dry-run illustration on the snapshot history (not a test)

`docs/dev-033-dryrun-snapshot002.json` runs `--dry-run --start 2026-10-01` over the 69 historical days at 0.2%
cost. ALERT-HALF needs 40 days of alert history, so it was active only from November, with 5 half-exposure days.
VOL-HALF had 23. BTC fell about 43% in this window.

| | Sharpe | Max drawdown | Total return |
|---|---|---|---|
| BTC hold | −4.86 | −50.3% | −43.5% |
| ALERT-HALF | −5.04 | −46.8% | −39.4% |
| VOL-HALF | −5.28 | −40.9% | −35.8% |

All three criteria fail in this illustration. VOL-HALF, the free price-based rule, cut the drawdown more than
ALERT-HALF. This only shows that the evaluator works; it is not evidence.

## 4. Forward evaluator (in case the owner runs it anyway)

- Script: `scripts/dev033_evaluate.py`. It recomputes the plan's SHA-256 and **refuses (exit 2) if the plan
  differs**. It also refuses `--start` outside dry-run mode.
- Forward period: from **2026-12-27**. It needs at least 182 forward days with a BTC return, and no more than 20%
  outage days; otherwise the verdict is INSUFFICIENT_DATA.
- **Earliest evaluation date: 2027-06-28**, with a snapshot whose cutoff is after 2027-06-27 23:59 UTC. The work
  dir must have the snapshot-002 format (`episodes.json` and `paths.pkl` from
  `research/cradar_snapshot_002/load_prices.py`).
- **Command:** `python scripts/dev033_evaluate.py <later_snapshot_workdir> --out docs/dev-033-forward-results.json`
- It is **not scheduled**. No task, cron job or collector was created.
- Verbatim criteria (plan): PASS if, at 0.2% cost, (C1) Sharpe(ALERT-HALF) > Sharpe(BTC hold), (C2)
  |MDD(ALERT-HALF)| ≤ 0.9·|MDD(BTC hold)|, and (C3) Sharpe(ALERT-HALF) > Sharpe(VOL-HALF) and
  |MDD(ALERT-HALF)| ≤ |MDD(VOL-HALF)|. Otherwise FAIL. 0.5% cost is reported only.

## 5. Reproduce

```
python -m research.vol_alerts.step1 %CRADAR_SNAP002_WORKDIR%      # step-1 counts/outages
python -m research.vol_alerts.run   %CRADAR_SNAP002_WORKDIR%      # descriptive (writes docs/dev-033-descriptive.json)
python scripts/dev033_evaluate.py   %CRADAR_SNAP002_WORKDIR% --dry-run --start 2026-10-01
python -m unittest tests.test_dev033_vol_alerts                   # 18 tests, incl. gated snapshot-002 reproduction
```

The code is stdlib only, because pandas is not installed in the worker Python. Files: `research/vol_alerts/`
(`core.py`, `series.py`, `step1.py`, `run.py`), `scripts/dev033_evaluate.py` and `tests/test_dev033_vol_alerts.py`.

## 6. Ranked next steps

1. **Close N6 as "no added value for risk sizing"** and do not start the forward test. The scanner's volatility
   signal seems to be largely what realised volatility already says. (No cost.)
2. **If a volatility overlay is still wanted, use the free price-based VOL-HALF rule.** Pre-register it on its
   own against BTC hold, on long public daily data from 2018 on, not on 11 weeks. It needs no scanner. (One small
   worker run.)
3. **Optional cheap recheck in mid-2027:** rerun `python -m research.vol_alerts.run` unchanged on a later snapshot
   with ≥ 9 months of alerts. Treat it as a descriptive update only. Reopen N6 only if BTC then shows a clear
   improvement under the same rule. (No new code.)
4. **Owner choice:** run the forward evaluator on 2027-06-28 anyway. It is already built and costs nothing, but
   the expected information is low.
