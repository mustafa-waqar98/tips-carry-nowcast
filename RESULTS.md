# RESULTS

Everything below is produced by the code in this repo (`python run_all.py`). The numbers are copied from `outputs/`.

## 1. Nowcast track record (real time, out of sample)

**Setup**
- Nowcast made the day before each CPI release, from ALFRED vintages and indicator data dated on or before that day.
- Scored against the first print.
- Scoring window: Oct 2015 to Nov 2026, 131 months. October and November 2025 are excluded: October 2025 CPI was never published.
- Source: `outputs/nowcast_eval_summary.csv`.

| Series | Model | RMSE (pp) | MAE | Rounded-print hit | Brier | 68% band covers | 90% band covers | DM vs nowcast (p) |
|---|---|---|---|---|---|---|---|---|
| Headline | **Nowcast** | **0.145** | 0.100 | **38%** | **0.783** | 75% | 83% | |
| Headline | Cleveland Fed | 0.157 | 0.108 | 32% | 0.787 | 58% | 76% | −1.50 (0.14) |
| Headline | Random walk | 0.305 | 0.233 | 11% | 0.903 | 66% | 88% | −4.16 (<0.001) |
| Headline | AR(1) | 0.272 | 0.202 | 19% | 0.888 | 70% | 87% | −4.48 (<0.001) |
| Core | **Nowcast** | **0.150** | 0.105 | 32% | 0.767 | 69% | 87% | |
| Core | Cleveland Fed | 0.164 | 0.108 | 34% | 0.770 | 62% | 82% | −1.49 (0.14) |
| Core | Random walk | 0.160 | 0.117 | 34% | 0.805 | 59% | 83% | −1.07 (0.29) |
| Core | AR(1) | 0.150 | 0.106 | 31% | 0.764 | 67% | 84% | −0.24 (0.81) |

A negative DM statistic means the nowcast had the smaller squared errors.

**By regime (RMSE, pp; `outputs/nowcast_eval_by_regime.csv`)**

| | Oct 2015–2019 | 2020–2022 | 2023–2026 |
|---|---|---|---|
| Headline nowcast | 0.090 | 0.231 | **0.097** |
| Headline Cleveland Fed | 0.088 | 0.245 | 0.123 |
| Core nowcast | 0.084 | 0.243 | 0.100 |
| Core AR(1) | 0.084 | 0.242 | 0.103 |

**NSA index level (what TIPS accrue on; `outputs/nowcast_eval_nsa.csv`)**
- Top-down (SA nowcast × projected headline seasonal factor): RMSE **0.149% of the index**, about 0.42 index points.
- Bottom-up (aggregating component NSA nowcasts): 0.175%.
- Seasonal factor projection error alone: 0.030% (with drift) vs 0.040% (same month last year).

## 2. Findings

1. **Headline.** The nowcast beats the random walk and AR(1) decisively. It beats the Cleveland Fed on RMSE, rounded-print accuracy and Brier score, but not significantly over the full sample (DM p=0.14). The edge comes from 2023–2026 (0.097 vs 0.123).
2. **Gasoline is almost the whole game for headline.** EIA weekly retail gasoline explains CPI gasoline with R² ≈ 0.99 (slope 0.96). The gasoline model was chosen in 96% of months.
3. **Core: no method beats a 10-year AR(1).**
   - Bottom-up core alone lost to AR(1) (0.163 vs 0.149, p=0.06).
   - Real-time selection among bottom-up, AR(1) and a 50/50 mix brings it to a tie (0.150 vs 0.150, p=0.81). The rule picked AR(1) in 74 months and the mix in 58.
   - Used vehicles are the largest source of core error (0.092pp of core RMSE). The best predictor (Manheim) is not free.
4. **Market rents do not help one month ahead.**
   - Zillow and Apartment List y/y at 6, 9 and 12 month lags (the BLS 6-panel rent sample) were all tested. None beat a 3-month trailing mean for rent or OER: OER RMSE 0.089 (Zillow lag 6) vs 0.083 (3-month mean).
   - The signal is real but slow; monthly noise dominates at a one-month horizon.
   - Rent and OER only contribute 0.024 and 0.008pp of core error anyway.
5. **PPI is not a leading indicator for CPI.** Same-month PPI came out *after* CPI in 23 of 28 normal months in 2024–2026 (`outputs/ppi_cpi_release_timing.csv`). Prior-month PPI models were rarely selected.
6. **Deliberate look-ahead experiment** (`outputs/lookahead_experiment.csv`).
   - Giving the model today's revised SA history instead of real-time vintages makes headline RMSE *worse* (0.153 vs 0.145) when scored against first prints.
   - First prints are built with the seasonal factors live at the time, so real-time vintages are the right inputs as well as the honest ones.
   - The perturbation test (all data published after the nowcast date × 10) leaves every nowcast unchanged.

