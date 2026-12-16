"""Stretch goal: does trading the rich/cheap residuals make money after costs?

Strategy (kept deliberately simple, decided before looking at results):

  * Every day, compute each off-the-run TIPS's rich/cheap residual (spot
    breakeven, seasonally adjusted, floor stripped, minus the smooth curve).
  * Standardise each bond's residual by its own trailing 40-day mean and std,
    using only past days (z-score).
  * Within each maturity bucket (2-7y, 7-12y, 12-30y), when the richest and
    cheapest z-scores are more than 3 apart, buy the cheapest TIPS and sell the
    richest, real-DV01 neutral (hedge ratio = DV01 long / DV01 short).
  * Hold for 10 business days, then close. One trade per bucket at a time.

P&L is total return in money per 100 face of the long bond:
  price change x index ratio + accrued + coupons + index-ratio accrual,
  minus SOFR financing on the cash invested (and plus it on the short).
Index ratios use published CPI, so the carry and the seasonal accrual are in it.

Costs: half the FedInvest buy/sell spread on each leg at entry and at exit.
FedInvest buy/sell prices are TreasuryDirect's indications, not dealer
markets, so a second run doubles the costs as a stress test.

Caveats, stated up front: the universe is today's outstanding TIPS (bonds that
matured in 2025-2026 are missing: survivorship), seasonal factors come from the
latest vintage, and roughly two years of history is a short sample.
"""
import numpy as np
import pandas as pd

from src import tips_math as tm

BUCKETS = [(2, 7), (7, 12), (12, 30)]
Z_WINDOW = 40
ENTRY = 3.0
HOLD = 10
# The backtest uses the contiguous daily FedInvest history from this date. The
# price cache also holds scattered older days (the seasonal strategy's entry
# days), which must not leak into a daily strategy.
START = "2025-01-02"


def daily_total_return(px, universe, cpi, sofr):
    """Total return in money per 100 face for each bond from day t to the next price day."""
    u = universe.set_index("cusip")
    px = px.dropna(subset=["end_of_day"]).sort_values("date")
    days = sorted(px["date"].unique())
    wide = px.pivot_table(index="date", columns="cusip", values="end_of_day")
    rows = []
    for d0, d1 in zip(days[:-1], days[1:]):
        s0, s1 = tm.settlement_date(d0), tm.settlement_date(d1)
        r = sofr[sofr.index <= d0].iloc[-1] / 100
        for c in wide.columns:
            p0, p1 = wide.at[d0, c], wide.at[d1, c]
            if np.isnan(p0) or np.isnan(p1) or c not in u.index:
                continue
            b = u.loc[c]
            if b["maturity_date"] <= s1:
                continue
            ir0 = tm.index_ratio(s0, b["ref_cpi_dated_date"], cpi)
            ir1 = tm.index_ratio(s1, b["ref_cpi_dated_date"], cpi)
            a0 = tm.real_accrued(s0, b["coupon"], b["maturity_date"])
            a1 = tm.real_accrued(s1, b["coupon"], b["maturity_date"])
            cpn = sum(100 * b["coupon"] / 2 * tm.index_ratio(cd, b["ref_cpi_dated_date"], cpi)
                      for cd in tm.coupon_dates(b["maturity_date"]) if s0 < cd <= s1)
            v0 = (p0 + a0) * ir0
            v1 = (p1 + a1) * ir1 + cpn
            fin = v0 * r * (s1 - s0).days / 360
            rows.append({"date": d0, "cusip": c, "tr": v1 - v0 - fin, "v0": v0})
    return pd.DataFrame(rows)


