"""Yield curves and funding rates.

(a) Federal Reserve Gurkaynak-Sack-Wright (GSW) fitted curves
    Nominal: https://www.federalreserve.gov/data/yield-curve-tables/feds200628.csv
    TIPS:    https://www.federalreserve.gov/data/yield-curve-tables/feds200805.csv
    Both start with a block of notes; the data header is the line starting
    "Date,". Missing values are "NA" and holiday rows have all values missing.
    Parameters BETA0..BETA3, TAU1, TAU2 give the Svensson curve; the published
    zero yields (SVENYxx, TIPSYxx) are continuously compounded, in percent, and
    rounded to 4 decimals. Days where only a Nelson-Siegel curve was fitted
    have BETA3 = 0 and TAU2 = -999.99 (nominal) or BETA3/TAU2 missing (TIPS).
    The files are staff research products and are posted with a lag of a few
    days.

(b) Treasury daily par yield curve and real par yield curve, from
    home.treasury.gov, one CSV per calendar year. Yields are bond-equivalent
    percent, as of the close (about 3:30pm ET indicative bids).

(c) SOFR and its 30/90/180-day compounded averages and index, from FRED.
"""
import io
import time

import numpy as np
import pandas as pd
import requests

from src.config import DATA_RAW
from src.data import fred

CACHE = DATA_RAW / "curves"
CACHE.mkdir(parents=True, exist_ok=True)

GSW_NOMINAL_URL = "https://www.federalreserve.gov/data/yield-curve-tables/feds200628.csv"
GSW_TIPS_URL = "https://www.federalreserve.gov/data/yield-curve-tables/feds200805.csv"
TREASURY_URL = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
                "daily-treasury-rates.csv/{year}/all?type={kind}&field_tdr_date_value={year}&page&_format=csv")
PARAMS = ["BETA0", "BETA1", "BETA2", "BETA3", "TAU1", "TAU2"]


def _fresh(path, max_age_hours):
    return path.exists() and (time.time() - path.stat().st_mtime) < max_age_hours * 3600


def _download(url, path, max_age_hours):
    """Download url to path unless a fresh copy is already there. Returns the bytes."""
    if not _fresh(path, max_age_hours):
        r = requests.get(url, timeout=180)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path.read_bytes()


# ---------------------------------------------------------------- GSW curves

def _read_gsw(content):
    """Parse a GSW csv: skip the notes block and read from the "Date," header."""
    text = content.decode("utf-8", errors="replace")
    lines = text.splitlines()
    header = next(i for i, line in enumerate(lines) if line.startswith("Date,"))
    df = pd.read_csv(io.StringIO("\n".join(lines[header:])), na_values=["NA"],
                     index_col="Date", parse_dates=True)
    # Holiday rows carry no parameters at all; drop them.
    return df.dropna(subset=["BETA0"]).sort_index()


def gsw_curve(max_age_hours=24):
    """GSW nominal curve: daily BETA0..BETA3, TAU1, TAU2 and SVENY01..SVENY30.

    DataFrame indexed by date (1961-06-14 onward). Zero yields in percent,
    continuously compounded.
    """
    pq = CACHE / "gsw_nominal.parquet"
    if _fresh(pq, max_age_hours):
        return pd.read_parquet(pq)
    df = _read_gsw(_download(GSW_NOMINAL_URL, CACHE / "feds200628.csv", max_age_hours))
    zeros = [f"SVENY{n:02d}" for n in range(1, 31)]
    out = df[PARAMS + zeros]
    out.to_parquet(pq)
    return out


def gsw_tips_curve(max_age_hours=24):
    """GSW TIPS (real) curve: daily BETA0..BETA3, TAU1, TAU2 and TIPSY02..TIPSY20.

    Same Svensson form as the nominal curve, so gsw_zero_yield works on its
    rows. Starts 1999-01-04; zero yields only from 2 years out. The file also
    has breakevens (BKEVENxx), which we keep since they are handy for checks.
    """
    pq = CACHE / "gsw_tips.parquet"
    if _fresh(pq, max_age_hours):
        return pd.read_parquet(pq)
    df = _read_gsw(_download(GSW_TIPS_URL, CACHE / "feds200805.csv", max_age_hours))
    zeros = [f"TIPSY{n:02d}" for n in range(2, 21)]
    bkeven = [f"BKEVEN{n:02d}" for n in range(2, 21)]
    out = df[PARAMS + zeros + bkeven]
    out.to_parquet(pq)
    return out