## 3. TIPS math and carry

**Index ratios: exact.** Reference CPI and index ratio equal Treasury's published values on **all 9,419 CUSIP-days** in the TreasuryDirect files (Feb 2026–Jan 2027). That includes:
- the January 2026 values built on Treasury's fallback for the missing October 2025 CPI (325.604);
- November 2025 to February 2026 for a seasoned bond.

**Carry on 15 Dec 2026** (`outputs/carry_table.csv`):
- **The reference CPI falls 0.48% from 15 Dec to 15 Mar.**
- **All 50 TIPS have negative 3-month carry on the NSA nowcast; all 50 are positive under a flat-breakeven accrual.**
- **10y (2.375% Jul-36), 3 months:**
  - total −10.0bp of real yield;
  - flat breakeven +1.8bp;
  - seasonal −8.1bp;
  - nowcast vs breakeven −3.7bp;
  - financing −12.3bp;
  - real carry +8.0bp.
- **1-month carry (to 15 Jan) is locked by published CPI and negative for all bonds.** On the 10y it is −2.7bp vs +0.6bp flat.

## 4. Breakevens and rich/cheap (`outputs/rv_table.csv`)

- **Adjustments.** Seasonal, 3-month carry and deflation-floor adjustments move front-end (<2.5y) breakevens by +8 to +57bp. Beyond 2.5 years the adjusted curve is smooth.
- **Fit.** The fair-value spline (39 off-the-run bonds over 1.5 years) leaves residuals within ±3bp beyond 2.5y; residual std 1.5bp across the fitted bonds.
- **Deflation floor.** It is worth almost nothing today: at most 0.09bp, for the new 5y (index ratio 1.008). Every outstanding TIPS has accrued positive inflation since issue.
- **On-the-run issues.** The 30y OTR (Feb-56) is the richest bond on the curve (+3.2bp); the 10y and 5y OTRs sit slightly cheap (−2.5bp, −2.6bp) on FedInvest marks.

## 5. Relative-value backtest (stretch)

**Setup** (`src/backtest_rv.py`; outputs `outputs/rv_backtest_summary.json` and `rv_backtest_trades_cost*.csv`)
- Data: 487 FedInvest days, 2 Jan 2025 to 14 Dec 2026.
- Each day the same adjusted rich/cheap residuals are recomputed from that day's prices and curve.
- Within each maturity bucket (2–7y, 7–12y, 12–30y), the trade buys the cheapest bond and sells the richest, real-DV01 neutral, when the residual spread's 40-day z-score exceeds 3. It holds 10 days.
- P&L is total return, including index-ratio accrual and SOFR financing.
- Cost: half the FedInvest buy/sell spread on each leg at entry and at exit (1x), and double that (2x).

| | Trades | Mean gross (bp) | Mean net (bp) | Net hit rate | Net t-stat | Total net (bp) |
|---|---|---|---|---|---|---|
| 1x costs | 113 | +0.35 | **−1.19** | 34% | −4.1 | −134 |
| 2x costs | 113 | +0.35 | −2.72 | 11% | −8.7 | −307 |

**Conclusion: the strategy does not work.**
- Before costs the residuals mean-revert only slightly: +0.35bp per trade, std about 3bp, so not significant.
- Costs are about 1.5bp per round trip, which wipes that out.
- After the seasonal, carry and floor adjustments, rich/cheap at this granularity is mostly mark noise.
- Caveats:
  - Universe: bonds outstanding today only, a survivorship bias.
  - Prices are FedInvest indications, not dealer quotes.
  - Parameters were set before running, not tuned.

## 6. Failures and limitations

- **Weights are estimated, not published.** bls.gov blocks scripts. Exact-partition estimates are stable and plausible but cannot be checked against the BLS tables from here.
- **No motor vehicle insurance index on FRED.** It sits inside "transportation services ex airfares".
- **No free used-car leading data** (Manheim), which leaves the biggest core error source unmodelled.
- **Market rents and EIA data have no vintages.** Rents are used only with a 6+ month lag.
- **Prices are FedInvest end-of-day indications,** not executable dealer quotes. Buy/sell spreads are a proxy for bid/ask.
- **Breakevens use the Treasury par curve,** not matched nominal CUSIPs or asset swaps. There are no inflation swaps unless entered in `data/manual/`.
- **Seasonal factors in the TIPS adjustment** are the latest vintage's 3-year average pattern.
- **The floor model is a simple lognormal put** with historical inflation vol, not implied vol from floors/caps.
- **Core-model selection used the full sample in one place:** the robust error scale for the probability bands. This is disclosed in DECISIONS.md.
