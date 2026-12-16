"""Real-time CPI data: what was known on each date.

The rule for the whole backtest: a nowcast for target month T is made the day
before the CPI release for T, and may only use data whose ALFRED vintage was
live on that day. The "actual" it is scored against is the first release.

Every node of the component tree maps to a pair of FRED series
(seasonally adjusted, not seasonally adjusted). FRED mirrors BLS series IDs
(CUSR0000<item> = SA, CUUR0000<item> = NSA) except for a few aggregates that
FRED stores under its own names (CPIAUCSL etc.).
"""
import pandas as pd

from src.data import fred

SERIES = {
    # node                 SA id             NSA id            BLS item
    "all":                ("CPIAUCSL",       "CPIAUCNS"),      # SA0 all items
    "food":               ("CPIUFDSL",       "CPIUFDNS"),      # SAF1
    "energy":             ("CPIENGSL",       "CPIENGNS"),      # SA0E
    "gasoline":           ("CUSR0000SETB01", "CUUR0000SETB01"),
    "core":               ("CPILFESL",       "CPILFENS"),      # SA0L1E
    "core_goods":         ("CUSR0000SACL1E", "CUUR0000SACL1E"),
    "new_vehicles":       ("CUSR0000SETA01", "CUUR0000SETA01"),
    "used_vehicles":      ("CUSR0000SETA02", "CUUR0000SETA02"),
    "core_services":      ("CUSR0000SASLE",  "CUUR0000SASLE"),
    "rent":               ("CUSR0000SEHA",   "CUUR0000SEHA"),
    "oer":                ("CUSR0000SEHC",   "CUUR0000SEHC"),
    "medical_services":   ("CUSR0000SAM2",   "CUUR0000SAM2"),
    "transport_services": ("CUSR0000SAS4",   "CUUR0000SAS4"),
    "airfares":           ("CUSR0000SETG01", "CUUR0000SETG01"),
}

# Parent -> (observed children, name of the residual child or None).
# A residual is everything in the parent not covered by the listed children;
# its history is backed out from the aggregation identity.
TREE = {
    "all": (["food", "energy", "core"], None),
    "energy": (["gasoline"], "other_energy"),
    "core": (["core_goods", "core_services"], None),
    "core_goods": (["new_vehicles", "used_vehicles"], "other_core_goods"),
    "core_services": (["rent", "oer", "medical_services", "transport_services"], "other_core_services"),
    "transport_services": (["airfares"], "transport_ex_airfares"),
}

LEAVES = ["gasoline", "other_energy", "food", "rent", "oer", "new_vehicles", "used_vehicles",
          "airfares", "transport_ex_airfares", "medical_services", "other_core_goods",
          "other_core_services"]

CORE_LEAVES = ["rent", "oer", "new_vehicles", "used_vehicles", "airfares", "transport_ex_airfares",
               "medical_services", "other_core_goods", "other_core_services"]


def load_all_vintages():
    """{(node, 'sa'|'nsa'): all-vintages DataFrame}."""
    out = {}
    for node, (sa_id, nsa_id) in SERIES.items():
        out[(node, "sa")] = fred.get_all_vintages(sa_id)
        out[(node, "nsa")] = fred.get_all_vintages(nsa_id)
    return out


def release_calendar():
    """Map each CPI reference month to its first release date.

    Built from the ALFRED history of the NSA all-items index: the release date
    of month T is the first realtime_start at which a value for T appears.
    Months already present in ALFRED's first stored vintage get no date.
    """
    v = fred.get_all_vintages("CPIAUCNS").dropna(subset=["value"])
    first = v.groupby("date")["realtime_start"].min()
    first = first[first > v["realtime_start"].min()]
    first.name = "release_date"
    return first


def snapshot(vintages, as_of_date):
    """Series of index levels as known at the close of as_of_date."""
    return fred.as_of(vintages, as_of_date)


def _first_release(vintages, month):
    """Value of `month` in the first vintage that contains it."""
    rows = vintages[(vintages["date"] == month) & vintages["value"].notna()]
    if rows.empty:
        return None
    return rows.sort_values("realtime_start")["value"].iloc[0]


def realtime_panel(vint, release_date, cal=None):
    """Data known the day before a release, and the first-release data.

    NSA CPI is never revised, so the NSA history known on a date is simply the
    latest vintage cut at the last month released by then (ALFRED's stored
    NSA vintages have a few holes, which this avoids). SA data are revised
    every February, so they come from the ALFRED vintage live on that date;
    if a released month is missing from that vintage we use its first release.

    Returns (known, actual): dicts {(node, 'sa'|'nsa'): Series}.
    """
    if cal is None:
        cal = release_calendar()
    release_date = pd.Timestamp(release_date)
    as_of = release_date - pd.Timedelta(days=1)
    last_known = cal[cal <= as_of].index.max()
    target = cal[cal == release_date].index.max()
    known, actual = {}, {}
    for (node, kind), v in vint.items():
        if kind == "nsa":
            latest = snapshot(v, pd.Timestamp("2262-01-01") - pd.Timedelta(days=1))
            known[(node, kind)] = latest[:last_known]
            actual[(node, kind)] = latest[:target]
        else:
            for out, day, last in ((known, as_of, last_known), (actual, release_date, target)):
                s = snapshot(v, day)[:last].copy()
                for m in (last - pd.DateOffset(months=1), last):
                    if (m not in s.index or pd.isna(s.get(m))) and cal.get(m, pd.NaT) is not pd.NaT:
                        fr = _first_release(v, m)
                        if fr is not None:
                            s.loc[m] = fr
                out[(node, kind)] = s.sort_index()
    return known, actual
