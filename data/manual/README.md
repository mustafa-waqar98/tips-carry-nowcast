# Manual market data (fill from Bloomberg or a broker sheet)

These templates are deliberately empty. Nothing here is downloaded or invented.

## cpi_fixings.csv
CPI fixing swaps (a.k.a. "fixings") quote the market's expected NSA CPI-U index for a month.

| column | meaning | example format |
|---|---|---|
| quote_date | date of the quote | 2026-12-15 |
| fixing_month | CPI reference month the fixing settles on | 2026-12 |
| nsa_index_fixing | quoted NSA CPI-U index level | 335.100 |
| source | where it came from | BBG USSWIT / broker |
| notes | optional | |

Bloomberg: the US CPI fixing curve is on the inflation swap monitor; take the mid.

## zc_inflation_swaps.csv
Zero-coupon inflation swap rates (US CPI, NSA, 3-month lag), annual compounding.

| column | meaning | example format |
|---|---|---|
| quote_date | date of the quote | 2026-12-15 |
| tenor_years | 1, 2, 5, 10, 30 ... | 1 |
| zc_rate_pct | mid rate in percent | 2.45 |
| source | where it came from | BBG USSWIT1 Curncy |

Run `python -m src.market_implied` after filling either file: it compares the
nowcast's NSA level with the fixing for the same month (difference in index
points and in implied m/m), and the 1-year ZC rate with the nowcast-implied
year-on-year path.
