# PLAN

Goal: a real-time CPI nowcast (SA and NSA, with distributions) feeding TIPS
carry and seasonality/carry-adjusted breakeven relative value, built for an
inflation desk.

## Milestones

| # | Target time | Milestone | Done when |
|---|---|---|---|
| M0 | 0:10 | Plan, skeleton, FRED client, data subagents launched | PLAN.md, DECISIONS.md committed |
| M1 | 1:30 | v1: real-time nowcast backtest on a few components; exact index ratios and carry for every TIPS | tests pass, pushed |
| M2 | 2:15 | Core nowcast complete: 12 components, SA and NSA, seasonal factors, distributions, Cleveland Fed / RW / AR benchmarks, DM tests | outputs/nowcast_eval*.csv |
| M3 | 2:40 | Core TIPS complete: carry split (real, inflation via nowcast vs flat BE, SOFR financing, seasonal part), bond-by-bond breakevens, fair-value curve, rich/cheap with floor and on-the-run handling | outputs/carry_table.csv, outputs/rv_table.csv |
| M4 | 3:00 | Dashboard (single HTML, story order) and screenshot | outputs/dashboard.html, docs/dashboard.png |
| M5 | 3:40 | DESK_NOTE, README, LEARNING, Substack draft, RESULTS, RESUME, LICENSE, CI | files exist and are accurate |
| M6 | 4:00 | Clean-clone rerun, look-ahead tests, skeptical self-review, final push | SELF_REVIEW.md, pushed |
| S | if time | Stretch: residual seasonality, regime breakdown, DV01-neutral backtest, data/manual templates | |

## Work split

- Me (main session): FRED client, tips_math + tests, vintages, seasonals, nowcast, evaluation, carry, rv, dashboard, writing.
- Subagent 1: TreasuryDirect TIPS universe, FedInvest daily prices, Treasury published index ratios.
- Subagent 2: Cleveland Fed nowcast history, Zillow and Apartment List rent indices, GSW and Treasury par curves.
- Subagent 3: verified catalog of FRED series IDs for CPI components (SA and NSA), PPI leaders, EIA fuel prices, and their release timing.

## Layout

src/config.py, src/data/{fred,treasury,cleveland,rents,curves,catalog}.py,
src/{vintages,seasonals,nowcast,evaluate,tips_math,carry,rv,viz}.py,
run_all.py, update_daily.py, tests/.