def run(hist, px, universe, cpi, sofr, cost_mult=1.0):
    """hist: output of rv.spot_rv_history. Returns (trades DataFrame, summary dict)."""
    h = hist[~hist["on_the_run"]].copy().sort_values("date")
    h["mu"] = h.groupby("cusip")["rich_cheap_bp"].transform(lambda s: s.shift(1).rolling(Z_WINDOW, min_periods=20).mean())
    h["sd"] = h.groupby("cusip")["rich_cheap_bp"].transform(lambda s: s.shift(1).rolling(Z_WINDOW, min_periods=20).std())
    h["z"] = (h["rich_cheap_bp"] - h["mu"]) / h["sd"]
    tr = daily_total_return(px, universe, cpi, sofr).set_index(["date", "cusip"])["tr"]
    spread = (px["buy"] - px["sell"]).abs()
    half_spread = pd.Series((spread / 2).values, index=pd.MultiIndex.from_arrays([px["date"], px["cusip"]]))
    days = sorted(h["date"].unique())
    trades = []
    busy_until = {bk: None for bk in BUCKETS}
    for i, d in enumerate(days):
        today = h[(h["date"] == d) & h["z"].notna()]
        for lo, hi in BUCKETS:
            if busy_until[(lo, hi)] is not None and d <= busy_until[(lo, hi)]:
                continue
            g = today[(today["years"] >= lo) & (today["years"] < hi)]
            if len(g) < 3:
                continue
            rich = g.loc[g["z"].idxmax()]
            cheap = g.loc[g["z"].idxmin()]
            if rich["z"] - cheap["z"] < ENTRY or i + HOLD >= len(days):
                continue
            ratio = cheap["dv01"] / rich["dv01"]
            hold_days = days[i:i + HOLD]
            pnl = 0.0
            for hd in hold_days:
                pnl += tr.get((hd, cheap["cusip"]), np.nan) - ratio * tr.get((hd, rich["cusip"]), np.nan)
            exit_day = days[i + HOLD]
            # Half the buy/sell spread (real price) on each leg at entry and exit,
            # converted to money with the index ratio.
            cost = 0.0
            u = universe.set_index("cusip")
            for dd in (d, exit_day):
                s_ = tm.settlement_date(dd)
                for c, w in ((cheap["cusip"], 1.0), (rich["cusip"], ratio)):
                    ir = tm.index_ratio(s_, u.loc[c, "ref_cpi_dated_date"], cpi)
                    cost += w * half_spread.get((dd, c), 0.0) * ir
            cost *= cost_mult
            trades.append({"entry": d, "exit": exit_day, "bucket": f"{lo}-{hi}y", "long": cheap["cusip"],
                           "short": rich["cusip"], "z_gap": rich["z"] - cheap["z"],
                           "resid_gap_bp": rich["rich_cheap_bp"] - cheap["rich_cheap_bp"],
                           "hedge_ratio": ratio, "pnl": pnl, "cost": cost, "net": pnl - cost,
                           "pnl_bp": pnl / cheap["dv01"], "net_bp": (pnl - cost) / cheap["dv01"]})
            busy_until[(lo, hi)] = exit_day
    t = pd.DataFrame(trades)
    if t.empty:
        return t, {"n_trades": 0}
    summ = {
        "n_trades": len(t), "hit_rate_net": float((t["net"] > 0).mean()),
        "mean_gross_bp": float(t["pnl_bp"].mean()), "mean_net_bp": float(t["net_bp"].mean()),
        "median_net_bp": float(t["net_bp"].median()), "std_net_bp": float(t["net_bp"].std()),
        "t_stat_net": float(t["net_bp"].mean() / (t["net_bp"].std() / np.sqrt(len(t)))) if len(t) > 1 else np.nan,
        "total_net_bp": float(t["net_bp"].sum()), "cost_mult": cost_mult,
        "first": str(t["entry"].min().date()), "last": str(t["exit"].max().date()),
    }
    return t, summ


def load_cached_prices(start=START):
    """Every FedInvest day from `start` cached under data/raw/treasury/fedinvest/ (complete days only)."""
    from src.config import DATA_RAW
    frames = []
    for f in sorted((DATA_RAW / "treasury" / "fedinvest").glob("*.csv")):
        df = pd.read_csv(f, parse_dates=["date", "maturity_date"])
        if df["end_of_day"].notna().any() and (df["end_of_day"] > 0).any():
            frames.append(df)
    px = pd.concat(frames, ignore_index=True)
    px.loc[px["end_of_day"] <= 0, "end_of_day"] = np.nan
    return px[px["date"] >= pd.Timestamp(start)].reset_index(drop=True)


def run_full():
    """Build the long daily RV history and run the strategy at 1x and 2x costs."""
    import json
    import warnings
    warnings.filterwarnings("ignore")
    from src import carry as cr
    from src import nowcast as nc
    from src import rv
    from src.config import DATA_RAW, OUTPUTS
    from src.data import curves

    u = pd.read_parquet(DATA_RAW / "treasury" / "tips_universe.parquet")
    px = load_cached_prices()
    px = px[px["cusip"].isin(u["cusip"])]
    par = curves.treasury_par_curve()
    sofr = curves.sofr()["SOFR"].dropna()
    live = json.loads((OUTPUTS / "nowcast_live.json").read_text())
    from src.data import fred
    cpi = tm.fill_missing_cpi_for_tips(fred.get_series("CPIAUCNS"))
    sa = fred.get_series("CPIAUCSL")
    pattern = rv.seasonal_pattern((cpi / sa).dropna())
    vol = rv.inflation_vol(cpi)
    hist = rv.spot_rv_history(u, px, par, cpi, pattern, vol)
    hist.to_csv(OUTPUTS / "rv_history_long.csv", index=False)
    results = {}
    for mult in (1.0, 2.0):
        trades, summ = run(hist, px, u, cpi, sofr, cost_mult=mult)
        trades.to_csv(OUTPUTS / f"rv_backtest_trades_cost{mult:g}x.csv", index=False)
        results[f"cost_{mult:g}x"] = summ
    results["days"] = int(hist["date"].nunique())
    results["first_day"] = str(hist["date"].min().date())
    results["last_day"] = str(hist["date"].max().date())
    (OUTPUTS / "rv_backtest_summary.json").write_text(json.dumps(results, indent=2))
    return results


if __name__ == "__main__":
    print(run_full())
