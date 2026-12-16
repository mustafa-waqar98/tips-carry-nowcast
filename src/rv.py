"""Breakevens, seasonality/carry adjustment, deflation floor and rich/cheap.

Quoting convention. A TIPS breakeven is quoted as

    breakeven = matched-maturity nominal yield - TIPS real yield

both as semiannual street yields. The matched nominal yield here is the
Treasury par yield curve (constant maturity) interpolated at the TIPS's
maturity, on the same date as the TIPS price.

Three adjustments separate value from illusions:

1. Seasonality. A TIPS's principal is indexed to the NSA reference CPI on
   its maturity date. A bond whose final fixing lands in a seasonally high
   month (April maturities fix on Jan/Feb CPI) gets a built-in seasonal boost
   versus one that fixes in a seasonally low month, and its raw real yield is
   lower for that reason alone. We remove it by scaling each cash flow by
   SF_ref(cash-flow date) / SF_ref(today) and solving for the yield again.
   SF_ref is the seasonal factor interpolated exactly like the reference
   CPI (3 month lag, daily interpolation). The effect is large for short
   bonds and fades with maturity (it is spread over more years).

2. Carry. Over the next 3 months a TIPS accrues known/nowcast inflation and a
   nominal bond does not. Comparing both on a 3 month forward basis (financed
   at SOFR, CPI path from the nowcast) puts every bond on the same footing:
   forward breakeven = forward nominal par yield - forward real yield.

3. Deflation floor. At maturity TIPS pay at least original par. The option
   is worth something only when the index ratio is near 1 (recently issued
   bonds). We price it as a put on the index ratio and strip it out of the
   real price before computing the yield.

Fair value: a smoothing spline of adjusted breakeven against maturity fitted
on off-the-run bonds with more than 1.5 years left; residual = rich (+) or
cheap (-) in bp of breakeven, i.e. a rich TIPS has a real yield below the curve.
"""
import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta
from scipy.interpolate import PchipInterpolator, UnivariateSpline

from src import carry as cr
from src import tips_math as tm

TENOR_YEARS = {"1M": 1 / 12, "1.5M": 1.5 / 12, "2M": 2 / 12, "3M": 0.25, "4M": 4 / 12, "6M": 0.5, "1Y": 1, "2Y": 2,
               "3Y": 3, "5Y": 5, "7Y": 7, "10Y": 10, "20Y": 20, "30Y": 30}


def nominal_curve(par_row):
    """Interpolator: years -> nominal par yield (decimal) from one row of the Treasury par curve."""
    pts = sorted((TENOR_YEARS[c], v / 100) for c, v in par_row.items() if c in TENOR_YEARS and pd.notna(v))
    x, y = zip(*pts)
    return PchipInterpolator(np.array(x), np.array(y), extrapolate=True)


def seasonal_pattern(sf_hist, years=3):
    """Average NSA/SA factor by calendar month over the last `years` years, mean 1."""
    sf = sf_hist.dropna().iloc[-12 * years:]
    pat = sf.groupby(sf.index.month).mean()
    return pat / pat.mean()


def sf_ref(date, pattern):
    """Seasonal factor of the reference CPI on a date (same lag/interpolation as ref CPI)."""
    date = pd.Timestamp(date)
    m = pd.Timestamp(date.year, date.month, 1)
    m3 = (m - relativedelta(months=3)).month
    m2 = (m - relativedelta(months=2)).month
    days = (m + relativedelta(months=1) - m).days
    return pattern[m3] + (date.day - 1) / days * (pattern[m2] - pattern[m3])


def inflation_vol(cpi_nsa, years=20):
    """Annualised vol of cumulative inflation, from 12-month log changes (decimal)."""
    s = np.log(cpi_nsa.dropna())
    yoy = (s - s.shift(12)).dropna().iloc[-12 * years:]
    return yoy.std()


