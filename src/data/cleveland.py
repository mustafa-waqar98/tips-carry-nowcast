"""Cleveland Fed inflation nowcast history.

Source page: https://www.clevelandfed.org/indicators-and-data/inflation-nowcasting

The page draws its charts from three JSON files (found in the page source):
    /-/media/files/webcharts/inflationnowcasting/nowcast_month.json    MoM % change
    /-/media/files/webcharts/inflationnowcasting/nowcast_year.json     YoY % change
    /-/media/files/webcharts/inflationnowcasting/nowcast_quarter.json  QoQ annualised (not used)

Structure of nowcast_month.json and nowcast_year.json: a list with one chart
per target month (chart.subcaption = "2025-6", first one is "2013-7"). Each
chart has
  * categories: the x axis. Labels are "MM/DD" business days (no year) on
    which a nowcast was published, plus extra "vline" markers such as
    "CPI Jun" that only draw a vertical line on release days.
  * dataset: eight series, aligned with the non-vline labels:
      CPI Inflation, Core CPI Inflation, PCE Inflation, Core PCE Inflation
      (the daily nowcasts) and "Actual ..." versions of the same four, which
      hold a single value on the day the official number came out.

So we have the full daily nowcast path for every target month, not just the
final nowcast. The CPI nowcast stops the business day before the CPI release
and the "Actual CPI Inflation" value appears on the release day itself, so the
release date can be read off the file. Values are SA percent changes (0.25
means 0.25%). The Cleveland Fed updates the nowcast each business day
(around 10:30 ET), so a value labelled day D is known by late morning of D.

Caveat: the file has no vintages of its own. We assume each daily value is
what was shown on that day (the archive is built from the daily runs), but the
Fed does not promise the archive is never rebuilt.
"""
import json
import time

import numpy as np
import pandas as pd
import requests

from src.config import DATA_RAW

BASE = "https://www.clevelandfed.org/-/media/files/webcharts/inflationnowcasting"
URLS = {
    "month": f"{BASE}/nowcast_month.json?sc_lang=en",
    "year": f"{BASE}/nowcast_year.json?sc_lang=en",
}
CACHE = DATA_RAW / "cleveland"
CACHE.mkdir(parents=True, exist_ok=True)

# Series names in the JSON -> our column stems.
SERIES = {
    "CPI Inflation": "cpi",
    "Core CPI Inflation": "core_cpi",
    "Actual CPI Inflation": "actual_cpi",
    "Actual Core CPI Inflation": "actual_core_cpi",
}


def _fresh(path, max_age_hours):
    return path.exists() and (time.time() - path.stat().st_mtime) < max_age_hours * 3600


def _load_json(kind, max_age_hours=12):
    """Download (or read from cache) one of the nowcast JSON files."""
    path = CACHE / f"nowcast_{kind}.json"
    if not _fresh(path, max_age_hours):
        r = requests.get(URLS[kind], timeout=120)
        r.raise_for_status()
        path.write_bytes(r.content)
    return json.loads(path.read_text())


def _label_to_date(label, target_month):
    """Turn an "MM/DD" label into a full date.

    Labels carry no year. Nowcasts for a target month run from about the start
    of that month to the PCE release roughly two months later, so the right
    year is the one that puts the date in that window (this handles December
    targets whose nowcasts run into January).
    """
    month, day = (int(x) for x in label.split("/"))
    for year in (target_month.year, target_month.year + 1, target_month.year - 1):
        d = pd.Timestamp(year=year, month=month, day=day)
        if -62 <= (d - target_month).days <= 200:
            return d
    raise ValueError(f"Cannot place label {label} for target {target_month:%Y-%m}")


def _parse(charts, suffix):
    """Flatten one JSON file into rows of (target_month, nowcast_date, columns...)."""
    frames = []
    for chart in charts:
        year, month = chart["chart"]["subcaption"].split("-")
        target = pd.Timestamp(year=int(year), month=int(month), day=1)
        # Drop the vertical-line markers; the data arrays skip them too.
        labels = [c["label"] for c in chart["categories"][0]["category"] if not c.get("vline")]
        dates = [_label_to_date(lab, target) for lab in labels]
        df = pd.DataFrame({"target_month": target, "nowcast_date": dates})
        for ds in chart["dataset"]:
            stem = SERIES.get(ds["seriesname"])
            if stem is None:
                continue  # PCE series, not needed here
            values = [pd.to_numeric(x.get("value") or np.nan) for x in ds["data"]]
            if len(values) != len(dates):
                raise ValueError(f"{target:%Y-%m} {ds['seriesname']}: {len(values)} values for {len(dates)} dates")
            df[f"{stem}_{suffix}"] = values
        if not pd.Index(dates).is_monotonic_increasing:
            raise ValueError(f"Dates out of order for target {target:%Y-%m}")
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def _history_with_actuals(max_age_hours=12):
    """Daily table with nowcast and actual columns, MoM and YoY merged."""
    path = CACHE / "nowcast_history_full.parquet"
    if _fresh(path, max_age_hours):
        return pd.read_parquet(path)
    mom = _parse(_load_json("month", max_age_hours), "mom")
    yoy = _parse(_load_json("year", max_age_hours), "yoy")
    df = mom.merge(yoy, on=["target_month", "nowcast_date"], how="outer")
    df = df.sort_values(["target_month", "nowcast_date"]).reset_index(drop=True)
    for col in ("target_month", "nowcast_date"):
        df[col] = df[col].astype("datetime64[ns]")
    df.to_parquet(path)
    return df


