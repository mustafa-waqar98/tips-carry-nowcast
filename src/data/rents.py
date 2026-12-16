"""Market rent indices: Zillow ZORI and Apartment List, national, monthly.

Neither source keeps vintages. Each download overwrites history (Zillow
re-smooths and re-weights, Apartment List re-estimates the latest months), so
what we get today is the current revised history, not what was known at the
time. For a real-time backtest the honest options are (a) apply the
publication lag below to the revised data and accept some look-ahead from
revisions, or (b) collect our own vintages going forward. To help with (b) we
keep each raw download under data/raw/rents/ with the retrieval date in the
file name.

Publication timing (what we could confirm, December 2026):

Zillow ZORI
    Zillow's research release calendar says monthly data (ZHVI, ZORI, ...) are
    updated on the 16th of each month. The month-M value first appears in the
    mid-(M+1) update: on 2026-12-15 the CSV ran through 2026-10 and its HTTP
    Last-Modified header was 2026-11-16. So month M is public about the 16th of
    M+1, which is usually after the CPI release for month M (around the 10th to
    15th of M+1) and so is useful for the following CPI month, not the same one.
    (Zillow's own research pages return 403 to scripts, so the calendar was
    read through a web search summary, not fetched directly.)

Apartment List
    The data page says "updated monthly" and showed "Updated December 1, 2026"
    with data through November 2026; the CSV Last-Modified was
    2026-12-01 20:18 GMT and the National Rent Report for November was dated
    December 1, 2026 (the September report was dated September 29, 2026). So
    month M is public at the very end of M or on the first business day of M+1,
    roughly two weeks before the CPI for month M.

Values:
    ZORI: dollars, the smoothed ("sm" in the file name) all-homes series
    (SFR + condo + multifamily), from 2015-01. Zillow labels months by
    month end; we relabel to month start. The SA file is pinned so that its
    latest month equals the non-SA level (checked 2026-12: both 1913.29 for
    2026-10), so the whole SA history shifts with each release; use its growth
    rates, not its levels.
    Apartment List: median rent on new leases in dollars, from 2017-01.
"""
import re
import time
from datetime import date

import pandas as pd
import requests

from src.config import DATA_RAW, OFFLINE

CACHE = DATA_RAW / "rents"
CACHE.mkdir(parents=True, exist_ok=True)

ZORI_BASE = "https://files.zillowstatic.com/research/public_csvs/zori"
ZORI_FILES = {
    False: "Metro_zori_uc_sfrcondomfr_sm_month.csv",     # smoothed, not SA
    True: "Metro_zori_uc_sfrcondomfr_sm_sa_month.csv",   # smoothed, seasonally adjusted
}
APTLIST_PAGE = "https://www.apartmentlist.com/research/category/data-rent-estimates"


def _fresh(path, max_age_hours):
    if OFFLINE:
        return path.exists()
    return path.exists() and (time.time() - path.stat().st_mtime) < max_age_hours * 3600


def _save_raw(content, stem):
    """Keep a dated copy of the raw download, so vintages build up over time."""
    path = CACHE / f"{stem}__retrieved_{date.today():%Y%m%d}.csv"
    path.write_bytes(content)
    return path


def zillow_zori(sa=False, max_age_hours=12):
    """National ZORI (United States row), monthly Series indexed by month start.

    sa=True uses Zillow's seasonally adjusted file (levels are re-pinned each
    release, see module docstring).
    """
    name = "zori_us_sa" if sa else "zori_us"
    pq = CACHE / f"{name}.parquet"
    if _fresh(pq, max_age_hours):
        return pd.read_parquet(pq)[name]

    r = requests.get(f"{ZORI_BASE}/{ZORI_FILES[sa]}", timeout=120)
    r.raise_for_status()
    raw = _save_raw(r.content, name)

    df = pd.read_csv(raw)
    us = df[df["RegionName"] == "United States"]
    if len(us) != 1:
        raise ValueError(f"Expected one United States row in {ZORI_FILES[sa]}, found {len(us)}")
    date_cols = [c for c in df.columns if re.fullmatch(r"\d{4}-\d{2}-\d{2}", c)]
    s = us[date_cols].iloc[0].astype(float)
    # Zillow labels each month by its last day; move to month start.
    s.index = pd.to_datetime(s.index).to_period("M").to_timestamp()
    s = s.dropna().rename(name)
    s.index.name = "month"
    s.to_frame().to_parquet(pq)
    return s


def _aptlist_csv_url():
    """Find this month's Rent Estimates CSV link on the Apartment List data page.

    The CSVs are Contentful assets whose URLs change every month, e.g.
    //assets.ctfassets.net/<space>/<id>/<hash>/Apartment_List_Rent_Estimates_2026_11.csv
    so we scrape the page for the newest one (not the _Summary_ file).
    """
    r = requests.get(APTLIST_PAGE, timeout=60)
    r.raise_for_status()
    urls = re.findall(
        r"((?:https:)?//assets\.ctfassets\.net/[^\"'\s\\]+/Apartment_List_Rent_Estimates_\d{4}_\d{2}\.csv)",
        r.text)
    if not urls:
        raise RuntimeError("No Apartment_List_Rent_Estimates CSV link found on the data page")
    newest = max(urls, key=lambda u: re.search(r"(\d{4})_(\d{2})\.csv$", u).groups())
    return "https:" + newest if newest.startswith("//") else newest


def apartment_list(bed_size="overall", max_age_hours=12):
    """Apartment List national median rent, monthly Series indexed by month start.

    bed_size is one of "overall", "1br", "2br".
    """
    name = f"aptlist_us_{bed_size}"
    pq = CACHE / "aptlist_us.parquet"
    if not _fresh(pq, max_age_hours):
        url = _aptlist_csv_url()
        r = requests.get(url, timeout=120)
        r.raise_for_status()
        raw = _save_raw(r.content, "aptlist_rent_estimates")

        df = pd.read_csv(raw)
        us = df[(df["location_type"] == "National") & (df["location_name"] == "United States")]
        month_cols = [c for c in df.columns if re.fullmatch(r"\d{4}_\d{2}", c)]
        wide = us.set_index("bed_size")[month_cols].T.astype(float)
        wide.index = pd.to_datetime(wide.index, format="%Y_%m")
        wide.index.name = "month"
        wide.columns = [f"aptlist_us_{c}" for c in wide.columns]
        wide.attrs["source_url"] = url
        wide.to_parquet(pq)
    wide = pd.read_parquet(pq)
    return wide[name].dropna()


if __name__ == "__main__":
    for s in (zillow_zori(max_age_hours=0), zillow_zori(sa=True, max_age_hours=0),
              apartment_list(max_age_hours=0)):
        print(s.name, s.index[0].date(), s.index[-1].date(), len(s), round(s.iloc[-1], 2))
