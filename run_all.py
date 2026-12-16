"""Rebuild everything from scratch: data, real-time backtest, live nowcast,
TIPS carry and relative value, dashboard.

    python run_all.py            # full rebuild (backtest takes ~1-2 minutes)
    python run_all.py --no-backtest   # reuse the cached backtest

Needs a FRED API key in .env (FRED_API_KEY=... or the bare key).
"""
import argparse
import time

from src import evaluate, pipeline, viz


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-backtest", action="store_true", help="reuse cached backtest candidates")
    ap.add_argument("--as-of", default=None, help="date for the live nowcast (default today)")
    args = ap.parse_args()
    t0 = time.time()

    print("1/5 market data (TreasuryDirect, Treasury curves, SOFR, Cleveland Fed)")
    pipeline.refresh_market_data()

    print("2/5 real-time nowcast backtest (ALFRED vintages)")
    t, summary = evaluate.run(refresh=not args.no_backtest)
    print(summary.round(3).to_string())

    print("3/5 live nowcast")
    live, s = pipeline.live_nowcast(args.as_of)
    print(f"   {s['target_month']}: headline {s['head_sa_mm']:.2f}%  core {s['core_sa_mm']:.2f}%  NSA {s['nsa_level']:.3f}")

    print("4/5 TIPS carry and relative value")
    pipeline.tips_tables(live)

    print("5/5 dashboard")
    path = viz.build_dashboard()
    print(f"done in {time.time() - t0:.0f}s -> {path}")


if __name__ == "__main__":
    main()
