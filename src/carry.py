"""TIPS carry over 1 and 3 months, split into the pieces a desk cares about.

Hold 100 face of a TIPS from settlement s0 to s1, financed in repo at SOFR,
with the real yield unchanged. Settlement cash today is

    V0 = (real clean P0 + real accrued A0) * IR0

and the position is worth at s1 (plus any coupon received on the way)

    V1 = (P(y0, s1) + A1) * IR1 + coupon * IR(coupon date)

Total carry = V1 - V0 - V0 * SOFR * days / 360, split as:

    real carry        = (P(y0,s1) + A1 + real coupon) * IR0 - V0
                        coupon accrual and roll down at a constant real yield
    inflation accrual = (P(y0,s1) + A1) * (IR1 - IR0) + coupon * (IRc - IR0)
                        what CPI indexation adds; depends on the CPI path
    financing         = - V0 * SOFR * days / 360

The inflation accrual is computed under three CPI paths:

    flat BE   IR grows smoothly at the bond's own breakeven: what most screens assume
    trend     IR follows our SA nowcast (no seasonality)
    NSA       IR follows our NSA nowcast: what the bond will actually accrue

    seasonal part   = NSA - trend      (pure calendar effect: not value)
    nowcast vs BE   = trend - flat BE  (a real view on inflation vs what is priced)

Because of the 3 month lag, carry to mid-January is fully known today (it
depends on the October and November CPI prints that are already out). Carry to
mid-March depends on December CPI (our nowcast) and January CPI (our forecast).

Everything is per 100 face, and also expressed in basis points of real yield
by dividing by the bond's DV01 (per 100 face, inflation adjusted).
"""
import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

from src import tips_math as tm

DAY_COUNT = 360  # SOFR / repo convention: actual/360


def cpi_paths(live):
    """Monthly CPI paths from the live nowcast.

    nsa:   published NSA (with Treasury's fallback for Oct 2025) + nowcast month
           + forecast month after it.
    trend: a seasonally clean path at the same level: SA index scaled by the
           average NSA/SA ratio of the last 12 months, extended with the SA
           nowcasts. Only its month-to-month growth matters.
    """
    nsa = tm.fill_missing_cpi_for_tips(live["nsa_hist"]).copy()
    nsa[live["target"]] = round(live["nsa_level"], 3)
    nsa[live["target2"]] = round(live["nsa_level2"], 3)
    sa = live["sa_hist"].copy()
    sa = sa.reindex(pd.date_range(sa.index.min(), sa.index.max(), freq="MS")).interpolate()
    sa[live["target"]] = live["sa_prev"] * (1 + live["head_sa_mm"] / 100)
    sa[live["target2"]] = sa[live["target"]] * (1 + live["head2_sa_mm"] / 100)
    k = (live["nsa_hist"] / live["sa_hist"]).dropna().iloc[-12:].mean()
    trend = sa * k
    return {"nsa": nsa.sort_index(), "trend": trend.sort_index()}


def horizon_date(s0, months):
    d = pd.Timestamp(s0) + relativedelta(months=months)
    return d if d.weekday() < 5 and d not in tm.US_BDAY.holidays else d + tm.US_BDAY


def bond_carry(bond, clean, s0, horizon_months, paths, sofr, breakeven):
    """Carry decomposition for one bond. Returns a dict (values per 100 face)."""
    cpn, mat, base = bond["coupon"], bond["maturity_date"], bond["ref_cpi_dated_date"]
    s1 = horizon_date(s0, horizon_months)
    days = (s1 - s0).days
    y0 = tm.yield_from_clean(clean, s0, cpn, mat)
    ir0 = tm.index_ratio(s0, base, paths["nsa"])
    a0 = tm.real_accrued(s0, cpn, mat)
    v0 = (clean + a0) * ir0
    p1 = tm.clean_from_yield(y0, s1, cpn, mat)
    a1 = tm.real_accrued(s1, cpn, mat)
    coupon_dates = [d for d in tm.coupon_dates(mat) if s0 < d <= s1]
    real_cpn = 100 * cpn / 2 * len(coupon_dates)

    def ir_on(d, path):
        if path == "flat":
            return ir0 * (1 + breakeven) ** ((d - s0).days / 365.25)
        # Growth of the path's reference CPI from s0, applied to today's actual IR.
        g = tm.ref_cpi(d, paths[path], rounded=False) / tm.ref_cpi(s0, paths[path], rounded=False)
        return ir0 * g

    out = {"s1": s1, "days": days, "real_yield": y0, "ir0": ir0}
    real_carry = (p1 + a1 + real_cpn) * ir0 - v0
    financing = -v0 * sofr * days / DAY_COUNT
    for path in ("flat", "trend", "nsa"):
        ir1 = ir_on(s1, path)
        infl = (p1 + a1) * (ir1 - ir0) + sum(100 * cpn / 2 * (ir_on(d, path) - ir0) for d in coupon_dates)
        out[f"infl_{path}"] = infl
        out[f"ir1_{path}"] = ir1
    out["real_carry"] = real_carry
    out["financing"] = financing
    out["total"] = real_carry + out["infl_nsa"] + financing
    out["total_flat_be"] = real_carry + out["infl_flat"] + financing
    out["seasonal"] = out["infl_nsa"] - out["infl_trend"]
    out["nowcast_vs_be"] = out["infl_trend"] - out["infl_flat"]
    dv01 = tm.real_dv01(y0, s0, cpn, mat) * ir0
    out["dv01"] = dv01
    for k in ("real_carry", "infl_flat", "infl_nsa", "financing", "total", "total_flat_be", "seasonal", "nowcast_vs_be"):
        out[k + "_bp"] = out[k] / dv01
    # CPI months that drive the horizon accrual, and whether they are known yet
    needed = tm.ref_cpi_months_needed(s1)
    out["cpi_months"] = " & ".join(m.strftime("%b-%y") for m in needed)
    return out


def carry_table(universe, prices, s0, paths, sofr, breakevens, horizons=(1, 3)):
    rows = []
    for _, b in universe.iterrows():
        clean = prices.get(b["cusip"])
        if clean is None or np.isnan(clean):
            continue
        for h in horizons:
            # Skip a horizon that runs into the last month of the bond's life
            if b["maturity_date"] <= horizon_date(s0, h) + relativedelta(months=1):
                continue
            r = bond_carry(b, clean, s0, h, paths, sofr, breakevens.get(b["cusip"], 0.023))
            r.update({"cusip": b["cusip"], "coupon": b["coupon"], "maturity": b["maturity_date"],
                      "horizon_m": h, "clean": clean})
            rows.append(r)
    return pd.DataFrame(rows)
