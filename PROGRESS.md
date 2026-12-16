# PROGRESS

## Done (15 Dec 2026)
- M0: plan, skeleton, FRED/ALFRED client, three data subagents (Treasury, Cleveland/rents/curves, series catalog).
- M1: real-time nowcast backtest; exact TIPS index ratios (match Treasury on 9,419 CUSIP-days, incl. the Oct-2025 fallback).
- M2: 12-component nowcast with exact-partition weights, SA and NSA, distributions, Cleveland/RW/AR benchmarks, DM tests.
  Core improvement round (user request): market-rent lags, PPI and AR(1) combinations tested out of sample; core now ties AR(1).
- M3: carry decomposition for every TIPS; seasonal/carry/floor-adjusted breakevens; fair-value curve; rich/cheap; daily RV history.
- M4: dashboard (outputs/dashboard.html, docs/dashboard_*.png).
- M5: DESK_NOTE, README, LEARNING, LICENSE, Substack draft (substack/, not committed), data/manual templates.
- Tests: 37 passing (TIPS math, Treasury index ratios, look-ahead perturbation + positive control, carry/RV).

## Next
- RV strategy backtest on ~2 years of FedInvest prices (download running), then RESULTS.md and RESUME.md.
- Clean-clone rerun, deliberate look-ahead check, SELF_REVIEW.md.

## Commands to resume
    cd tips-carry-nowcast
    python run_all.py --no-backtest     # fast rebuild using cached backtest
    python run_all.py                   # full rebuild
    python update_daily.py              # daily refresh
    pytest -q
