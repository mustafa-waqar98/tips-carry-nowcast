"""TIPS math, following Treasury's own rules (31 CFR Part 356, Appendix B).

Conventions implemented here, all of which a desk will check:

1. Reference CPI. TIPS are indexed to CPI-U, NOT seasonally adjusted, with a
   3 month lag, interpolated by day of month:

       RefCPI(date) = CPI[m-3] + (day - 1) / days_in_month * (CPI[m-2] - CPI[m-3])

   where m is the month containing the date. So on the 1st of April the
   reference CPI is exactly January CPI, and during April it moves linearly
   towards February CPI. Treasury truncates to 6 decimals, then rounds to 5.

2. Index ratio = RefCPI(settlement date) / RefCPI(dated date), again truncated
   to 6 decimals and rounded to 5. The dated-date reference CPI is fixed for the
   life of the CUSIP (reopenings keep the original one).

3. Prices are quoted in REAL terms: per 100 of original (unadjusted) par.
   Settlement cash = (real clean price + real accrued) * index ratio per 100 face.

4. Real yield is the usual Treasury street yield on the real cash flows:
   semiannual compounding, actual/actual day count within the coupon period; simple interest in the final coupon period (street convention).

5. Coupons are paid on the inflation-adjusted principal with no floor. At
   maturity the principal paid is max(adjusted principal, original par): the
   deflation floor. The floor only applies to the final principal.

6. Accrued interest is actual/actual: (coupon/2) * days since last coupon /
   days in the coupon period, per 100 real par, then times the index ratio.
"""
import math
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta
from pandas.tseries.holiday import USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay
from scipy.optimize import brentq

# Treasury settles on the SIFMA / Fed calendar. The federal holiday calendar is
# a close enough proxy for the settlement-date arithmetic used here.
US_BDAY = CustomBusinessDay(calendar=USFederalHolidayCalendar())


def treasury_round(x):
    """Truncate to 6 decimals, then round half up to 5 decimals (Treasury's rule)."""
    d = Decimal(repr(float(x))).quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
    return float(d.quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP))


def _month_start(ts):
    ts = pd.Timestamp(ts)
    return pd.Timestamp(ts.year, ts.month, 1)


def ref_cpi(date, cpi_nsa, rounded=True):
    """Daily reference CPI for a date.

    cpi_nsa: Series of CPI-U NSA index levels indexed by month-start dates.
    Raises KeyError if the needed CPI months are not in the series, which is
    how we avoid silently using a CPI print that has not been published.
    """
    date = pd.Timestamp(date)
    m = _month_start(date)
    cpi_lag3 = cpi_nsa.loc[m - relativedelta(months=3)]
    cpi_lag2 = cpi_nsa.loc[m - relativedelta(months=2)]
    days_in_month = (m + relativedelta(months=1) - m).days
    value = cpi_lag3 + (date.day - 1) / days_in_month * (cpi_lag2 - cpi_lag3)
    return treasury_round(value) if rounded else value


def index_ratio(date, ref_cpi_dated, cpi_nsa):
    """Index ratio on a (settlement) date. Truncated to 6dp then rounded to 5dp."""
    return treasury_round(ref_cpi(date, cpi_nsa) / ref_cpi_dated)


def ref_cpi_months_needed(date):
    """The two CPI months that drive the reference CPI on a date."""
    m = _month_start(date)
    return m - relativedelta(months=3), m - relativedelta(months=2)


# ---------------------------------------------------------------------------
# Coupon schedule and accrued interest
# ---------------------------------------------------------------------------

def coupon_dates(maturity, dated_date=None):
    """All coupon dates, from the first one after the dated date to maturity.

    TIPS pay semiannually on the maturity day-of-month, every 6 months back
    from maturity (Jan/Jul 15, Apr/Oct 15, or Feb/Aug 15).
    """
    maturity = pd.Timestamp(maturity)
    start = pd.Timestamp(dated_date) if dated_date is not None else maturity - relativedelta(years=40)
    dates = []
    k = 0
    while True:
        d = maturity - relativedelta(months=6 * k)
        if d <= start:
            break
        dates.append(d)
        k += 1
    return sorted(dates)


def coupon_period(settle, maturity):
    """(previous coupon date, next coupon date) around a settlement date."""
    settle = pd.Timestamp(settle)
    maturity = pd.Timestamp(maturity)
    k = 0
    nxt = maturity
    while True:
        prev = maturity - relativedelta(months=6 * (k + 1))
        if prev <= settle:
            return prev, nxt
        nxt = prev
        k += 1


def real_accrued(settle, coupon, maturity):
    """Real (unadjusted) accrued interest per 100 par, actual/actual."""
    prev, nxt = coupon_period(settle, maturity)
    return 100 * coupon / 2 * (pd.Timestamp(settle) - prev).days / (nxt - prev).days


def settlement_date(trade_date, days=1):
    """T+1 settlement on the federal holiday calendar."""
    return pd.Timestamp(trade_date) + days * US_BDAY


# ---------------------------------------------------------------------------
# Real price <-> real yield
# ---------------------------------------------------------------------------

def _cash_flow_times(settle, maturity):
    """Remaining coupon dates and the fraction w of a period to the next coupon."""
    settle = pd.Timestamp(settle)
    prev, nxt = coupon_period(settle, maturity)
    w = (nxt - settle).days / (nxt - prev).days
    n = 0
    d = nxt
    while d <= pd.Timestamp(maturity):
        n += 1
        d = d + relativedelta(months=6)
    return w, n