def bond_rv(bond, clean, s0, nominal, pattern, paths, sofr, infl_vol, horizon=3):
    cpn, mat, base = bond["coupon"], bond["maturity_date"], bond["ref_cpi_dated_date"]
    T = tm.year_frac(s0, mat)
    y = tm.yield_from_clean(clean, s0, cpn, mat)
    ir0 = tm.index_ratio(s0, base, paths["nsa"])
    dirty = clean + tm.real_accrued(s0, cpn, mat)
    nom = float(nominal(T))
    be_raw = nom - y

    # 1. Seasonal adjustment (spot)
    sf0 = sf_ref(s0, pattern)
    y_sa = tm.yield_from_dirty_scaled(dirty, s0, cpn, mat, lambda d: sf_ref(d, pattern) / sf0)

    # 3. Deflation floor (strip option value from the real price)
    floor_nom = tm.floor_value(ir0, T, max(be_raw, 0.0), infl_vol, nom)
    dirty_ex = dirty - floor_nom / ir0
    y_exfloor = tm.yield_from_clean(dirty_ex - tm.real_accrued(s0, cpn, mat), s0, cpn, mat)
    floor_bp = (y_exfloor - y) * 1e4

    out = {"cusip": bond["cusip"], "coupon": cpn, "maturity": mat, "years": T, "clean": clean,
           "real_yield": y, "index_ratio": ir0, "nominal_par": nom, "be_raw": be_raw,
           "real_yield_sa": y_sa, "be_sa": nom - y_sa, "seasonal_adj_bp": (be_raw - (nom - y_sa)) * 1e4,
           "floor_value": floor_nom, "floor_bp": floor_bp}

    # 2. Carry: 3 month forward breakeven, both legs financed at SOFR
    s1 = cr.horizon_date(s0, horizon)
    if mat > s1 + relativedelta(months=6):
        days = (s1 - s0).days
        fin = 1 + sofr * days / cr.DAY_COUNT
        cdates = [d for d in tm.coupon_dates(mat) if s0 < d <= s1]

        def ir_path(d):
            g = tm.ref_cpi(d, paths["nsa"], rounded=False) / tm.ref_cpi(s0, paths["nsa"], rounded=False)
            return ir0 * g
        v0 = dirty * ir0
        cpn_cash = sum(100 * cpn / 2 * ir_path(d) * (1 + sofr * (s1 - d).days / cr.DAY_COUNT) for d in cdates)
        fwd_dirty_real = (v0 * fin - cpn_cash) / ir_path(s1)
        a1 = tm.real_accrued(s1, cpn, mat)
        y_fwd = tm.yield_from_clean(fwd_dirty_real - a1, s1, cpn, mat)
        sf1 = sf_ref(s1, pattern)
        y_fwd_sa = tm.yield_from_dirty_scaled(fwd_dirty_real, s1, cpn, mat, lambda d: sf_ref(d, pattern) / sf1)
        # Nominal leg: a par bond with the same maturity and coupon dates
        c_n = nom
        p_n = tm.clean_from_yield(c_n, s0, c_n, mat)
        v0_n = p_n + tm.real_accrued(s0, c_n, mat)
        cpn_n = sum(100 * c_n / 2 * (1 + sofr * (s1 - d).days / cr.DAY_COUNT) for d in cdates)
        fwd_n = v0_n * fin - cpn_n - tm.real_accrued(s1, c_n, mat)
        y_n_fwd = tm.yield_from_clean(fwd_n, s1, c_n, mat)
        out.update({"real_yield_fwd": y_fwd, "nominal_fwd": y_n_fwd, "be_fwd": y_n_fwd - y_fwd,
                    "be_fwd_sa": y_n_fwd - y_fwd_sa, "carry_adj_bp": ((y_n_fwd - y_fwd) - be_raw) * 1e4})
        # The comparison measure: forward, seasonally adjusted, floor stripped
        out["be_adj"] = out["be_fwd_sa"] - floor_bp / 1e4
    else:
        out["be_adj"] = np.nan
    out["dv01"] = tm.real_dv01(y, s0, cpn, mat) * ir0
    return out


def mark_on_the_run(universe):
    """Most recently first-issued CUSIP in each original term (5, 10, 30 year)."""
    u = universe.copy()
    u["on_the_run"] = False
    for term, g in u.groupby("term"):
        u.loc[g["original_issue_date"].idxmax(), "on_the_run"] = True
    return u


