"""Small FRED / ALFRED client with on-disk caching.

Two kinds of pulls:
  get_series(id)            latest vintage, one value per observation date
  get_all_vintages(id)      every revision ALFRED knows about, as rows of
                            (date, realtime_start, realtime_end, value)

The all-vintages table is what makes a real-time backtest honest: for any
as-of date we keep only rows whose realtime_start <= as_of <= realtime_end.
ALFRED's realtime_end is inclusive: it is the last day a value was current,
and the next vintage starts the following day.
"""
import json
import time
from pathlib import Path

import pandas as pd
import requests

from src.config import DATA_RAW, OFFLINE, fred_api_key

BASE = "https://api.stlouisfed.org/fred"
CACHE = DATA_RAW / "fred"
CACHE.mkdir(parents=True, exist_ok=True)


def _get(endpoint, params, retries=4):
    params = dict(params)
    params["api_key"] = fred_api_key()
    params["file_type"] = "json"
    last_err = None
    for attempt in range(retries):
        try:
            r = requests.get(f"{BASE}/{endpoint}", params=params, timeout=60)
            if r.status_code == 429:
                time.sleep(5 * (attempt + 1))
                continue
            if 400 <= r.status_code < 500:
                # Bad series id etc.: retrying will not help.
                raise RuntimeError(f"FRED {r.status_code} for {endpoint} {params.get('series_id')}")
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            # Never let the key leak into logs through the URL in the message.
            last_err = str(e).split("api_key=")[0]
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"FRED request failed for {endpoint} {params.get('series_id')}: {last_err}")


def _cache_path(name):
    return CACHE / f"{name}.parquet"


def _fresh(path, max_age_hours):
    if OFFLINE:
        return path.exists()
    return path.exists() and (time.time() - path.stat().st_mtime) < max_age_hours * 3600


def get_series(series_id, max_age_hours=12):
    """Latest vintage of a series as a float Series indexed by observation date."""
    path = _cache_path(series_id)
    if _fresh(path, max_age_hours):
        return pd.read_parquet(path)["value"]
    js = _get("series/observations", {"series_id": series_id})
    df = pd.DataFrame(js["observations"])
    df["date"] = pd.to_datetime(df["date"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")  # "." means missing
    s = df.set_index("date")[["value"]]
    s.to_parquet(path)
    return s["value"]


def get_all_vintages(series_id, max_age_hours=12):
    """Every vintage of a series.

    Returns a DataFrame with columns date, realtime_start, realtime_end, value.
    realtime_end of the current vintage is set to 2262-01-01 (pandas max-ish).
    """
    path = _cache_path(f"{series_id}__vintages")
    if _fresh(path, max_age_hours):
        return pd.read_parquet(path)
    rows = []
    offset = 0
    while True:
        js = _get("series/observations", {
            "series_id": series_id,
            "realtime_start": "1776-07-04",
            "realtime_end": "9999-12-31",
            "limit": 100000,
            "offset": offset,
        })
        rows.extend(js["observations"])
        if len(js["observations"]) < 100000:
            break
        offset += 100000
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    df["realtime_start"] = pd.to_datetime(df["realtime_start"])
    df["realtime_end"] = pd.to_datetime(df["realtime_end"].replace("9999-12-31", "2262-01-01"))
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df[["date", "realtime_start", "realtime_end", "value"]]
    df.to_parquet(path)
    return df


def get_vintage_dates(series_id, max_age_hours=12):
    """Dates on which a new vintage of the series was published (release dates)."""
    path = CACHE / f"{series_id}__vintagedates.json"
    if _fresh(path, max_age_hours):
        return pd.to_datetime(json.loads(path.read_text()))
    js = _get("series/vintagedates", {"series_id": series_id, "limit": 10000})
    dates = js["vintage_dates"]
    path.write_text(json.dumps(dates))
    return pd.to_datetime(dates)


def get_release_dates(release_id, include_future=True):
    """Scheduled release dates for a FRED release (CPI is release_id 10).

    With include_future=True this includes dates on the published calendar
    that have no data yet, which is how we find the next CPI release date.
    """
    js = _get("release/dates", {
        "release_id": release_id,
        "include_release_dates_with_no_data": "true" if include_future else "false",
        "sort_order": "asc",
        "limit": 10000,
        "realtime_start": "1990-01-01",
        "realtime_end": "9999-12-31",
    })
    return pd.to_datetime([d["date"] for d in js["release_dates"]])


def as_of(vintages, as_of_date):
    """Collapse an all-vintages table to what was known on as_of_date.

    A value is visible if realtime_start <= as_of_date <= realtime_end.
    ALFRED's realtime_end is inclusive (the next vintage starts the day after),
    so a strict inequality would hide every value on the last day of its
    vintage. That matters when BLS revises seasonal factors on the January
    release day: on the eve of release the old SA history would vanish.
    Returns a Series indexed by observation date.
    """
    as_of_date = pd.Timestamp(as_of_date)
    mask = (vintages["realtime_start"] <= as_of_date) & (vintages["realtime_end"] >= as_of_date)
    s = vintages.loc[mask].set_index("date")["value"].sort_index()
    return s[~s.index.duplicated(keep="last")]
