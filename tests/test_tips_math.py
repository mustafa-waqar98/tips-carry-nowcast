"""Tests for the TIPS conventions. Hand-checked numbers are worked out in the comments."""
import pandas as pd
import pytest

from src import tips_math as tm


def toy_cpi():
    # Simple made-up CPI path so the interpolation can be checked by hand.
    months = pd.date_range("2024-01-01", "2024-12-01", freq="MS")
    return pd.Series([300.0 + i for i in range(12)], index=months)  # Jan=300, Feb=301, ...


def test_treasury_rounding_truncates_then_rounds():
    # 1.2345659 -> truncate to 1.234565 -> round half up to 1.23457
    assert tm.treasury_round(1.2345659) == 1.23457
    # 1.2345649 -> truncate to 1.234564 -> round to 1.23456
    assert tm.treasury_round(1.2345649) == 1.23456
    # Truncation matters: 1.2345549999 truncates to 1.234554 -> 1.23455, not 1.23456
    assert tm.treasury_round(1.2345549999) == 1.23455


def test_ref_cpi_first_of_month_is_cpi_three_months_earlier():
    cpi = toy_cpi()
    # April 1 uses January CPI exactly.
    assert tm.ref_cpi("2024-04-01", cpi) == 300.0
    # July 1 uses April CPI (= 303).
    assert tm.ref_cpi("2024-07-01", cpi) == 303.0


def test_ref_cpi_interpolates_by_day():
    cpi = toy_cpi()
    # April 16, 2024: April has 30 days. Ref = Jan + (16-1)/30 * (Feb - Jan) = 300 + 0.5 = 300.5
    assert tm.ref_cpi("2024-04-16", cpi) == 300.5
    # March 15, 2024: March has 31 days, uses Dec(2023)... not in toy data -> must raise.
    with pytest.raises(KeyError):
        tm.ref_cpi("2024-03-15", cpi)
    # May 31, 2024: 31 days. Ref = Feb + 30/31 * (Mar - Feb) = 301 + 0.967741935 = 301.967741935
    # truncate 6dp -> 301.967741, round 5dp -> 301.96774
    assert tm.ref_cpi("2024-05-31", cpi) == 301.96774


def test_index_ratio_rounding():
    cpi = toy_cpi()
    # Ref CPI on 2024-05-31 = 301.96774; base 250 -> 1.20787096 -> trunc 1.207870 -> 1.20787
    assert tm.index_ratio("2024-05-31", 250.0, cpi) == 1.20787


def test_real_cpi_hand_check():
    # A real hand check against published CPI-U NSA (from FRED CPIAUCNS):
    # Ref CPI on Jan 15, 2025 = Oct 2024 + 14/31 * (Nov 2024 - Oct 2024)
    # Oct 2024 = 315.664, Nov 2024 = 315.493
    # = 315.664 + 0.4516129 * (-0.171) = 315.586774... -> 315.58677
    cpi = pd.Series({pd.Timestamp("2024-10-01"): 315.664, pd.Timestamp("2024-11-01"): 315.493})
    assert tm.ref_cpi("2025-01-15", cpi) == 315.58677


def test_coupon_schedule_and_accrued():
    # A Jan/Jul 15 bond maturing 2034-01-15 with a 1.75% coupon.
    prev, nxt = tm.coupon_period("2026-12-16", "2034-01-15")
    assert prev == pd.Timestamp("2026-07-15") and nxt == pd.Timestamp("2027-01-15")
    # Accrued on 2026-12-16: 154 days of 184 -> 0.875 * 154 / 184 = 0.732336956...
    assert tm.real_accrued("2026-12-16", 0.0175, "2034-01-15") == pytest.approx(0.875 * 154 / 184, abs=1e-12)
    # On a coupon date accrued is zero.
    assert tm.real_accrued("2027-01-15", 0.0175, "2034-01-15") == 0.0


def test_par_bond_prices_at_100_on_coupon_date():
    p = tm.clean_from_yield(0.0175, "2027-01-15", 0.0175, "2034-01-15")
    assert p == pytest.approx(100.0, abs=1e-9)


def test_price_yield_round_trip():
    for y in (-0.005, 0.0, 0.012, 0.025):
        p = tm.clean_from_yield(y, "2026-12-16", 0.00625, "2032-07-15")
        assert tm.yield_from_clean(p, "2026-12-16", 0.00625, "2032-07-15") == pytest.approx(y, abs=1e-10)


def test_hand_checked_one_period_price():
    # Bond with exactly one coupon left: settle 2026-10-15, matures 2027-01-15 (92 days of 92 in period... )
    # Coupon period Jul 15 -> Jan 15 has 184 days; settle Oct 15 is 92 days in, so w = 92/184 = 0.5.
    # Final coupon period: street convention is simple interest,
    # Dirty = 100.5 / (1 + w * y/2) with coupon 1% -> cash flow 100.5. At y = 2%: 100.5 / (1 + 0.5 * 0.01)
    expected_dirty = 100.5 / (1 + 0.5 * 0.01)
    assert tm.dirty_from_yield(0.02, "2026-10-15", 0.01, "2027-01-15") == pytest.approx(expected_dirty, abs=1e-10)


def test_dv01_positive_and_sensible():
    # A 10 year bond at ~2% real yield should have a DV01 of roughly 0.08 to 0.10 per 100.
    d = tm.real_dv01(0.02, "2026-12-16", 0.0175, "2036-01-15")
    assert 0.07 < d < 0.10


def test_deflation_floor():
    assert tm.principal_at_maturity(0.97) == 100.0
    assert tm.principal_at_maturity(1.25) == 125.0
    # Floor value is tiny for a seasoned bond and larger for a new issue.
    seasoned = tm.floor_value(1.30, 5, 0.023, 0.015, 0.04)
    new = tm.floor_value(1.00, 5, 0.023, 0.015, 0.04)
    assert seasoned < 1e-6 < new < 2.0


def test_settlement_skips_weekends_and_holidays():
    # Thursday 2026-12-24 -> Friday 12-25 is Christmas, then the weekend, so T+1 is Monday 12-28.
    assert tm.settlement_date("2026-12-24") == pd.Timestamp("2026-12-28")
