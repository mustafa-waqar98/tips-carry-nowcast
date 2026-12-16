"""Light sanity checks on the TreasuryDirect downloads.

These read the parquet files written by `python -m src.data.treasury` and
skip if they are not there (e.g. on a fresh clone without data).
"""
import pandas as pd
import pytest

from src.config import DATA_RAW

TREASURY = DATA_RAW / "treasury"


def _load(name):
    path = TREASURY / name
    if not path.exists():
        pytest.skip(f"{path} not downloaded")
    return pd.read_parquet(path)


@pytest.fixture(scope="module")
def universe():
    return _load("tips_universe.parquet")


@pytest.fixture(scope="module")
def prices():
    return _load("fedinvest_prices.parquet")


@pytest.fixture(scope="module")
def ratios():
    return _load("index_ratios.parquet")


def test_universe_fields(universe):
    assert universe["cusip"].is_unique
    assert universe["coupon"].between(0, 0.04).all()
    assert universe["ref_cpi_dated_date"].between(150, 400).all()
    assert (universe["maturity_date"] > universe["dated_date"]).all()
    # Reopenings should all report the original issue's reference CPI.
    assert universe["ref_cpi_consistent"].all()


def test_every_tips_priced_on_latest_date(universe, prices):
    latest = prices["date"].max()
    tips = prices[(prices["date"] == latest) & (prices["security_type"] == "TIPS")]
    priced = set(tips.loc[tips["end_of_day"].notna(), "cusip"])
    assert set(universe["cusip"]) <= priced
    # Real clean prices of outstanding TIPS sit well inside this range.
    assert tips["end_of_day"].between(30, 130).all()


def test_price_history_length(prices):
    assert prices["date"].nunique() >= 60
    assert not prices.duplicated(["date", "cusip"]).any()


def test_index_ratio_ranges(ratios):
    assert ratios["index_ratio"].between(0.9, 2.2).all()
    assert ratios["ref_cpi"].between(150, 400).all()
    assert not ratios.duplicated(["cusip", "date"]).any()


def test_index_ratio_matches_ref_cpi_over_base(universe, ratios):
    # Treasury's index ratio is ref CPI / ref CPI on dated date, rounded to 5 dp.
    x = ratios.merge(universe[["cusip", "ref_cpi_dated_date"]], on="cusip")
    implied = (x["ref_cpi"] / x["ref_cpi_dated_date"]).round(5)
    assert (implied - x["index_ratio"]).abs().max() < 1e-9


def test_published_text_kept_exactly(ratios):
    # Floats must equal the published strings, and 5 decimals are published.
    assert (ratios["index_ratio_text"].astype(float) == ratios["index_ratio"]).all()
    assert ratios["index_ratio_text"].str.match(r"^\d\.\d{5}$").all()
    assert ratios["ref_cpi_text"].str.match(r"^\d{3}\.\d{5}$").all()
