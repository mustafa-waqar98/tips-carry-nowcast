# CPI nowcasting for TIPS carry and breakeven relative value

A real-time CPI nowcast (seasonally adjusted and not seasonally adjusted, with full probability distributions) feeding exact TIPS math, carry for every outstanding TIPS, and breakevens adjusted for seasonality, carry and the deflation floor.

![Dashboard](docs/dashboard_top.png)

## The problem

TIPS accrue on **non-seasonally adjusted CPI-U with a 3-month lag**, interpolated daily. So:

- a TIPS's carry over the next few months depends on CPI prints that are already out or about to be;
- the seasonal pattern in NSA CPI produces large swings in carry and front-end breakevens that look like value but are only the calendar.

A desk needs three things:
1. a good nowcast of the next NSA and SA prints;
2. the resulting carry for every bond;
3. breakevens with the carry and seasonal illusions stripped out, so that what is left is relative value.

## Headline results (all real-time, out of sample)

Each nowcast is made the day before the CPI release, using only ALFRED vintages and indicator data that existed that day. It is scored against the first print. 131 months, Oct 2015 to Nov 2026: October and November 2025 have no print (the October 2025 CPI was never published), and December 2025 drops out because the random-walk benchmark needs November 2025.

| | This nowcast | Cleveland Fed | Random walk | AR(1) |
|---|---|---|---|---|
| Headline RMSE (pp) | **0.141** | 0.157 | 0.305 | 0.272 |
| Headline rounded-print hit rate | **40%** | 32% | 11% | 19% |
| Headline RMSE 2023–2026 | **0.094** | 0.123 | 0.276 | 0.228 |
| Core RMSE (pp) | 0.149 (tie) | 0.164 | 0.160 | 0.149 |
| NSA index level RMSE | 0.147% of the index* | n/a | | |

<sub>*Top-down: SA nowcast × projected seasonal factor, 132 months. A bottom-up NSA build scores 0.158%.</sub>

Diebold-Mariano (HLN) on headline:
- beats the random walk and AR(1) at p < 0.001;
- vs Cleveland Fed p = 0.045. That is marginal and not robust: dropping the single most favourable month (June 2022) takes it to 0.08. The edge is concentrated in 2023–2026.

Core only ties AR(1) (p = 0.86). Used cars are the largest single source of core error, and they cannot be forecast without the (paid) Manheim index. Bucket probabilities come from a Student-t fitted on past real-time errors, which fixed the thin tails of the original normal bands (headline 90% bands now cover 89%, against 85%). See [RESULTS.md](RESULTS.md).

- **TIPS math is exact.** Our reference CPI and index ratio equal Treasury's published values on **all 9,419 published CUSIP-days** (Feb 2026 to Jan 2027). That includes Treasury's fallback value for the never-published October 2025 CPI (325.604).
- **Carry.** On today's nowcast, **all 50 TIPS have negative 3-month carry, against positive carry for all 50 on a flat-breakeven assumption.** On the 10-year, seasonality alone is −8bp of the −10bp. (Carry is in bp of real yield: P&L per 100 face ÷ inflation-adjusted DV01, over the horizon, not annualised.)
- **Relative value.** After seasonal, carry and floor adjustment, the breakeven curve beyond 2.5 years is smooth to within ±3bp. The front end moves by +8 to +57bp: most apparent front-end value is calendar.

**What did not work, reported in full in RESULTS:**
- **Rich/cheap RV.** A systematic DV01-neutral version of the adjusted rich/cheap signal loses after costs: 113 trades over 2025–26, +0.35bp gross, −1.19bp net per trade (t = −4.1).
- **Seasonal carry.** Trading front-end seasonal carry does not monetise, 2015–2026, using every TIPS ever issued. The nowcast projects carry 60% more accurately than a naive rule, but realised P&L is uncorrelated with carry. Even perfect CPI foresight loses money before costs on a 1-month hold (−0.3bp per trade).
- **Core.** Core ties AR(1); it does not beat it.

Current call (15 Dec 2026), for the December CPI out 13 Jan 2027: headline **0.0%** (35%), core **0.2%** (31%), NSA **334.99**. See [DESK_NOTE.md](DESK_NOTE.md).

## Approach

**Nowcast (src/nowcast.py, src/weights.py, src/seasonals.py, src/evaluate.py)**
- **12 components:** gasoline, other energy, food, rent, OER, new vehicles, used vehicles, airfares, transportation services ex airfares (contains motor vehicle insurance, which is not on FRED), medical services, other core goods, other core services.
- **Weights.** Relative-importance weights are recovered from the indexes themselves. CPI is a fixed-basket index, so the month-on-month change of an exact partition (for example, all items = the 8 major groups) is a weighted sum of its children's changes. A least-squares fit on 48 months pins the weights down to index-rounding precision, and they are rolled forward by relative prices the way BLS does. (bls.gov blocks automated downloads, so the published tables could not be used.)
- **Candidate models per component:**
  - trailing means and AR(1)s;
  - EIA gasoline and fuel prices;
  - jet fuel;
  - Zillow and Apartment List market rents at 6/9/12-month lags (the BLS 6-panel rent sample);
  - prior-month PPI (same-month PPI comes out *after* CPI).
