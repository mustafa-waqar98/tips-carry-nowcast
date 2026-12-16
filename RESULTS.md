# RESULTS

Everything below is produced by the code in this repo (`python run_all.py`). The numbers are copied from `outputs/`.

## 1. Nowcast track record (real time, out of sample)

**Setup**
- Nowcast made the day before each CPI release, from ALFRED vintages and indicator data dated on or before that day.
- Scored against the first print.
- Scoring window: Oct 2015 to Nov 2026, 131 months. October and November 2025 are excluded: October 2025 CPI was never published. December 2025 is also excluded, because every model is scored on the same months and the random-walk benchmark needs the missing November 2025 print.
- Source: `outputs/nowcast_eval_summary.csv`.

| Series | Model | RMSE (pp) | MAE | Rounded-print hit | Brier | 68% band covers | 90% band covers | DM vs nowcast (p) |
|---|---|---|---|---|---|---|---|---|
| Headline | Nowcast | 0.141 | 0.098 | 40% | 0.785 | 77% | 89% | |
| Headline | Cleveland Fed | 0.157 | 0.108 | 32% | 0.781 | 63% | 85% | −2.02 (0.045) |
| Headline | Random walk | 0.305 | 0.233 | 11% | 0.904 | 63% | 90% | −4.22 (<0.001) |
| Headline | AR(1) | 0.272 | 0.202 | 19% | 0.886 | 69% | 87% | −4.58 (<0.001) |
| Core | Nowcast | 0.149 | 0.104 | 32% | 0.764 | 68% | 88% | |
| Core | Cleveland Fed | 0.164 | 0.108 | 34% | 0.766 | 62% | 86% | −1.55 (0.12) |
| Core | Random walk | 0.160 | 0.117 | 34% | 0.803 | 63% | 87% | −1.13 (0.26) |
| Core | AR(1) | 0.149 | 0.106 | 31% | 0.767 | 64% | 86% | −0.18 (0.86) |

A negative DM statistic means the nowcast had the smaller squared errors.

