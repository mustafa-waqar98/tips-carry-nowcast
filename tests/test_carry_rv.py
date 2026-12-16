"""Sanity tests for carry and relative value with hand-checkable set-ups."""
import numpy as np
import pandas as pd
import pytest

from src import carry as cr
from src import rv
from src import tips_math as tm


def flat_cpi(level=300.0):
    idx = pd.date_range("2025-01-01", "2028-12-01", freq="MS")
    return pd.Series(level, index=idx)


def growing_cpi(annual=0.03):
    idx = pd.date_range("2025-01-01", "2028-12-01", freq="MS")
    return pd.Series(300.0 * (1 + annual) ** (np.arange(len(idx)) / 12), index=idx)


BOND = {"cusip": "TEST", "coupon": 0.0125, "maturity_date": pd.Timestamp("2034-01-15"),
        "ref_cpi_dated_date": 250.0}


def test_zero_inflation_zero_financing_is_pure_real_carry():
    paths = {"nsa": flat_cpi(), "trend": flat_cpi()}
    r = cr.bond_carry(BOND, 95.0, pd.Timestamp("2026-12-16"), 3, paths, sofr=0.0, breakeven=0.0)
    assert r["infl_nsa"] == pytest.approx(0.0, abs=1e-10)
    assert r["financing"] == 0.0
    assert r["seasonal"] == pytest.approx(0.0, abs=1e-10)
    # Real carry over 3 months ~ real yield * dirty price * time, in index-ratio money
    approx = r["real_yield"] * (95.0 + tm.real_accrued("2026-12-16", 0.0125, "2034-01-15")) * r["days"] / 365 * r["ir0"]
    assert r["real_carry"] == pytest.approx(approx, rel=0.03)


def test_inflation_accrual_matches_cpi_growth():
    cpi = growing_cpi(0.03)
    paths = {"nsa": cpi, "trend": cpi}
    r = cr.bond_carry(BOND, 95.0, pd.Timestamp("2026-12-16"), 3, paths, sofr=0.04, breakeven=0.03)
    # With CPI growing smoothly at 3%, NSA, trend and flat-3% paths nearly agree
    assert r["seasonal"] == pytest.approx(0.0, abs=1e-9)
    assert r["infl_nsa"] == pytest.approx(r["infl_flat"], rel=0.02)
    # Total = real carry + inflation + financing
    assert r["total"] == pytest.approx(r["real_carry"] + r["infl_nsa"] + r["financing"])


def test_seasonal_adjustment_is_zero_with_flat_pattern():
    pattern = pd.Series(1.0, index=range(1, 13))
    assert rv.sf_ref(pd.Timestamp("2027-04-15"), pattern) == 1.0
    s0 = pd.Timestamp("2026-12-16")
    dirty = 95.0 + tm.real_accrued(s0, 0.0125, "2034-01-15")
    y = tm.yield_from_clean(95.0, s0, 0.0125, "2034-01-15")
    y_sa = tm.yield_from_dirty_scaled(dirty, s0, 0.0125, "2034-01-15", lambda d: 1.0)
    assert y_sa == pytest.approx(y, abs=1e-10)


def test_seasonal_adjustment_sign():
    # If the final fixing lands in a seasonally HIGH month relative to today,
    # the bond gets a seasonal boost, so its seasonally adjusted real yield is HIGHER.
    s0 = pd.Timestamp("2026-12-16")
    dirty = 99.0
    up = tm.yield_from_dirty_scaled(dirty, s0, 0.0125, "2028-04-15", lambda d: 1.003)
    raw = tm.yield_from_dirty_scaled(dirty, s0, 0.0125, "2028-04-15", lambda d: 1.0)
    assert up > raw


def test_sf_ref_interpolates_like_ref_cpi():
    pattern = pd.Series(np.linspace(0.99, 1.01, 12), index=range(1, 13))
    # April 16 (30 days): Jan + 15/30 * (Feb - Jan)
    expect = pattern[1] + 15 / 30 * (pattern[2] - pattern[1])
    assert rv.sf_ref(pd.Timestamp("2027-04-16"), pattern) == pytest.approx(expect)


def test_fair_value_residuals_center_on_zero():
    df = pd.DataFrame({"years": np.linspace(2, 29, 30), "on_the_run": False})
    df["be_adj"] = (2.0 + 0.01 * df["years"]) / 100
    out, _ = rv.fit_fair_value(df)
    assert out["rich_cheap_bp"].abs().max() < 0.5