def dirty_from_yield(real_yield, settle, coupon, maturity):
    """Real dirty price per 100 par from a real yield (decimal, e.g. 0.018)."""
    w, n = _cash_flow_times(settle, maturity)
    c = 100 * coupon / 2
    if n == 1:
        # Final coupon period: the street convention uses simple interest.
        return (100 + c) / (1 + w * real_yield / 2)
    v = 1 / (1 + real_yield / 2)
    pv = sum(c * v ** (k + w) for k in range(n))
    pv += 100 * v ** (n - 1 + w)
    return pv


def clean_from_yield(real_yield, settle, coupon, maturity):
    return dirty_from_yield(real_yield, settle, coupon, maturity) - real_accrued(settle, coupon, maturity)


def yield_from_clean(clean, settle, coupon, maturity):
    """Real yield (decimal) from a real clean price. Solved with Brent's method."""
    dirty = clean + real_accrued(settle, coupon, maturity)
    f = lambda y: dirty_from_yield(y, settle, coupon, maturity) - dirty
    return brentq(f, -0.20, 0.30, xtol=1e-12)


def real_dv01(real_yield, settle, coupon, maturity):
    """Change in real dirty price per 100 real par for a 1bp fall in real yield."""
    up = dirty_from_yield(real_yield + 0.00005, settle, coupon, maturity)
    dn = dirty_from_yield(real_yield - 0.00005, settle, coupon, maturity)
    return dn - up


def modified_duration(real_yield, settle, coupon, maturity):
    dirty = dirty_from_yield(real_yield, settle, coupon, maturity)
    return real_dv01(real_yield, settle, coupon, maturity) / dirty * 1e4


def invoice_price(clean, settle, coupon, maturity, idx_ratio):
    """Settlement cash per 100 face: (real clean + real accrued) * index ratio."""
    return (clean + real_accrued(settle, coupon, maturity)) * idx_ratio


def principal_at_maturity(idx_ratio_at_maturity, face=100.0):
    """Deflation floor: never repay less than original par."""
    return face * max(idx_ratio_at_maturity, 1.0)


# ---------------------------------------------------------------------------
# Deflation floor option value
# ---------------------------------------------------------------------------

def floor_value(idx_ratio_now, years, breakeven, infl_vol, nominal_rate):
    """Value of the deflation floor per 100 face, in nominal money today.

    The floor pays 100 * max(0, 1 - IR_T) at maturity. We model the index
    ratio at maturity as lognormal with forward IR_now * exp(breakeven * T)
    and volatility infl_vol * sqrt(T) on cumulative log inflation.
    Black put struck at 1.
    """
    if years <= 0:
        return 0.0
    fwd = idx_ratio_now * math.exp(breakeven * years)
    s = infl_vol * math.sqrt(years)
    d1 = (math.log(fwd / 1.0) + 0.5 * s * s) / s
    d2 = d1 - s
    from scipy.stats import norm
    put = norm.cdf(-d2) * 1.0 - fwd * norm.cdf(-d1)
    return 100 * math.exp(-nominal_rate * years) * put


def year_frac(start, end):
    return (pd.Timestamp(end) - pd.Timestamp(start)).days / 365.25


def nominal_yield_semiannual_from_cc(cc_yield):
    """Convert a continuously compounded zero yield (decimal) to semiannual bond equivalent."""
    return 2 * (math.exp(cc_yield / 2) - 1)


def fill_missing_cpi_for_tips(cpi_nsa):
    """Apply Treasury's fallback rule for a CPI month that BLS never published.

    31 CFR 356 Appendix B: if the CPI for a month is not reported in time,
    Treasury uses the last available index grown at the trailing 12 month rate:

        CPI_M = CPI_{M-1} * (CPI_{M-1} / CPI_{M-13}) ** (1/12)

    This matters in practice: October 2025 CPI was never published (government
    shutdown), so every reference CPI in Jan and Feb 2026 depends on this
    fallback value. The fallback is rounded to 3 decimals like a published CPI
    and is never replaced afterwards.
    """
    s = cpi_nsa.copy().sort_index()
    full = pd.date_range(s.index.min(), s.index.max(), freq="MS")
    s = s.reindex(full)
    for m in s.index[s.isna()]:
        prev = m - relativedelta(months=1)
        prev13 = m - relativedelta(months=13)
        if prev in s.index and prev13 in s.index and pd.notna(s[prev]) and pd.notna(s[prev13]):
            s[m] = round(s[prev] * (s[prev] / s[prev13]) ** (1 / 12), 3)
    return s


def cash_flows(settle, coupon, maturity):
    """Remaining real cash flows per 100 par: list of (date, amount, periods from settle)."""
    settle = pd.Timestamp(settle)
    maturity = pd.Timestamp(maturity)
    w, n = _cash_flow_times(settle, maturity)
    prev, nxt = coupon_period(settle, maturity)
    out = []
    for k in range(n):
        d = nxt + relativedelta(months=6 * k)
        amt = 100 * coupon / 2 + (100.0 if k == n - 1 else 0.0)
        out.append((d, amt, k + w))
    return out


def dirty_from_yield_scaled(real_yield, settle, coupon, maturity, scale):
    """Like dirty_from_yield, but each cash flow is multiplied by scale(date).

    Used for seasonal adjustment: scale(date) = seasonal factor of the
    reference CPI on that date relative to today's.
    """
    v = 1 / (1 + real_yield / 2)
    return sum(amt * scale(d) * v ** e for d, amt, e in cash_flows(settle, coupon, maturity))


def yield_from_dirty_scaled(dirty, settle, coupon, maturity, scale):
    f = lambda y: dirty_from_yield_scaled(y, settle, coupon, maturity, scale) - dirty
    return brentq(f, -0.20, 0.30, xtol=1e-12)
