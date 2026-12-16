"""Check our Svensson formula against the zero yields the Fed publishes.

Uses the cached parquet files written by src.data.curves (run
`python -m src.data.curves` first); skips if they are missing so the test
suite never needs the network.

Tolerance: the Fed rounds SVENYxx / TIPSYxx to 4 decimals (the TIPS file then
stores them as float32), so the best any formula can do is half a unit in the
4th decimal, 5e-5 percentage points. A 1e-6 match is not possible against the
published columns. We test to 5e-5 plus float noise on fixed dates.
"""
import numpy as np
import pandas as pd
import pytest

from src.config import DATA_RAW
from src.data.curves import gsw_zero_yield

TOL = 0.5e-4 + 1e-6

NOMINAL = DATA_RAW / "curves" / "gsw_nominal.parquet"
TIPS = DATA_RAW / "curves" / "gsw_tips.parquet"


def _check(df, prefix, maturities, dates):
    for d in dates:
        row = df.loc[pd.Timestamp(d)]
        model = gsw_zero_yield(row, maturities)
        published = np.array([row[f"{prefix}{n:02d}"] for n in maturities])
        err = np.abs(model.values - published)
        assert err.max() <= TOL, f"{prefix} {d}: max error {err.max():.2e}"


@pytest.mark.skipif(not NOMINAL.exists(), reason="run python -m src.data.curves first")
def test_svensson_matches_nominal_zeros():
    df = pd.read_parquet(NOMINAL)
    # Svensson days (BETA3 != 0) across regimes, plus the latest day in the file.
    dates = ["1995-06-01", "2008-12-01", "2020-03-16", "2024-06-03", df.index[-1]]
    _check(df, "SVENY", range(1, 31), dates)


@pytest.mark.skipif(not NOMINAL.exists(), reason="run python -m src.data.curves first")
def test_nelson_siegel_days_handled():
    # Before 1980 the fit is Nelson-Siegel: BETA3 = 0 and TAU2 = -999.99.
    df = pd.read_parquet(NOMINAL)
    row = df.loc["1975-06-02"]
    assert row["BETA3"] == 0
    _check(df, "SVENY", range(1, 16), ["1975-06-02"])


@pytest.mark.skipif(not TIPS.exists(), reason="run python -m src.data.curves first")
def test_svensson_matches_tips_zeros():
    df = pd.read_parquet(TIPS)
    dates = ["2005-06-01", "2013-06-03", "2022-06-01", df.index[-1]]
    _check(df, "TIPSY", range(2, 21), dates)


def test_scalar_and_short_end():
    # A scalar maturity returns a float; as n -> 0 the yield tends to b0 + b1.
    row = {"BETA0": 4.0, "BETA1": -1.0, "BETA2": 2.0, "BETA3": 0.0, "TAU1": 1.5, "TAU2": -999.99}
    assert isinstance(gsw_zero_yield(row, 5), float)
    assert abs(gsw_zero_yield(row, 1e-8) - 3.0) < 1e-6
