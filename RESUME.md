# RESUME bullets (all numbers verified in outputs/)

- Built a real-time US CPI nowcast with 12 components, using weights recovered from index arithmetic, EIA, market-rent and seasonal-factor models. Tested on 131 months of ALFRED vintages, it beat the Cleveland Fed on headline: RMSE 0.145pp vs 0.157pp; rounded-print accuracy 38% vs 32%; 0.097pp vs 0.123pp since 2023.
- Implemented Treasury TIPS conventions in Python (reference CPI, index ratio, deflation floor, the missing-CPI fallback rule). The output matches every one of 9,419 published Treasury index ratios exactly, including the October 2025 shutdown fallback.
- Decomposed 1- and 3-month carry for all 50 outstanding TIPS into real carry, CPI accrual and SOFR financing. Showed that seasonality alone is −8bp of the 10-year's −10bp 3-month carry, while a flat-breakeven screen shows +2bp. Seasonal, carry and floor adjustments moved front-end breakevens by up to 57bp. A cost-aware 2-year backtest showed that the residual rich/cheap signal lost money after costs (−1.2bp per trade).
- Backtested a front-end TIPS seasonal-carry strategy over 123 months (2015–2026), using every TIPS ever issued against matched nominals.
  - The real-time nowcast cut carry-projection error by 60% vs a naive seasonal rule (14 vs 36bp RMSE).
  - The backtest showed the market already prices the seasonal path (breakeven roll offsets carry, slope −1.0). Even perfect CPI foresight earns only +0.6bp per 1-month trade before costs.
  - The nowcast's gross P&L edge over naive was not significant.
