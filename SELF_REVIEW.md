# SELF-REVIEW: what a skeptical inflation trader would say

I read the project as if a senior TIPS trader were seeing it for the first time. Each point gives the challenge, my assessment, and what was done or still needs doing.

## Conventions (the things that get you laughed out of the room)

| Check | Status |
|---|---|
| Reference CPI: CPI[m-3] + (d-1)/D × (CPI[m-2] − CPI[m-3]), NSA CPI-U | Correct; matches Treasury on all 9,419 published CUSIP-days |
| Truncate to 6dp then round to 5dp, for both reference CPI and index ratio | Correct (unit tests, incl. a truncation edge case) |
| Missing-CPI fallback (Oct 2025) | Correct; reproduces Treasury's 325.604 |
| FedInvest prices are real clean prices | Verified against 8 reopening auctions (implied yields within 0–4bp of the auction stop when read as real) |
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

- **"FedInvest marks are not a market."** Correct, and this is the biggest weakness. The rich/cheap residuals (mostly within ±3bp) are the same order as the mark noise. The pair idea in the desk note has a residual half-life of 1.6 days, which looks like noise mean reversion.
- **"Did the residual strategy make money?"** No: see RESULTS section 5. Gross P&L per trade is about zero and it loses after even conservative costs. **The honest conclusion is that after removing seasonality and carry there is little systematic relative value left on these marks.** That is itself a useful finding: most of what a naive screen shows is calendar.
- **"Survivorship."** The backtest universe is today's outstanding TIPS. Bonds that matured in 2025–2026 are missing, which mostly affects the front end (excluded from the strategy anyway).
- **"Floor."** Lognormal put with historical inflation vol (1.86%). With every index ratio ≥ 1.008 the value is negligible today (max 0.09bp). The model would matter after a deflation scare, and then implied vol from the floor/cap market should replace historical vol.
- **"On-the-run."** Flagged and kept out of the fit. The 30y OTR shows +3.2bp rich, plausible for liquidity. No explicit liquidity model.

## Engineering

- **Reruns found real bugs, three so far.**
  - The first fresh-clone rerun showed the pipeline relied on a file that only a one-off download script had written. Fixed.
  - ALFRED's vintage end dates are inclusive and I had treated them as exclusive. On the four January releases where BLS revised seasonal factors on release day, the SA history known the evening before came back empty. Fixing it moved headline RMSE from 0.145 to 0.141 and put eight January months back into the seasonal strategy. There is now a regression test.
  - The rich/cheap backtest read every cached FedInvest day. Once the seasonal strategy had cached scattered days back to 2015, the backtest's sample changed under it. It is now pinned to the daily history from 2 January 2025.
- **CI.** CI runs every test except the yield-curve ones, offline, on committed fixtures (`tests/fixtures/`): the 9,419 published index ratios, the CPI vintages and fuel prices the look-ahead test needs, and synthetic rent series in place of the Zillow and Apartment List files, which cannot be redistributed.

## Known limitations and next steps

My own list of what is still weak, roughly in the order I would work on it.

**Limitations I know about**
1. **FedInvest marks are not a market.** The rich/cheap residuals (mostly within ±3bp) are the same size as the mark noise, and the residual strategy loses after costs. I cannot fix this without dealer runs or BVAL. In the seasonal strategy I put cost floors (1/32 for TIPS, 1/128 for nominals) under the FedInvest spreads, which makes the cost assumption punitive rather than optimistic.
2. **The edge over the Cleveland Fed is marginal.** DM p = 0.045 over the full sample, but 0.08 without the single best month, and on headline Brier the two are level. I describe it as "at least as good", not "better".
3. **The probability bands trade one error for another.** The Student-t fixed the thin tails of the normal (90% bands now cover 89% of headline outcomes), but its inner bands are too wide (the 50% band covers 66%). I picked it from three methods by a rule I fixed in advance, but on the full sample.
4. **Seasonal carry: I know it is not left on the table, not why.** Carry did not predict P&L, and the 95% interval on the slope of P&L on carry (about ±0.2) rules out an unpriced seasonal path. It does not rule out partial pricing, and I have not tested the mechanism directly.
5. **Core is an AR(1) in practice.** The largest error source is used cars, and the best leading data (Manheim) is not free.
6. **Weights are estimated.** They are within 0.34pp of the BLS table on average, with known misses where FRED lacks the sibling indexes (new vehicles, medical services, airfares).
7. **Market data with no vintages.** Zillow, Apartment List and EIA series are latest-vintage only. Rents enter only at 6+ month lags, which limits the damage.
8. **Financing at SOFR.** No term repo and no specialness, which matters most for on-the-run issues.
9. **The yield-curve tests do not run in CI.** They need the Fed's GSW files, which are not in the fixtures.
10. **The dashboard shows Cleveland Fed nowcasts** as a comparison, with attribution. The committed backtest CSV leaves their values out.

**Next steps**
1. **Compare the NSA nowcast with CPI fixing swaps.** This is the clean test of whether the forecast has tradable value: same CPI print, same units, no duration or financing to strip out. `data/manual/cpi_fixings.csv` is the template.
2. **Test the pricing mechanism directly:** regress raw minus seasonally adjusted front breakevens on the projected seasonal path.
3. **Replace FedInvest marks** with dealer bid/ask or BVAL, and rerun the rich/cheap backtest.
4. **Used-car auction data** for core, if a source is available.
5. **Quote breakevens against matched nominal CUSIPs and zero-coupon swaps** as well as the par curve, and add term repo.
6. **Show 3-month carry in price (32nds) next to bp of yield** in the carry table, since bp figures on short bonds are hard to read.
