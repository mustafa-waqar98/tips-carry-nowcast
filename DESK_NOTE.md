# US Inflation | December CPI preview and TIPS carry

**15 December 2026 · December CPI out Wed 13 Jan 2027, 8:30 ET** · prices: FedInvest close 14 Dec, settle 15 Dec · model output, not investment advice

### Call: headline flat, core 0.2. Gasoline does the work, and TIPS carry is negative almost everywhere through mid-March

| December CPI | Nowcast | Most likely print | Distribution of the rounded print | Cleveland Fed |
|---|---|---|---|---|
| Headline SA m/m | **+0.00%** | **0.0 (35%)** | −0.2: 7% · −0.1: 21% · 0.0: 35% · 0.1: 23% · 0.2: 8% | +0.05% |
| Core SA m/m | **+0.24%** | **0.2 (31%)** | 0.1: 17% · 0.2: 31% · 0.3: 28% · 0.4: 13% | +0.24% |
| NSA index (TIPS) | **334.99** (−0.31% m/m) | 90% range 334.30–335.67* | Nov: 336.040 | n/a |

<sub>*Probabilities and ranges come from a Student-t fitted on the last 60 real-time errors. Out of sample, its headline 90% bands covered 89% of outcomes.</sub>

- **Gasoline −23bp of headline.** EIA retail regular averaged $3.82 in November and $3.41 so far in December (rest of month held at the last print). That is −11% month on month, and the EIA-to-CPI gasoline regression has R² = 0.99. Shelter adds +9bp, food +4bp.
- **Core** is a real-time mix of the bottom-up build (+0.22) and an AR(1) (+0.25). Over 2015–2026 our core only *ties* AR(1); see the track record below.
- **January (CPI out 11 Feb):** NSA +0.39% (the usual January seasonal jump), headline SA ≈ +0.19% with gasoline flat at $3.39.

### What it means for TIPS carry
*Carry is in bp of real yield: P&L per 100 face over the horizon ÷ inflation-adjusted DV01, not annualised.*

- **The reference CPI falls 0.48% from 15 Dec to 15 Mar.** Because of the 3-month lag, the accrual moves from the September/October fixings to the weak December/January ones, *and* gasoline is falling.
- **1-month carry (to 15 Jan) is locked and negative for every TIPS.** It depends only on the published October and November prints (November NSA −0.44%). The 10y (2.375% Jul-36) carries **−2.7bp**, against +0.6bp on a flat-breakeven screen.
- **3-month carry (to 15 Mar) is negative for all 50 TIPS on our nowcast and positive for all 50 on a flat breakeven.** On the 10y:
  - total **−10.0bp**, against +1.8bp on a flat breakeven;
  - the legs: real carry +8.0, SOFR financing −12.3, inflation accrual at a flat breakeven +6.0, seasonality −8.1, nowcast below breakeven −3.7 (sum −10.0; the first three are the flat-breakeven +1.8).
- **Front-end TIPS are hit hardest.** The 0.375% Jul-27 carries −132bp over 3 months (−1.03 points of price), versus +17bp on a flat breakeven: one quarter of seasonal drag spread over a tiny DV01. Short breakevens will look cheap into February for calendar reasons alone. Do not mistake that for value.

### Relative value: buy 1.125% Jan-33 / sell 0.125% Jan-31 TIPS, real-DV01 neutral
- **Why.** Both bonds are Jan-15 maturities, so they fix on the same CPI months; the seasonal distortion cancels and what is left is pricing.
- **Rich/cheap.** On the daily signal series (spot breakevens, seasonally adjusted and floor-stripped; `outputs/rv_history.csv`), Jan-31 is **+2.8bp rich** and Jan-33 **−1.4bp cheap**. On the 3-month-forward basis in `outputs/rv_table.csv` the same pair is +3.0 / −0.9, a 3.9bp spread.
- **Entry spread 4.2bp** (Jan-31 residual minus Jan-33 residual, spot basis) vs a mean of 1.4bp and a standard deviation of 0.80bp over the previous 62 days, excluding today: +3.5σ. All pair figures are in `outputs/rv_pair_signal.json`.
- **Size per $10k/bp.** Buy $16.7mm face Jan-33, sell $21.3mm face Jan-31 (hedge ratio 1.28).
- **Target and stop.** Target the 1.4bp mean, i.e. +$28k. Stop two standard deviations wider, at 5.8bp, i.e. −$16k.
- **Carry.** +$65k over 3 months, *but $52k of that is seasonal*: you are net short $7.6mm of inflation-linked market value, which benefits from the falling reference CPI. Ex-seasonal carry is +$12k over 3 months and −$2k over 1 month. Treat the seasonal part as compensation for the CPI exposure, not as value.
- **Costs.** FedInvest buy/sell indications imply about 1.9bp ($19k) round trip, so the edge is about $9k plus ex-seasonal carry. This is a small trade.
- **Health warning.** A systematic version of this signal lost money over 2025–26: 113 trades, +0.35bp gross, −1.19bp per trade after FedInvest costs (RESULTS section 5). Trade it only on dealer-confirmed levels, as a carry-positive tactical position, not as a model edge.

### What would make me wrong
1. **Gasoline rebounds** in the second half of December. Every +10c on December's average pump price adds about +0.1 to the headline nowcast.
2. **Core prints 0.4+** (17% probability): a used-car or auto-insurance surprise. Used vehicles are the largest source of our core error, and there is no free Manheim data.
3. **Seasonal factors are revised with the January CPI release** (February). The SA history and our projected factors move; the NSA index TIPS settle on does not.
4. **The Jan-31/Jan-33 residual is mark noise.** The spread has a 1.6-day half-life in daily FedInvest marks, and 4.2bp is its 63-day high. Verify on dealer runs before trading.
5. **Net CPI exposure.** The pair is net short $7.6mm of index-linked value, so a +0.1% NSA surprise costs about $8k. If you want only the pure RV, hedge with a December or January CPI fixing swap.

<sub>Track record, Oct 2015–Nov 2026, real time (ALFRED vintages, nowcast made the day before release):
- **Headline RMSE 0.141pp** vs Cleveland Fed 0.157pp (DM p=0.045, marginal: 0.08 without the single best month); since 2023, 0.094pp vs 0.123pp.
- **Rounded-print hit rate** 40% vs 32%.
- **Core RMSE 0.149pp**, tying AR(1) at 0.149pp and ahead of Cleveland Fed at 0.164pp (not significant).

Full method, data and caveats are in README and RESULTS.</sub>