**Calibration.** Bands and bucket probabilities come from a Student-t fitted on the previous 60 real-time errors (DECISIONS #23; comparison in `outputs/nowcast_band_comparison.csv`). The earlier normal bands were too thin in the tails: headline 90% bands covered 85% of outcomes and 95% bands 88%. With the t they cover 89% and 95%. The cost is in the centre: headline 50% and 68% bands now over-cover (66% and 77%), and the headline Brier score is slightly worse than under the normal (0.785 vs 0.778).

**By regime (RMSE, pp; `outputs/nowcast_eval_by_regime.csv`)**

| | Oct 2015–2019 | 2020–2022 | 2023–2026 |
|---|---|---|---|
| Headline nowcast | 0.077 | 0.229 | **0.094** |
| Headline Cleveland Fed | 0.088 | 0.245 | 0.123 |
| Core nowcast | 0.084 | 0.244 | 0.095 |
| Core AR(1) | 0.085 | 0.242 | 0.100 |

**NSA index level (what TIPS accrue on; `outputs/nowcast_eval_nsa.csv`)**
- Top-down (SA nowcast × projected headline seasonal factor): RMSE **0.147% of the index**, about 0.41 index points, over all 132 months.
- Bottom-up (aggregating component NSA nowcasts): 0.158%.
- Seasonal factor projection error alone: 0.032% (with drift) vs 0.040% (same month last year). At the index level the two projections are equal to three decimals (0.147%).
- **A fixed bug.** An earlier version scored top-down on only 128 months. In 2016, 2018, 2025 and 2026 BLS revised seasonal factors on the January release day itself. ALFRED's vintage end dates are inclusive, but the code treated them as exclusive, so on the eve of those releases the whole SA history disappeared. Fixing that (`src/data/fred.py`, with a regression test) changed the headline numbers above: RMSE 0.145 → 0.141, hit rate 38% → 40%, DM p vs the Cleveland Fed 0.14 → 0.045.

## 2. Findings

1. **Headline.** The nowcast beats the random walk and AR(1) decisively. It beats the Cleveland Fed on RMSE and rounded-print accuracy; on headline Brier score the two are level (0.785 vs 0.781). Over the full sample DM p = 0.045, which is marginal and not robust: dropping the single most favourable month (June 2022) gives p = 0.08, and dropping the best two gives 0.14. The edge comes from 2023–2026 (0.094 vs 0.123, p = 0.02 within that period); in 2015–2019 and 2020–2022 the difference is not significant.
2. **Gasoline is almost the whole game for headline.** EIA weekly retail gasoline explains CPI gasoline with R² ≈ 0.99 (slope 0.96). The real-time rule chose the gasoline model in every month of the scoring window (85% of months since 2013, while it was still building a track record).
3. **Core: no method beats a 10-year AR(1).**
   - Bottom-up core alone lost to AR(1) (0.161 vs 0.149, p=0.11).
   - Real-time selection among bottom-up, AR(1) and a 50/50 mix brings it to a tie (0.149 vs 0.149, p=0.86). The rule picked AR(1) in 67 months, the mix in 63 and bottom-up in 1.
   - Used vehicles are the largest source of core error (0.092pp of core RMSE). The best predictor (Manheim) is not free.
4. **Market rents do not help one month ahead.**
   - Zillow and Apartment List y/y at 6, 9 and 12 month lags (the BLS 6-panel rent sample) were all tested. Over 2015–2026 none beat a 3-month trailing mean for rent or OER: OER RMSE 0.089 (Zillow lag 6) vs 0.078 (3-month mean).
   - Since 2023 the order flips: Zillow lag 6 scores 0.089 against 0.095 for the 3-month mean on OER, and the real-time rule now picks a market-rent model for both rent and OER. The signal is real but slow, and it only helps once the trend in rents is large relative to monthly noise.
   - OER and rent contribute only 0.024 and 0.008pp of core error anyway.
5. **PPI is not a leading indicator for CPI.** Same-month PPI came out *after* CPI in 23 of 28 normal months in 2024–2026 (`outputs/ppi_cpi_release_timing.csv`). Prior-month PPI models were rarely selected.
6. **Deliberate look-ahead experiment** (`outputs/lookahead_experiment.csv`).
   - Giving the model today's revised SA history instead of real-time vintages makes headline RMSE *worse* (0.153 vs 0.141) when scored against first prints.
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
  - total −10.0bp of real yield (P&L per 100 face ÷ inflation-adjusted DV01, over the horizon, not annualised);
  - flat breakeven +1.8bp = real carry +8.0 + financing −12.3 + inflation accrual at a flat breakeven +6.0 (the parts sum to 1.7 after rounding);
  - seasonal −8.1bp;
  - nowcast vs breakeven −3.7bp;
  - so −10.0 = +1.8 − 8.1 − 3.7.
- **1-month carry (to 15 Jan) is locked by published CPI and negative for all bonds.** On the 10y it is −2.7bp vs +0.6bp flat.

## 4. Breakevens and rich/cheap (`outputs/rv_table.csv`)

- **Adjustments.** Seasonal, 3-month carry and deflation-floor adjustments move front-end (<2.5y) breakevens by +8 to +56bp. Beyond 2.5 years the adjusted curve is smooth.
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

## 6. Seasonal carry strategy in front-end breakevens (`src/seasonal_strategy.py`)

**Question.** Can you trade the seasonal accrual in front-end TIPS? And does our NSA nowcast add value over a naive accrual (last year's same-month NSA change)?

**Setup**
- **Entries.** The FedInvest close on the day before each CPI release, Oct 2015 to Nov 2026: 131 entry months. Holds of 1, 2 and 3 months, each exiting the day before a later release.
- **Positions.** The front 3 TIPS, taken from every TIPS ever issued (no survivorship bias). Each is paired with the closest-maturity nominal note maturing on the 15th, real-DV01 neutral: 393 pairs at the 1-month hold.
- **Signal.** Projected carry at constant yields, financed at SOFR (fed funds before April 2018). Trade when |carry| exceeds round-trip bid/ask plus repo bid/offer; long breakeven if positive, short if negative.
- **Costs at 1x.**
  - Bid/ask: half of max(FedInvest buy/sell spread, a floor) on each leg on entry and exit. Floors are 1/32 for TIPS and 1/128 for nominals.
  - Repo bid/offer: 10bp a year on both legs.
  - The 2x stress doubles both.
- **Variants.** The only difference between them is the month-T CPI used in the projection: our real-time nowcast, the naive same-month change, or the actual print (perfect foresight, an upper bound). Later months use the naive change in all three.
- **January months.** An earlier run dropped eight entry months: every trade that entered or exited on a January CPI release in 2016, 2018, 2025 and 2026, because of the vintage bug described in section 1. They are included now. They lowered the perfect-foresight 1-month result from +0.6 to −0.3bp gross.

**Results, 1x costs** (`outputs/seasonal_carry_summary.csv`; per pair trade, bp of breakeven; t-stat is Newey-West on monthly P&L)

| Accrual | Hold | Trades | Net hit | Gross | Cost | Net | t |
|---|---|---|---|---|---|---|---|
| Nowcast | 1m | 301 | 39% | −4.4 | 14.9 | **−19.4** | −3.6 |
| Naive | 1m | 311 | 36% | −6.5 | 14.7 | −21.2 | −4.2 |
| Perfect foresight | 1m | 286 | 42% | +3.9 | 15.0 | −11.1 | −2.0 |
| Nowcast | 3m | 338 | 45% | +11.0 | 16.9 | **−5.9** | −0.7 |
| Naive | 3m | 325 | 44% | +3.7 | 16.9 | −13.2 | −1.3 |
| Perfect foresight | 3m | 331 | 46% | +13.5 | 16.7 | −3.2 | −0.4 |

The 2-month hold falls in between (nowcast −15.6, naive −16.2). At 2x costs every variant loses 14 to 36bp per trade.

**Where the ~15bp model cost comes from** (1-month hold, medians by bond; `outputs/seasonal_carry_pairs.csv`)

| Front TIPS | Years left | Real DV01 per 100 | FedInvest TIPS buy/sell | in bp of yield | Nominal buy/sell | in bp | TIPS leg | Nominal leg | Repo bid/offer |
|---|---|---|---|---|---|---|---|---|---|
| 1st | 0.26 | 0.0034 | 3/64 (87% missing → floor) | 7.8 | 1/64 | 3.1 | 11.9 | 3.1 | 6.1 |
| 2nd | 0.59 | 0.0069 | 3/64 | 6.2 | 1/64 | 2.4 | 7.3 | 2.1 | 3.1 |
| 3rd | 0.92 | 0.0108 | 3/64 | 5.4 | 1/64 | 1.7 | 5.4 | 1.8 | 1.9 |

Reading the table:
- The cost is mostly a DV01 effect. A 3/64 price spread on a 3-month bond is about 8bp of yield.
- The FedInvest spreads themselves (3/64 TIPS, 1/64 nominal) are wider than my floors. They are wider than dealer markets on front nominals.
- My repo bid/offer (10bp a year on both legs) adds 2 to 6bp.
- So the 1x model cost of about 15bp is punitive compared with the few bp all-in that a dealer would quote on a front breakeven. **I could not verify dealer quotes from here,** so the result is shown across a cost grid.

**Cost grid.** The table shows mean net bp per pair trade at a fixed all-in round-trip cost. The rule trades when |projected carry| exceeds that cost (`outputs/seasonal_carry_cost_grid.csv`).

| Accrual | Hold | 0bp | 2bp | 5bp | 10bp | 15bp | Break-even cost |
|---|---|---|---|---|---|---|---|
| Nowcast | 1m | −5.9 | −8.0 | −10.6 | −15.7 | −21.2 | none (loses at 0) |
| Naive | 1m | −6.1 | −8.9 | −13.1 | −17.6 | −23.2 | none |
| Perfect foresight | 1m | −0.3 | −1.2 | −4.1 | −7.2 | −11.2 | none |
| Nowcast | 2m | −2.6 | −4.2 | −5.7 | −11.6 | −16.5 | none |
| Naive | 2m | −0.6 | −3.1 | −4.4 | −9.0 | −14.8 | none |
| Perfect foresight | 2m | +6.3 | +4.6 | +1.5 | −1.3 | −5.0 | 8.75bp |
| Nowcast | 3m | +9.4 | +7.8 | +5.3 | +1.4 | −3.5 | 11.25bp |
| Naive | 3m | +2.4 | +0.1 | −1.3 | −6.2 | −11.1 | 3.5bp |
| Perfect foresight | 3m | +8.2 | +5.9 | +4.7 | +1.8 | −5.3 | 11bp |

None of the positive cells is significant: the largest monthly HAC t-stat is 1.16 (nowcast, 3m, zero cost).

**Findings**

1. **The nowcast's value would show up as a gross edge over the naive accrual, and it is not there.**
   - Gross edge, every pair traded on the sign of projected carry at zero cost (`outputs/seasonal_carry_gross_edge.csv`):
     - 1 month: +0.2bp per pair (t=0.05);
     - 2 months: −2.0bp (t=−0.29);
     - 3 months: +6.9bp (t=1.40).
   - The 3-month number should not be read as skill. Months T+1 and T+2 are projected the same way in both variants, and at 3 months the nowcast beats even perfect foresight of month T (+9.4 vs +8.2bp gross). That points to noise from a few months.
   - Under the cost-dependent trade threshold the nowcast loses less than naive at every horizon. That comparison depends on which trades the threshold lets through, so the zero-cost edge is the cleaner measure.
2. **Costs are not the main obstacle at 1 month; at 2 to 3 months they decide the result.**
   - Perfect foresight of the next CPI print loses money even before costs over a 1-month hold (−0.3bp per trade).
   - Over 2 to 3 months it earns +6 to +8bp gross, and breaks even at 9 to 11bp. So at realistic dealer costs (a few bp) a perfect forecaster would make a small, insignificant profit.
3. **Carry did not predict P&L.**
   - The correlation between total realised P&L and the carry actually accrued is about zero (−0.11 to +0.03 across the 9 hold × bond cells). Equivalently, mark-to-market P&L (total minus carry) regressed on carry has a slope of about **−1.0** (−0.96 to −1.12). That is the same fact restated, not separate evidence: slope = cov(P&L, carry)/var(carry) − 1.
   - Two explanations were on the table: the market already prices the known seasonal path into front-end real yields, or the test has too little power to see a carry effect. They predict different slopes for total P&L on carry. If the market ignored the seasonal path, P&L would be carry plus unrelated noise and the slope would be 1. The estimated slope is +0.01 at 1 month, with a 95% interval of −0.22 to +0.22 from a bootstrap that resamples whole months (2 months: −0.17 to +0.17; 3 months: −0.20 to +0.13). A slope of 1 is far outside, so noise does not explain the result.
   - What the data cannot settle is partial pricing (up to about a fifth of the carry could survive) or the mechanism. A direct test of pricing would regress raw minus seasonally adjusted front breakevens on the projected seasonal path.
   - Either way, constant-yield carry is the wrong yardstick here. The right signal is the nowcast vs the market-implied CPI fixing, from fixing swaps or adjacent TIPS. `data/manual/cpi_fixings.csv` is ready for it.
4. **The nowcast projects accrual much better than the naive rule; it just does not monetise in this trade** (`outputs/seasonal_carry_accuracy.csv`).
   - Carry projection RMSE: 14.2bp vs 36.9bp at 1 month (−62%); 26.7 vs 75.0 at 2 months; 22.7 vs 57.7 at 3 months.
   - Sign agrees with the perfect-foresight carry 94% vs 84% of the time at 1 month.
5. **Under the original 1x model costs (about 15bp, table above),** every variant loses. At 1 month: nowcast −19.4, naive −21.2, perfect foresight −11.1bp per trade.

**Caveats**
- Marks are FedInvest end-of-day indications.
- Cost floors are assumptions; real dealer spreads on very short TIPS can be wider.
- Short-breakeven trades assume the TIPS can be borrowed at general collateral.
- Long breakeven was the more common side (63 to 70% of trades), and 2021–22 was a large positive inflation surprise.

## 7. Failures and limitations

- **Weights are estimated, not published, and now checked against BLS.** One manual read of the BLS December 2025 relative importance table (https://www.bls.gov/cpi/tables/relative-importance/2025.htm) was compared with our estimates for December 2025. It was not used as a model input.

  | | BLS | Ours |
  |---|---|---|
  | Food | 13.70 | 14.03 |
  | Gasoline | 2.90 | 2.97 |
  | Shelter | 35.62 | 35.93 |
  | OER | 26.20 | 26.26 |
  | Rent | 7.84 | 8.15 |
  | Used vehicles | 2.76 | 2.68 |
  | Core | 79.92 | 79.29 |
  | Core goods | 19.18 | 19.11 |

  Mean absolute error is 0.34pp over 14 items. The misses are:
  - new vehicles 4.95 vs 3.84;
  - medical services 6.46 vs 6.94;
  - airfares 0.56 vs 0.88.

  These come from partitions whose missing children (leased cars, car rental, motor vehicle insurance, other public transport) are not on FRED. Removing the intercept did not help (MAE 0.37). The effect on the headline nowcast is about 0.003pp a month.
- **No motor vehicle insurance index on FRED.** It sits inside "transportation services ex airfares".
- **No free used-car leading data** (Manheim), which leaves the biggest core error source unmodelled.
- **Market rents and EIA data have no vintages.** Rents are used only with a 6+ month lag.
- **Prices are FedInvest end-of-day indications,** not executable dealer quotes. Buy/sell spreads are a proxy for bid/ask.
- **Breakevens use the Treasury par curve,** not matched nominal CUSIPs or asset swaps. There are no inflation swaps unless entered in `data/manual/`.
- **Seasonal factors in the TIPS adjustment** are the latest vintage's 3-year average pattern.
- **The floor model is a simple lognormal put** with historical inflation vol, not implied vol from floors/caps.
- **One in-sample choice:** the *rule* for the probability-band scale (1.4826 × median absolute error rather than RMS) was picked after seeing the full sample. The scale itself is computed from past errors only. This is disclosed in DECISIONS.md (#7).