def nowcast_history(max_age_hours=12):
    """Daily Cleveland Fed nowcasts of CPI and core CPI, one row per (target month, day).

    Columns: target_month (month start), nowcast_date, cpi_mom, core_cpi_mom,
    cpi_yoy, core_cpi_yoy (all percent, SA for MoM). Only days with at least
    one CPI nowcast are kept, so rows after the CPI release (when the chart only
    carries the PCE nowcast) are dropped.
    """
    df = _history_with_actuals(max_age_hours)
    cols = ["cpi_mom", "core_cpi_mom", "cpi_yoy", "core_cpi_yoy"]
    out = df[["target_month", "nowcast_date"] + cols].dropna(subset=cols, how="all")
    out.reset_index(drop=True).to_parquet(CACHE / "nowcast_history.parquet")
    return out.reset_index(drop=True)


def release_table(max_age_hours=12):
    """One row per target month: CPI release date, the actual first print as
    shown by the Cleveland Fed, and their last nowcast before the release.

    cpi_release_date is the day the "Actual CPI Inflation" value appears in the
    file. The final nowcast is the last daily value dated strictly before that
    day, which is what a forecaster would have had the evening before the
    release. Target months with no release yet have NaT / NaN actuals and the
    latest nowcast so far. Two historical months have no release: 2013-07
    (the chart only carries PCE; CPI nowcasts start with 2013-08 on 2013-08-20)
    and 2025-10 (CPI never published after the shutdown).
    """
    df = _history_with_actuals(max_age_hours)
    rows = []
    for target, g in df.groupby("target_month"):
        actual = g.dropna(subset=["actual_cpi_mom"])
        release = actual["nowcast_date"].iloc[0] if len(actual) else pd.NaT
        before = g if pd.isna(release) else g[g["nowcast_date"] < release]
        before = before.dropna(subset=["cpi_mom"])
        last = before.iloc[-1] if len(before) else None
        rows.append({
            "target_month": target,
            "cpi_release_date": release,
            "final_nowcast_date": last["nowcast_date"] if last is not None else pd.NaT,
            "cpi_mom": last["cpi_mom"] if last is not None else np.nan,
            "core_cpi_mom": last["core_cpi_mom"] if last is not None else np.nan,
            "cpi_yoy": last["cpi_yoy"] if last is not None else np.nan,
            "core_cpi_yoy": last["core_cpi_yoy"] if last is not None else np.nan,
            "actual_cpi_mom": actual["actual_cpi_mom"].iloc[0] if len(actual) else np.nan,
            "actual_core_cpi_mom": actual["actual_core_cpi_mom"].iloc[0] if len(actual) else np.nan,
            "actual_cpi_yoy": actual["actual_cpi_yoy"].iloc[0] if len(actual) else np.nan,
            "actual_core_cpi_yoy": actual["actual_core_cpi_yoy"].iloc[0] if len(actual) else np.nan,
        })
    out = pd.DataFrame(rows)
    out.to_parquet(CACHE / "release_table.parquet")
    return out


def nowcast_as_of(target_month, as_of_date, history=None):
    """Latest nowcast for target_month published on or before as_of_date.

    For "the day before the CPI release" pass as_of_date = release - 1 day.
    Returns a Series (cpi_mom, core_cpi_mom, cpi_yoy, core_cpi_yoy, nowcast_date)
    or None if nothing had been published yet.
    """
    h = nowcast_history() if history is None else history
    g = h[(h["target_month"] == pd.Timestamp(target_month)) & (h["nowcast_date"] <= pd.Timestamp(as_of_date))]
    return None if g.empty else g.iloc[-1]


def latest_nowcast(max_age_hours=12):
    """Most recent nowcast for each target month whose CPI is not yet released.

    Usually one or two rows (e.g. mid-December: November until its release,
    and December).
    """
    rel = release_table(max_age_hours)
    # Only months after the last released one count as pending. Older months
    # with no release are gaps that will never be filled (October 2025 CPI was
    # never published because of the government shutdown).
    last_released = rel.loc[rel["cpi_release_date"].notna(), "target_month"].max()
    pending = rel[rel["cpi_release_date"].isna() & (rel["target_month"] > last_released)]
    return pending[["target_month", "final_nowcast_date", "cpi_mom", "core_cpi_mom",
                    "cpi_yoy", "core_cpi_yoy"]].rename(columns={"final_nowcast_date": "nowcast_date"}).reset_index(drop=True)


if __name__ == "__main__":
    h = nowcast_history(max_age_hours=0)
    print(h.head(), h.tail(), sep="\n")
    print(release_table().tail(6).to_string())
    print(latest_nowcast().to_string())
