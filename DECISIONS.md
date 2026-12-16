# DECISIONS

Ambiguities resolved without asking, with the reason for each choice.

1. **FRED key format.** The .env file holds the bare 32 character key with no `FRED_API_KEY=` prefix. `src/config.py` accepts either form and never prints the key. Reason: work with the file as given rather than editing a secrets file.
2. **No direct BLS website scraping.** bls.gov rejects automated requests (HTTP 403) and I did not try to get around that. CPI component indexes come from FRED, which mirrors the BLS series exactly (same BLS series IDs, e.g. CUUR0000SETB01). CPI release dates come from ALFRED vintage dates and the FRED release calendar (release 10) instead of the BLS schedule page.
3. **Relative importance weights are estimated, not downloaded.** Because the BLS relative importance tables could not be fetched, the December weights are recovered from the index data itself. Within a calendar year BLS aggregates are fixed-basket (Laspeyres) relative to the previous December, so the aggregate is an exact weighted average of component price relatives. Weights are fitted by constrained least squares on a completed year and rolled forward to the next December by relative price change, which is exactly how BLS updates relative importance between expenditure-weight updates. Only years whose data were fully published before the nowcast date are used, so there is no look-ahead. Details and fit quality are in RESULTS.md.
4. **Motor vehicle insurance is not on FRED** (CUSR0000SETE / CUUR0000SETE do not exist there) and bls.gov is off limits. I use *transportation services* (SAS4), split into airline fares and a residual "transportation services ex airfares". Motor vehicle insurance is the largest piece of that residual (together with maintenance and leasing), so the insurance shock of 2022-2024 still shows up in a named component. The 12 leaves are gasoline, other energy, food, rent, OER, new vehicles, used vehicles, airfares, transportation services ex airfares, medical care services, other core goods, other core services.
5. **October 2025 CPI was never published** (government shutdown). For TIPS math the gap is filled with Treasury's fallback formula (CPI_M = CPI_{M-1} x (CPI_{M-1}/CPI_{M-13})^(1/12), giving 325.604). In the nowcast backtest the October and November 2025 targets are dropped because no October print or month-over-month change exists.
6. **Nowcast timing.** Each historical nowcast is made the day before that month's first CPI release, using ALFRED vintages live on that day. Scored against the first-release print (what the market trades on), not the revised value.
7. **Error distribution scale.** Bucket probabilities use a normal distribution centred on the nowcast, with scale = 1.4826 x the median absolute error of the previous 60 real-time errors (24 minimum). An RMS scale made the bands too wide (68% bands covered about 80% of outcomes) because the 2020-2022 outliers dominate it. I chose the robust rule after looking at the full sample, so it is a mild in-sample choice. It is applied identically to the Cleveland Fed, random walk and AR benchmarks.
8. **Core nowcast = real-time choice among bottom-up, AR(1) and a 50/50 mix** (superseded the earlier "keep bottom-up" decision after the user asked to fix core). Findings, all out of sample over Oct 2015 to Nov 2026:
   - Bottom-up core lost to a 10-year AR(1): RMSE 0.163 vs 0.149, DM p=0.06.
   - Better rent/OER indicators did not help. Zillow and Apartment List y/y at 6, 9 and 12 month lags were added as candidate models. One month ahead, none beat a 3-month trailing mean (OER RMSE 0.089 for Zillow lag 6 vs 0.083 for the 3-month mean). Rent and OER contribute only 0.024pp and 0.008pp to core error anyway.
   - Core error is dominated by used vehicles (0.092pp of core RMSE), which cannot be forecast without the Manheim index (not free).
   - Fixed 50/50 and inverse-MSE combinations: RMSE 0.152 (still behind AR).
   - Real-time selection among bottom-up / AR(1) / 50-50 by trailing 36-month RMSE: RMSE 0.149, ties AR(1) (DM p=0.81), slightly ahead in 2021-2026 (0.165 vs 0.166). This is the version kept. Split-sample check: picking on 2015-2020 alone would have chosen AR(1); in 2021-2026 the selection rule and AR(1) are within 0.001pp. **Honest summary: no core method beats AR(1); the kept rule only stops core from losing.**