def fit_fair_value(df, col="be_adj", min_years=1.5, smooth_bp=1.5):
    """Smoothing spline of `col` vs maturity on off-the-run bonds; adds fair value and residual (bp)."""
    fit_set = df[(df["years"] > min_years) & (~df["on_the_run"]) & df[col].notna()].sort_values("years")
    x = fit_set["years"].values
    yv = fit_set[col].values * 1e4
    # merge identical maturities (spline needs strictly increasing x)
    g = pd.DataFrame({"x": x, "y": yv}).groupby("x")["y"].mean()
    spl = UnivariateSpline(g.index.values, g.values, k=3, s=len(g) * smooth_bp ** 2)
    df = df.copy()
    df["fair_be_bp"] = spl(df["years"].values)
    df["rich_cheap_bp"] = df[col] * 1e4 - df["fair_be_bp"]
    df["in_fit"] = df.index.isin(fit_set.index)
    return df, spl


def rv_table(universe, prices, s0, nominal, pattern, paths, sofr, infl_vol):
    u = mark_on_the_run(universe)
    rows = []
    for _, b in u.iterrows():
        clean = prices.get(b["cusip"])
        if clean is None or np.isnan(clean) or b["maturity_date"] <= s0 + relativedelta(months=6):
            continue  # under 6 months: yields are dominated by the known fixings
        r = bond_rv(b, clean, s0, nominal, pattern, paths, sofr, infl_vol)
        r["on_the_run"] = b["on_the_run"]
        r["term"] = b["term"]
        rows.append(r)
    df = pd.DataFrame(rows)
    df, spl = fit_fair_value(df)
    return df, spl


def spot_rv_history(universe, px_hist, par_curve, cpi_nsa, pattern, infl_vol):
    """Daily rich/cheap on the spot, seasonally adjusted, floor-stripped breakeven.

    Needs no nowcast (no forward), so it can be computed honestly for every day
    of price history: on each date only CPI published by then is used (the
    index ratio on any settlement date in the window only needs CPI published
    at least 2 weeks earlier).
    """
    u = mark_on_the_run(universe)
    out = []
    for day, g in px_hist.groupby("date"):
        if day not in par_curve.index:
            continue
        s0 = tm.settlement_date(day)
        nominal = nominal_curve(par_curve.loc[day])
        prices = g.set_index("cusip")["end_of_day"]
        rows = []
        for _, b in u.iterrows():
            clean = prices.get(b["cusip"])
            if clean is None or np.isnan(clean) or b["maturity_date"] <= s0 + relativedelta(months=6):
                continue
            cpn, mat = b["coupon"], b["maturity_date"]
            T = tm.year_frac(s0, mat)
            y = tm.yield_from_clean(clean, s0, cpn, mat)
            ir0 = tm.index_ratio(s0, b["ref_cpi_dated_date"], cpi_nsa)
            dirty = clean + tm.real_accrued(s0, cpn, mat)
            sf0 = sf_ref(s0, pattern)
            y_sa = tm.yield_from_dirty_scaled(dirty, s0, cpn, mat, lambda d: sf_ref(d, pattern) / sf0)
            nom = float(nominal(T))
            floor_nom = tm.floor_value(ir0, T, max(nom - y, 0.0), infl_vol, nom)
            y_ex = tm.yield_from_clean(dirty - floor_nom / ir0 - tm.real_accrued(s0, cpn, mat), s0, cpn, mat)
            rows.append({"date": day, "cusip": b["cusip"], "years": T, "on_the_run": b["on_the_run"],
                         "be_spot_adj": nom - y_sa - (y_ex - y), "real_yield": y, "clean": clean,
                         "dv01": tm.real_dv01(y, s0, cpn, mat) * ir0})
        df = pd.DataFrame(rows)
        if len(df) < 10:
            continue
        df, _ = fit_fair_value(df, col="be_spot_adj")
        out.append(df)
    return pd.concat(out, ignore_index=True)
