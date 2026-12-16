# Test fixtures

These files let the data-dependent tests run in CI without network access or an
API key. CI sets `TIPS_DATA_RAW=tests/fixtures/raw` and `TIPS_OFFLINE=1`
(see `src/config.py` and `.github/workflows/tests.yml`).

| Path | What it is | Source and terms |
|---|---|---|
| `treasury_index_ratios_2026-02_2027-01.csv` | Every published reference CPI and index ratio for the outstanding TIPS, Feb 2026 to Jan 2027: 9,419 CUSIP-days, values as printed | TreasuryDirect daily index ratio tables. US government work, public domain. |
| `raw/treasury/` | TIPS universe, three months of index ratio tables, recent FedInvest end-of-day prices | TreasuryDirect. Public domain. |
| `raw/fred/` | Cached FRED/ALFRED pulls: CPI-U indexes and their vintages, PPI vintages, EIA fuel prices | Retrieved through the FRED API (Federal Reserve Bank of St. Louis). The underlying series are published by BLS and EIA, US government works in the public domain. |
| `raw/rents/` | **Synthetic** national rent series in the same format as the Zillow and Apartment List files | Generated from a seeded random walk. They are not Zillow or Apartment List data, which cannot be redistributed. The look-ahead test only checks that data published after the nowcast date cannot move the nowcast, which holds on any data. |
| `processed/` | The backtest's candidate nowcasts and first-release component changes | Results of this project's own code. |

The GSW yield curve tests (`tests/test_curves.py`) still skip in CI: they need the
Federal Reserve's GSW curve files, which are not included here.
