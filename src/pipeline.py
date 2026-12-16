"""End-to-end steps used by run_all.py and update_daily.py."""
import json
import warnings

import numpy as np
import pandas as pd

from src import carry as cr
from src import evaluate as ev
from src import nowcast as nc
from src import rv
from src import tips_math as tm
from src.config import DATA_RAW, OUTPUTS
from src.data import cleveland, curves, treasury

warnings.filterwarnings("ignore")


def refresh_market_data(n_days=65):
    """TIPS universe, FedInvest prices, Treasury index ratios, curves, SOFR."""
    uni = treasury.tips_universe()
    uni.to_parquet(DATA_RAW / "treasury" / "tips_universe.parquet", index=False)
    end = treasury.latest_price_date()
    start = end - pd.tseries.offsets.BDay(n_days)
    hist = treasury.fedinvest_history(start, end)
    hist.to_parquet(DATA_RAW / "treasury" / "fedinvest_prices.parquet")
    tables = treasury.index_ratio_tables()
    tables.to_parquet(DATA_RAW / "treasury" / "index_ratios.parquet")
    curves.treasury_par_curve(max_age_hours=0)
    curves.treasury_real_par_curve(max_age_hours=0)
    curves.sofr(max_age_hours=0)
    cleveland.nowcast_history(max_age_hours=0)


def market_inputs():
    u = pd.read_parquet(DATA_RAW / "treasury" / "tips_universe.parquet")
    px = pd.read_parquet(DATA_RAW / "treasury" / "fedinvest_prices.parquet")
    px = px[px["cusip"].isin(u["cusip"])]
    day = px.dropna(subset=["end_of_day"])["date"].max()
    par = curves.treasury_par_curve()
    sofr_s = curves.sofr()["SOFR"].dropna()
    sofr = sofr_s[sofr_s.index <= day].iloc[-1] / 100
    return u, px, day, par, sofr


def live_nowcast(as_of=None):
    live = nc.nowcast_live(as_of)
    summary = {
        "as_of": str(live["as_of"].date()), "target_month": live["target"].strftime("%Y-%m"),
        "head_sa_mm": live["head_sa_mm"], "core_sa_mm": live["core_sa_mm"],
        "sigma_head": live["sigma_head"], "sigma_core": live["sigma_core"],
        "nsa_level": live["nsa_level"], "nsa_mm": live["nsa_mm"], "sigma_nsa_level": live["sigma_nsa_level"],
        "nsa_prev": live["nsa_prev"], "sf_target": live["sf_T"],
        "next_month": live["target2"].strftime("%Y-%m"), "head2_sa_mm": live["head2_sa_mm"],
        "core2_sa_mm": live["core2_sa_mm"], "nsa_level2": live["nsa_level2"], "nsa2_mm": live["nsa2_mm"],
        "sigma_nsa_level2": live["sigma_nsa_level2"],
        "band_method": live["band_method"],
        "nsa_level_quantiles": {str(k): v for k, v in live["nsa_level_quantiles"].items()},
        "nsa_level2_quantiles": {str(k): v for k, v in live["nsa_level2_quantiles"].items()},
        "models": live["models"], "core_rule": live["core_rule"],
        "core_bottom_up": live["core_bottom_up"], "core_ar1": live["core_ar1"],
    }
    try:
        cf = cleveland.latest_nowcast()
        row = cf[cf["target_month"] == live["target"]]
        if len(row):
            summary["cleveland_head"] = float(row["cpi_mom"].iloc[0])
            summary["cleveland_core"] = float(row["core_cpi_mom"].iloc[0])
            summary["cleveland_date"] = str(pd.Timestamp(row["nowcast_date"].iloc[0]).date())
    except Exception as e:  # the comparison is optional
        summary["cleveland_error"] = str(e)
    (OUTPUTS / "nowcast_live.json").write_text(json.dumps(summary, indent=2, default=float))
    probs = pd.DataFrame({"print": ev.BUCKETS, "p_headline": live["head_probs"].values,
                          "p_core": live["core_probs"].values})
    probs.to_csv(OUTPUTS / "nowcast_live_probs.csv", index=False)
    live["leaves"].to_csv(OUTPUTS / "nowcast_live_components.csv")
    return live, summary


def tips_tables(live):
    u, px, day, par, sofr = market_inputs()
    s0 = tm.settlement_date(day)
    prices = px[px["date"] == day].set_index("cusip")["end_of_day"]
    paths = cr.cpi_paths(live)
    pattern = rv.seasonal_pattern(live["sf_hist"])
    vol = rv.inflation_vol(paths["nsa"])
    nominal = rv.nominal_curve(par.loc[day])
    rvt, spline = rv.rv_table(u, prices, s0, nominal, pattern, paths, sofr, vol)
    be = dict(zip(rvt["cusip"], rvt["be_raw"]))
    ct = cr.carry_table(u, prices, s0, paths, sofr, be)
    ct.to_csv(OUTPUTS / "carry_table.csv", index=False)
    rvt.to_csv(OUTPUTS / "rv_table.csv", index=False)
    hist = rv.spot_rv_history(u, px, par, paths["nsa"][:live["last_released"]], pattern, vol)
    hist.to_csv(OUTPUTS / "rv_history.csv", index=False)
    sig = rv.pair_signal(hist, rvt, ct, px[px["date"] == day], s0)
    (OUTPUTS / "rv_pair_signal.json").write_text(json.dumps(sig, indent=2, default=float))
    meta = {"price_date": str(day.date()), "settle": str(s0.date()), "sofr": sofr, "infl_vol": vol,
            "seasonal_pattern": {int(k): v for k, v in pattern.items()}}
    (OUTPUTS / "tips_meta.json").write_text(json.dumps(meta, indent=2, default=float))
    return ct, rvt, hist, meta
