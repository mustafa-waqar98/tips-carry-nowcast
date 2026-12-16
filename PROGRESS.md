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

- M6: RV backtest on 487 FedInvest days (loses after costs, reported), RESULTS, RESUME, look-ahead experiment, SELF_REVIEW.
- Clean-clone rerun: fresh `git clone` + `python run_all.py` found one bug (TIPS universe not saved by the pipeline), fixed, rerun exits 0 and reproduces the eval metrics to 4 decimals.

- M7 (15 Dec): weights checked against BLS; final-period yield convention fixed; seasonal carry strategy backtest 2015–2026 (`python -m src.seasonal_strategy`, about 5 minutes with cached prices). Result: loses after costs even with perfect foresight; the market prices the seasonal path; the nowcast projects accrual 60% better than naive but the P&L gain is not significant. Dashboard section 6.

## Next (ideas, not started)
- Nowcast vs market-implied CPI fixings (fixing swaps or adjacent TIPS) as the signal instead of constant-yield carry.
- Check estimated weights against the BLS relative importance table (manual download).
- Used-car leading data; dealer prices for RV; CPI fixing swaps in data/manual/.
- RV backtest: `python -m src.backtest_rv` (about 15 minutes; needs the long FedInvest cache).

## Commands to resume
    cd tips-carry-nowcast
    python run_all.py --no-backtest     # fast rebuild using cached backtest
    python run_all.py                   # full rebuild
    python update_daily.py              # daily refresh
    pytest -q