9. **Real-time model selection.** Each month each component uses whichever candidate (trailing means, AR(1), indicator regressions) had the lowest RMSE over the previous 36 real-time nowcasts (24 minimum; mean3 before that). The selection is therefore out of sample too, and an indicator model is used only once it has beaten the simple ones.
10. **NSA nowcast is top-down.** The NSA index nowcast = (SA headline nowcast) x (projected headline seasonal factor). It beat aggregating component-level NSA nowcasts (backtest RMSE 0.146% vs 0.175% of the index level), because residual components' seasonal factors are noisy. The factor is projected as last year's same-month factor times the recent drift; the drift version had the smaller factor error (0.030% vs 0.040%).
11. **Third-party data in the repo.** Raw downloads (FRED, Treasury, Zillow, Apartment List, Cleveland Fed) are git-ignored and rebuilt by the code. Committed outputs contain only my own results and summary statistics. The per-month backtest CSV leaves out the Cleveland Fed nowcast values. The dashboard plots them with attribution as a comparison.
12. **Weight estimation window = 48 months.** A 13-month window reproduced published aggregates slightly better (NSA headline aggregation error 0.007pp vs 0.014pp RMSE), but its weights jumped around implausibly (e.g. food 11.7% in Dec 2023). Backtest headline RMSE was 0.144 vs 0.145, i.e. the same, so I kept the more stable 48-month weights.
13. **Partial-month indicators.** When a month is not over (live nowcast), the missing weekly gasoline readings and daily spot prices are filled with the last observed price. In the backtest the month is always complete by the nowcast date, so this rule never kicks in there.
14. **Next CPI release date.** bls.gov blocks scripts and FRED has no 2027 release dates yet, so the date of the December 2026 CPI (Wed 13 Jan 2027, 8:30 ET) was taken from a web search of the BLS release schedule page.
15. **Market rents and PPI kept as candidates but rarely chosen.** Zillow and Apartment List models (6/9/12-month lags) and prior-month PPI models are in the candidate set; the real-time selection rule rarely picks them because they did not beat trailing means out of sample. Kept so the record of that test is reproducible.
16. **RV backtest design.** The rules were fixed before running and not tuned afterwards:
    - buckets 2–7y, 7–12y and 12–30y;
    - 40-day z-score, entry at |z| > 3, 10-day hold;
    - DV01-neutral, financed at SOFR;
    - cost = half the FedInvest buy/sell spread per leg per side, with a 2x stress.

    The universe is bonds outstanding today (a survivorship bias, documented). The strategy lost after costs, and that result is reported as is.
17. **Look-ahead experiment.** Deliberately fed revised SA history and scored against the same first prints; it did worse (0.153 vs 0.145). Reported in RESULTS section 2 and `outputs/lookahead_experiment.csv`.
18. **Weights check against BLS.** The BLS December 2025 relative importance table was read once, through an ordinary page fetch, and used only as a check (RESULTS section 6), not as a model input; no BLS numbers were typed into data files. Attempted fix (no intercept for the non-exact partitions) was worse, so the estimator is unchanged.
19. **Seasonal carry strategy design.** Decided before running and not tuned afterwards:
    - entries the day before each CPI release;
    - the front 3 TIPS, each paired with the closest-maturity nominal maturing on the 15th (within 92 days);
    - signal = constant-yield carry vs round-trip bid/ask plus repo bid/offer;
    - cost floors of 1/32 (TIPS) and 1/128 (nominal), plus 10bp a year repo bid/offer, with a 2x stress;
    - fed funds stands in for SOFR before April 2018.

    In the nowcast variant only month T uses the nowcast; months T+1 and T+2 use the naive rule in every variant. Our backtest only stores one-step nowcasts, and this keeps the nowcast-vs-naive comparison clean.
20. **Final coupon period yield.** Switched to the street simple-interest convention, because the strategy prices bonds in their last coupon period.
21. **Cost grid for the seasonal strategy.**
    - The 1x model cost (FedInvest spreads with floors, plus 10bp a year repo bid/offer) averages about 15bp all-in, which is punitive compared with dealer markets for front breakevens. I could not verify dealer quotes, so results are reported for fixed all-in costs of 0, 2, 5, 10 and 15bp. The cost also acts as the trade threshold.
    - Break-even cost = the highest cost, on a 0.25bp grid, at which mean net P&L per trade is still positive.
    - The headline measure of the nowcast's value is its gross edge over the naive accrual at zero cost, because that does not depend on the cost assumption.
