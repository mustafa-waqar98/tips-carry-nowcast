"""Daily update: new prices, curves and indicator data, live nowcast, carry,
rich/cheap and dashboard. Reuses the cached backtest (rerun run_all.py after
each CPI release to add the new month to the track record).

    python update_daily.py
"""
from src import pipeline, viz


def main():
    pipeline.refresh_market_data()
    live, s = pipeline.live_nowcast()
    print(f"{s['target_month']}: headline {s['head_sa_mm']:.2f}%  core {s['core_sa_mm']:.2f}%  "
          f"NSA {s['nsa_level']:.3f} ({s['nsa_mm']:+.2f}% m/m)")
    pipeline.tips_tables(live)
    print("dashboard:", viz.build_dashboard())


if __name__ == "__main__":
    main()
