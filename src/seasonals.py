"""Seasonal factors: the bridge between SA and NSA CPI.

TIPS accrue on NSA CPI, economists and the market headline talk SA CPI. The
link is the seasonal factor:

    SF(t) = NSA index(t) / SA index(t)

so  NSA m/m = (1 + SA m/m) * SF(t) / SF(t-1) - 1.

When we nowcast month T we know SF(T-1) (both indexes are published) but not
SF(T). BLS sets the current year's factors each February by projecting them
from X-13 on past data, and they move slowly from year to year. So the natural
real-time projection is last year's factor for the same calendar month, read
from the latest vintage (which already includes the February revision):

    SF_hat(T) = SF(T-12)                       ("same month last year")

An alternative carries forward the recent drift in the factor:

    SF_hat(T) = SF(T-12) * SF(T-1) / SF(T-13)  ("drift-adjusted")

Both are tested in the real-time backtest (see evaluate.py); whichever wins
in the training period is used.
"""
import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta


def factors(nsa, sa):
    """Seasonal factor series NSA/SA, aligned on months where both exist."""
    df = pd.concat([nsa, sa], axis=1, keys=["nsa", "sa"]).dropna()
    return df["nsa"] / df["sa"]


def project_factor(sf, target, method="same_month"):
    """Projected seasonal factor for target month using only sf (known data)."""
    target = pd.Timestamp(target)
    m12 = target - relativedelta(months=12)
    if m12 not in sf.index or pd.isna(sf.get(m12)):
        # Fall back to 24 months back (e.g. after a missing print)
        m12 = target - relativedelta(months=24)
        if m12 not in sf.index:
            return np.nan
    base = sf[m12]
    if method == "same_month":
        return base
    if method == "drift":
        m1 = target - relativedelta(months=1)
        m13 = target - relativedelta(months=13)
        if m1 in sf.index and m13 in sf.index and pd.notna(sf[m1]) and pd.notna(sf[m13]):
            return base * sf[m1] / sf[m13]
        return base
    raise ValueError(method)


def sa_to_nsa_mm(sa_mm, sf_prev, sf_target):
    """Convert a SA month-over-month change (decimal) to NSA given factors."""
    return (1 + sa_mm) * sf_target / sf_prev - 1


def nsa_to_sa_mm(nsa_mm, sf_prev, sf_target):
    return (1 + nsa_mm) * sf_prev / sf_target - 1


def seasonal_profile(sf):
    """Average month-over-month seasonal move by calendar month, in percent.

    This is the 'seasonal carry' a TIPS accrues on top of trend inflation:
    e.g. January NSA CPI typically runs well above SA, December well below.
    """
    ratio = (sf / sf.shift(1) - 1) * 100
    return ratio.groupby(ratio.index.month).mean()