- **Real-time selection.** Each month each component uses whichever candidate had the lowest real-time RMSE over the past 36 months. Complex models win only if they earn it.
- **SA ↔ NSA** goes through explicitly projected seasonal factors. NSA level = SA nowcast × the projected headline factor, which beat bottom-up NSA aggregation.
- **Distribution.** Each 0.1 print bucket gets a probability from a Student-t fitted only on the previous 60 real-time errors. It was chosen over a normal and a smoothed empirical distribution on out-of-sample calibration. Calibration, Brier and log scores and Diebold-Mariano tests are reported.

**TIPS (src/tips_math.py, src/carry.py, src/rv.py)**
- **Treasury conventions:**
  - reference CPI interpolation with the 3-month lag;
  - truncate to 6 decimals, then round to 5;
  - index ratio, real clean and dirty price, actual/actual accrued;
  - street real yield;
  - deflation floor on the final principal only;
  - T+1 settlement;
  - Treasury's missing-CPI fallback rule.
- **Carry** over 1m and 3m, split into real carry, inflation accrual (flat breakeven vs SA trend vs NSA nowcast) and SOFR financing. Seasonal and nowcast-vs-breakeven effects are shown separately.
- **Breakevens** against the Treasury par curve at matched maturity. They are then:
  - seasonally adjusted, by rescaling each cash flow by its reference-CPI seasonal factor;
  - carry adjusted, as a 3-month forward on both legs at SOFR;
  - floor adjusted, with a Black put on the index ratio.
- **Fair value.** A smoothing spline on off-the-run bonds gives rich/cheap residuals, with on-the-run issues flagged.

## How to run

```bash
pip install -r requirements.txt
echo "FRED_API_KEY=your_32_char_key" > .env      # free key from fred.stlouisfed.org
python run_all.py                   # everything from scratch (~5-15 min, mostly downloads)
python update_daily.py              # daily refresh: prices, nowcast, carry, RV, dashboard
pytest -q                           # tests; or offline on the fixtures:
TIPS_DATA_RAW=tests/fixtures/raw TIPS_OFFLINE=1 pytest -q
open outputs/dashboard.html
```

Outputs land in `outputs/`:
- `nowcast_eval_summary.csv`
- `nowcast_live.json`
- `carry_table.csv`
- `rv_table.csv`
- `dashboard.html`

Market fixings or zero-coupon swap quotes can be added to `data/manual/` (see its README).

## Tests

- **TIPS math:** hand-checked examples, plus all 9,419 published Treasury index ratios from Feb 2026 to Jan 2027, compared digit for digit with a committed TreasuryDirect extract.
- **Look-ahead:**
  - a perturbation test that multiplies all data published after the nowcast date by 10 and checks the nowcast does not move;
  - a positive control that it *does* move when known data change;
  - checks that model selection and error bands use only past months.
- **Carry/RV:** sanity checks.
- CI runs on every push (`.github/workflows/tests.yml`), offline, on small committed fixtures (`tests/fixtures/`): public-domain TreasuryDirect, BLS and EIA data, plus synthetic stand-ins for the rent series that cannot be redistributed. Only the yield-curve tests skip there.

## Limitations (more in RESULTS.md)

- **Core does not beat AR(1).** Used cars need Manheim data, which is paid.
- **Weights are estimated, not BLS-published.** Motor vehicle insurance has no free index.
- **Prices are TreasuryDirect FedInvest end-of-day indications,** not dealer quotes. The RV backtest is short and survivorship-biased.
- **No inflation swaps or fixings** unless you add them by hand. Breakevens are vs the Treasury par curve, not matched nominal CUSIPs.
- **Market rents and EIA data have no vintages** (mild look-ahead risk on revisions). Seasonal factors in the TIPS adjustment come from the latest vintage.

## Data and licensing

- **Code:** MIT.
- **Raw data are not committed:** FRED/ALFRED, TreasuryDirect, Treasury, Cleveland Fed, Zillow, Apartment List, EIA. The code downloads them; each source's terms apply.
- **Committed outputs** contain derived results only. The committed backtest CSV leaves out Cleveland Fed values; the dashboard plots them with attribution.

## Repo map

```
src/config.py           paths, FRED key loader
src/data/               fred (+ALFRED), treasury, cleveland, rents, curves, catalog
src/vintages.py         real-time CPI panels and the release calendar
src/weights.py          relative importance from exact partitions
src/seasonals.py        seasonal factors and SA<->NSA conversion
src/nowcast.py          component models, aggregation, live nowcast
src/evaluate.py         real-time backtest, distributions, scores, DM tests
src/tips_math.py        Treasury TIPS conventions
src/carry.py            carry decomposition
src/rv.py               breakevens, adjustments, fair value, rich/cheap
src/backtest_rv.py      DV01-neutral residual strategy backtest
src/seasonal_strategy.py  front-end seasonal carry backtest (every TIPS ever issued)
src/viz.py              dashboard
src/pipeline.py         glue for run_all.py / update_daily.py
```

See [LEARNING.md](LEARNING.md) for a plain-English walk through every module, [DECISIONS.md](DECISIONS.md) for every judgment call, and [SELF_REVIEW.md](SELF_REVIEW.md) for the objections a TIPS trader would raise and the open items.
