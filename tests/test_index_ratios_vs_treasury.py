"""Our reference CPI and index ratios must equal Treasury's published values exactly.

Uses the cached TreasuryDirect tables (skips if they have not been downloaded).
"""
from pathlib import Path

import pandas as pd
import pytest

from src import tips_math as tm

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"


@pytest.fixture(scope="module")
def cpi():
    from src.data import fred
    try:
        return tm.fill_missing_cpi_for_tips(fred.get_series("CPIAUCNS", max_age_hours=1e9))
    except Exception:
        pytest.skip("CPI data not available")


def test_every_published_index_ratio_matches(cpi):
    ir_path = RAW / "treasury" / "index_ratios.parquet"
    u_path = RAW / "treasury" / "tips_universe.parquet"
    if not ir_path.exists() or not u_path.exists():
        pytest.skip("Treasury tables not downloaded")
    u = pd.read_parquet(u_path).set_index("cusip")
    ir = pd.read_parquet(ir_path)
    ir = ir[ir["cusip"].isin(u.index)]
    # Only dates whose CPI inputs are published
    ir = ir[[all(m in cpi.dropna().index for m in tm.ref_cpi_months_needed(d)) for d in ir["date"]]]
    assert len(ir) > 1000
    mine_ref = [tm.ref_cpi(d, cpi) for d in ir["date"]]
    mine_ir = [tm.index_ratio(d, u.loc[c, "ref_cpi_dated_date"], cpi) for c, d in zip(ir["cusip"], ir["date"])]
    assert (abs(pd.Series(mine_ref, index=ir.index) - ir["ref_cpi"]) < 1e-9).all()
    assert (abs(pd.Series(mine_ir, index=ir.index) - ir["index_ratio"]) < 1e-9).all()


def test_october_2025_fallback_matches_treasury(cpi):
    # Treasury's published reference CPI for 1 Jan 2026 (= October 2025 CPI, which
    # BLS never published) was 325.60400; the fallback formula must reproduce it.
    assert cpi[pd.Timestamp("2025-10-01")] == 325.604
    assert tm.ref_cpi("2026-01-01", cpi) == 325.604
