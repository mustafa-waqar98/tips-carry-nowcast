# SELF-REVIEW: what a skeptical inflation trader would say

I read the project as if a senior TIPS trader were seeing it for the first time. Each point gives the challenge, my assessment, and what was done or still needs doing.

## Conventions (the things that get you laughed out of the room)

| Check | Status |
|---|---|
| Reference CPI: CPI[m-3] + (d-1)/D × (CPI[m-2] − CPI[m-3]), NSA CPI-U | Correct; matches Treasury on all 9,419 published CUSIP-days |
| Truncate to 6dp then round to 5dp, for both reference CPI and index ratio | Correct (unit tests, incl. a truncation edge case) |
| Missing-CPI fallback (Oct 2025) | Correct; reproduces Treasury's 325.604 |
| FedInvest prices are real clean prices | Verified by the data subagent against 8 reopening auctions (implied yields within 0–4bp of the auction stop when read as real) |
| Accrued: actual/actual on real par, times index ratio | Correct |
| Deflation floor on final principal only, not coupons | Correct |
| Yield convention: street semiannual, simple yield in the final coupon period | **Fixed** (15 Dec): the final period now uses simple interest; this matters for the front-end seasonal strategy. |
| Settlement T+1 | Uses the US federal holiday calendar, not the SIFMA calendar. Differs only on a few days (e.g. Good Friday, usually a SIFMA bond-market close but not a federal holiday). |
| Repo at SOFR | **Approximation.** TIPS often trade special or through GC; no term repo used. Carry at a single overnight rate. |
| Breakeven vs Treasury par curve at matched maturity | Standard for screens, but desks often quote vs the matched nominal CUSIP or ZC swaps. The seasonal strategy now uses matched nominal CUSIPs; the RV curve still uses the par curve. |

## The nowcast

- **"Your headline edge over Cleveland is not significant."** Marginal. The full-sample DM p-value is 0.045, but dropping the single most favourable month (June 2022) takes it to 0.08. The edge is mostly 2023–2026 (0.094 vs 0.123). I would not claim to beat Cleveland, only that it is at least as good, with better rounded-print accuracy (40% vs 32%).
- **"Core is just an AR(1)."** Largely true: the real-time rule picks AR(1) in 67 of 131 months and the AR(1)/bottom-up mix in 63. Bottom-up core lost to AR(1). The honest fix would be used-car data (Manheim, J.D. Power), which is not free.
- **"Look-ahead?"** Tested three ways:
  1. A perturbation test multiplies every datum published after each nowcast date by 10, and the nowcast does not change. A positive control confirms the test can detect a change.
  2. Model selection and error bands are checked to use only earlier months.
  3. A deliberate look-ahead experiment (revised SA inputs) made results *worse* against first prints, which is consistent with first prints using the seasonal factors live at the time.

  Residual risks:
  - Zillow and EIA data have no vintages (Zillow used only at 6+ month lags).
  - The weight-estimation window and the band method (Student-t, picked from three by a rule fixed in advance) were chosen after looking at results (disclosed in DECISIONS.md).
- **"Weights?"** Recovered from index arithmetic because bls.gov blocks scripts. **Now checked** against the BLS December 2025 table (RESULTS section 7): mean absolute error 0.34pp, with misses in new vehicles (+1.1pp), medical services (−0.5) and airfares (−0.3) where FRED lacks sibling indices. The effect on headline is negligible.
- **"Release timing?"** Each nowcast is as of the day *before* release. Indicators dated that day (e.g. a Monday EIA print) are assumed known by the close; EIA publishes Monday afternoon, so that is fine.

## Carry

- **"Your 3-month carry depends on a January CPI forecast."** Yes. January is the most seasonal month of the year and our January SA forecast is a trailing-mean extrapolation with gasoline held flat. The 1-month carry is locked; treat the 3-month number as model-dependent. The NSA level error band roughly doubles at two steps.
- **"Carry in bp = P&L / DV01."** This is a yield-equivalent, not an annualised carry. Front-end bonds show huge bp numbers because of tiny DV01s; the chart excludes bonds under 1.5 years for that reason.
- **"Is the seasonal split right?"** Seasonal = NSA-path accrual minus a seasonally clean path at the same trend level. It depends on the projected seasonal factors for December and January, which BLS will revise in February.

## Relative value

- **"FedInvest marks are not a market."** Correct, and this is the biggest weakness. The rich/cheap residuals (mostly within ±3bp) are the same order as the mark noise. The pair idea in the desk note has a residual half-life of 1.3 days, which looks like noise mean reversion.
- **"Did the residual strategy make money?"** No: see RESULTS section 5. Gross P&L per trade is about zero and it loses after even conservative costs. **The honest conclusion is that after removing seasonality and carry there is little systematic relative value left on these marks.** That is itself a useful finding: most of what a naive screen shows is calendar.
- **"Survivorship."** The backtest universe is today's outstanding TIPS. Bonds that matured in 2025–2026 are missing, which mostly affects the front end (excluded from the strategy anyway).
- **"Floor."** Lognormal put with historical inflation vol (1.86%). With every index ratio ≥ 1.008 the value is negligible today (max 0.09bp). The model would matter after a deflation scare, and then implied vol from the floor/cap market should replace historical vol.
- **"On-the-run."** Flagged and kept out of the fit. The 30y OTR shows +3.2bp rich, plausible for liquidity. No explicit liquidity model.

## Engineering

- **The clean-clone rerun found a real bug.** The pipeline relied on a file only the data subagent's script had written. Fixed. The rerun from a fresh clone reproduced the eval metrics to 4 decimals; small differences come from FRED indicator data updated during the day.
- **CI.** CI runs every test except the yield-curve ones, offline, on committed fixtures (`tests/fixtures/`): the 9,419 published index ratios, the CPI vintages and fuel prices the look-ahead test needs, and synthetic rent series in place of the Zillow and Apartment List files, which cannot be redistributed.

## Follow-up (15 Dec, later)

Top two weaknesses, each given 30 minutes:
1. **FedInvest marks are not a market.** Not fixable without dealer or BVAL data. Mitigated in the new strategy with cost floors (1/32 TIPS, 1/128 nominal) on top of the FedInvest spreads.
2. **Unverified weights.** Checked against BLS (see above). The residual errors are documented, not fixed: the missing FRED series would be needed.

Also fixed along the way:
- the final-period yield convention;
- survivorship (the new strategy uses every TIPS ever issued);
- matched-CUSIP breakevens in the strategy.

## What I would do next

1. Compare the nowcast with market-implied CPI fixings: the seasonal strategy shows that constant-yield carry is already priced.
2. Add used-car auction prices if any source is available; it is the main core error.
3. Replace FedInvest marks with dealer bid/ask or Bloomberg BVAL, and rerun the RV backtest.
4. Add CPI fixing swaps in `data/manual/` to compare the NSA nowcast with market-implied fixings, and quote breakevens vs ZC swaps as well.
5. Term repo / specialness for financing.