def gsw_zero_yield(params_row, maturities_years):
    """Svensson zero-coupon yield (continuously compounded, percent).

        y(n) = b0
             + b1 * (1 - e^{-n/t1}) / (n/t1)
             + b2 * [(1 - e^{-n/t1}) / (n/t1) - e^{-n/t1}]
             + b3 * [(1 - e^{-n/t2}) / (n/t2) - e^{-n/t2}]

    params_row: anything indexable by BETA0..BETA3, TAU1, TAU2 (a row of
    gsw_curve() or gsw_tips_curve(), or a dict). When BETA3 is 0 or missing the
    fit was plain Nelson-Siegel and the last term is dropped (TAU2 is then a
    -999.99 placeholder or missing).
    maturities_years: a number or list/array of maturities in years (> 0).
    Returns a float for a scalar input, otherwise a Series indexed by maturity.
    """
    b0, b1, b2, b3 = (float(params_row[k]) for k in ("BETA0", "BETA1", "BETA2", "BETA3"))
    t1, t2 = float(params_row["TAU1"]), float(params_row["TAU2"])
    n = np.atleast_1d(np.asarray(maturities_years, dtype=float))

    x1 = n / t1
    slope = (1 - np.exp(-x1)) / x1
    y = b0 + b1 * slope + b2 * (slope - np.exp(-x1))
    if np.isfinite(b3) and b3 != 0:
        x2 = n / t2
        y = y + b3 * ((1 - np.exp(-x2)) / x2 - np.exp(-x2))

    if np.ndim(maturities_years) == 0:
        return float(y[0])
    return pd.Series(y, index=pd.Index(n, name="maturity_years"))


# ---------------------------------------------------------------- Treasury par curves

def _tenor_name(col):
    """'1 Mo' -> '1M', '1.5 Month' -> '1.5M', '10 Yr' / '10 YR' -> '10Y'."""
    num, unit = col.split()
    return num + ("M" if unit.lower().startswith("mo") else "Y")


def treasury_par_curve(years=(2025, 2026), real=False, max_age_hours=12):
    """Treasury daily par yield curve (real=False) or real par yield curve (real=True).

    DataFrame indexed by date, columns are tenors such as 1M, 1.5M, 2M, ..., 30Y
    (nominal) or 5Y, 7Y, 10Y, 20Y, 30Y (real), in percent. Past years are cached
    for good; the current year is refreshed after max_age_hours.
    """
    kind = "daily_treasury_real_yield_curve" if real else "daily_treasury_yield_curve"
    this_year = pd.Timestamp.today().year
    frames = []
    for year in years:
        path = CACHE / f"{kind}_{year}.csv"
        age = max_age_hours if year >= this_year else 24 * 365 * 100
        content = _download(TREASURY_URL.format(year=year, kind=kind), path, age)
        df = pd.read_csv(io.BytesIO(content))
        df["Date"] = pd.to_datetime(df["Date"], format="%m/%d/%Y")
        frames.append(df.set_index("Date"))
    out = pd.concat(frames).sort_index()
    out = out[~out.index.duplicated(keep="last")]
    out.columns = [_tenor_name(c) for c in out.columns]
    out.index.name = "date"
    out.to_parquet(CACHE / f"{'treasury_real_par' if real else 'treasury_par'}.parquet")
    return out


def treasury_real_par_curve(years=(2025, 2026), max_age_hours=12):
    """Shortcut for treasury_par_curve(real=True)."""
    return treasury_par_curve(years, real=True, max_age_hours=max_age_hours)


# ---------------------------------------------------------------- SOFR

SOFR_SERIES = ["SOFR", "SOFR30DAYAVG", "SOFR90DAYAVG", "SOFR180DAYAVG", "SOFRINDEX"]


def sofr(max_age_hours=12):
    """Daily SOFR (percent) plus the NY Fed 30/90/180-day compounded averages
    and the SOFR index, from FRED. DataFrame indexed by date.

    There is no official forward-looking term SOFR on FRED (CME Term SOFR is
    licensed). The backward-looking averages are the usable proxies: they tell
    you what financing cost over the past 1/3/6 months, which for carry over a
    short horizon is close to the overnight rate anyway.
    Note the averages are dated by publication day, so SOFR30DAYAVG on day D
    covers (approximately; checked against SOFR) the 30 calendar days ending
    the day before D, since SOFR for a day is itself published the next morning.
    """
    df = pd.concat({s: fred.get_series(s, max_age_hours=max_age_hours) for s in SOFR_SERIES}, axis=1)
    df = df.dropna(how="all")
    df.index.name = "date"
    df.to_parquet(CACHE / "sofr.parquet")
    return df


if __name__ == "__main__":
    for name, df in [("gsw_nominal", gsw_curve(0)), ("gsw_tips", gsw_tips_curve(0)),
                     ("treasury_par", treasury_par_curve(max_age_hours=0)),
                     ("treasury_real_par", treasury_real_par_curve(max_age_hours=0)),
                     ("sofr", sofr())]:
        print(name, df.shape, df.index[0].date(), df.index[-1].date())
    row = gsw_curve().iloc[-1]
    print(gsw_zero_yield(row, [1, 2, 5, 10, 30]).round(4).to_dict())
    print(row[["SVENY01", "SVENY02", "SVENY05", "SVENY10", "SVENY30"]].to_dict())
