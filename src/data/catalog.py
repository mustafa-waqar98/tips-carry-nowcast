"""Verified catalog of the FRED / ALFRED series used by the CPI nowcast.

Three things live here:
  CPI_SERIES       CPI-U U.S. city average indexes (SA and NSA) for the 12
                   nowcast components and the published aggregates.
  LEADING_SERIES   Free, higher-frequency or earlier-released indicators on FRED
                   (EIA fuel prices, spot energy, PPI) that lead CPI components.
  MISSING_ON_FRED  IDs we looked for and FRED does not carry, with the fallback.

Every ID was checked against FRED on 2026-12-15. Re-run the checks with
    python -m src.data.catalog
which writes:
    outputs/catalog_check.csv               one row per ID (exists, dates, vintages, lag)
    outputs/ppi_cpi_release_timing.csv      PPI release date vs CPI release date by ref month
    outputs/cpi_component_vintage_check.csv CPI release dates vs component vintage dates

ALFRED real-time history starts: CPIAUCSL 1972, CPILFESL/CPIUFDSL/CPIENGSL 1996,
most CUSR/CUUR components 2011-04-15 (electricity, utility gas 2013-01;
airfares 2013-09), PPI 2015-03, EIA weekly gasoline 2009-09, EIA daily spot 2011-04.

FRED naming: BLS publishes CPI-U U.S. city average as CUSR0000<item> (SA) and
CUUR0000<item> (NSA). FRED mirrors most of these under the same ID, but for a
few headline aggregates it only carries its own legacy IDs (CPIAUCSL etc.).
"""
import pandas as pd

from src.config import OUTPUTS
from src.data import fred


# ---------------------------------------------------------------------------
# CPI-U, U.S. city average, index 1982-84=100, monthly.
#   bls   BLS item code
#   sa    FRED ID of the seasonally adjusted index (None if FRED has none)
#   nsa   FRED ID of the not seasonally adjusted index
#   role  "component" = one of the 12 nowcast building blocks
#         "aggregate" = published aggregate used for checks / residuals
#         "detail"    = sub-item used to build a component as a residual
# ---------------------------------------------------------------------------
CPI_SERIES = {
    # --- The 12 nowcast components ---------------------------------------
    "gasoline": {
        "name": "Gasoline (all types)", "bls": "SETB01", "role": "component",
        "sa": "CUSR0000SETB01", "nsa": "CUUR0000SETB01",
    },
    "other_energy": {
        # Energy ex gasoline has no published index. Build it as a residual
        # from Energy (SA0E) and Gasoline using relative importance weights,
        # or bottom-up from the "detail" rows below (SEHE, SEHF01, SEHF02,
        # and other motor fuel = SETB minus SETB01; SETB02 itself is not on FRED).
        "name": "Other energy (energy ex gasoline)", "bls": None, "role": "component",
        "sa": None, "nsa": None,
        "note": "residual: energy minus gasoline",
    },
    "food": {
        # FRED does not carry CUSR0000SAF1 / CUUR0000SAF1; it uses its own IDs.
        "name": "Food", "bls": "SAF1", "role": "component",
        "sa": "CPIUFDSL", "nsa": "CPIUFDNS",
    },
    "rent": {
        "name": "Rent of primary residence", "bls": "SEHA", "role": "component",
        "sa": "CUSR0000SEHA", "nsa": "CUUR0000SEHA",
    },
    "oer": {
        "name": "Owners' equivalent rent of residences", "bls": "SEHC", "role": "component",
        "sa": "CUSR0000SEHC", "nsa": "CUUR0000SEHC",
    },
    "new_vehicles": {
        "name": "New vehicles", "bls": "SETA01", "role": "component",
        "sa": "CUSR0000SETA01", "nsa": "CUUR0000SETA01",
    },
    "used_vehicles": {
        "name": "Used cars and trucks", "bls": "SETA02", "role": "component",
        "sa": "CUSR0000SETA02", "nsa": "CUUR0000SETA02",
    },
    "airfares": {
        "name": "Airline fares", "bls": "SETG01", "role": "component",
        "sa": "CUSR0000SETG01", "nsa": "CUUR0000SETG01",
    },
    "motor_vehicle_insurance": {
        # GAP: FRED does not carry SETE (motor vehicle insurance) in any form
        # (no CUSR/CUUR/CUUS/CWSR/CWUR ID; checked the full CPI release list).
        # Fallbacks: PPI private passenger auto insurance premiums
        # (PCU9241269241261, in LEADING_SERIES) as the signal, and CPI
        # transportation services (SAS4, below) as the parent aggregate.
        "name": "Motor vehicle insurance", "bls": "SETE", "role": "component",
        "sa": None, "nsa": None,
        "note": "NOT ON FRED; proxy PCU9241269241261 / parent CUSR0000SAS4",
    },
    "medical_services": {
        "name": "Medical care services", "bls": "SAM2", "role": "component",
        "sa": "CUSR0000SAM2", "nsa": "CUUR0000SAM2",
    },
    "other_core_goods": {
        # Residual: core goods (SACL1E) minus new and used vehicles.
        "name": "Other core goods (core goods ex new and used vehicles)", "bls": None,
        "role": "component", "sa": None, "nsa": None,
        "note": "residual: SACL1E minus SETA01, SETA02",
    },
    "other_core_services": {
        # Residual: core services (SASLE) minus rent, OER, airfares, MV insurance,
        # medical services. Because SETE is not on FRED, in practice this
        # residual will also contain motor vehicle insurance unless its
        # level is reconstructed some other way.
        "name": "Other core services", "bls": None, "role": "component",
        "sa": None, "nsa": None,
        "note": "residual: SASLE minus SEHA, SEHC, SETG01, SETE, SAM2 (SETE not on FRED)",
    },

    # --- Published aggregates ---------------------------------------------
    "all_items": {
        # FRED does not carry CUSR0000SA0 / CUUR0000SA0.
        "name": "All items", "bls": "SA0", "role": "aggregate",
        "sa": "CPIAUCSL", "nsa": "CPIAUCNS",
    },
    "core": {
        # FRED does not carry CUSR0000SA0L1E / CUUR0000SA0L1E.
        "name": "All items less food and energy", "bls": "SA0L1E", "role": "aggregate",
        "sa": "CPILFESL", "nsa": "CPILFENS",
    },
    "energy": {
        # FRED does not carry CUSR0000SA0E / CUUR0000SA0E.
        "name": "Energy", "bls": "SA0E", "role": "aggregate",
        "sa": "CPIENGSL", "nsa": "CPIENGNS",
    },
    "energy_commodities": {
        "name": "Energy commodities", "bls": "SACE", "role": "aggregate",
        "sa": "CUSR0000SACE", "nsa": "CUUR0000SACE",
    },
    "energy_services": {
        "name": "Energy services", "bls": "SEHF", "role": "aggregate",
        "sa": "CUSR0000SEHF", "nsa": "CUUR0000SEHF",
    },
    "core_goods": {
        "name": "Commodities less food and energy commodities", "bls": "SACL1E",
        "role": "aggregate", "sa": "CUSR0000SACL1E", "nsa": "CUUR0000SACL1E",
    },
    "core_services": {
        "name": "Services less energy services", "bls": "SASLE", "role": "aggregate",
        "sa": "CUSR0000SASLE", "nsa": "CUUR0000SASLE",
    },
    "shelter": {
        "name": "Shelter", "bls": "SAH1", "role": "aggregate",
        "sa": "CUSR0000SAH1", "nsa": "CUUR0000SAH1",
    },
    "transportation_services": {
        # Parent of motor vehicle insurance (and airfares); kept because SETE
        # itself is missing from FRED.
        "name": "Transportation services", "bls": "SAS4", "role": "aggregate",
        "sa": "CUSR0000SAS4", "nsa": "CUUR0000SAS4",
    },

    # --- Detail used to build "other energy" bottom-up ---------------------
    "motor_fuel": {
        # Gasoline + other motor fuel. Other motor fuel (SETB02) is not on FRED,
        # so it can only be backed out as SETB minus SETB01.
        "name": "Motor fuel", "bls": "SETB", "role": "detail",
        "sa": "CUSR0000SETB", "nsa": "CUUR0000SETB",
    },
    "fuel_oil_other_fuels": {
        "name": "Fuel oil and other fuels", "bls": "SEHE", "role": "detail",
        "sa": "CUSR0000SEHE", "nsa": "CUUR0000SEHE",
    },
    "electricity": {
        "name": "Electricity", "bls": "SEHF01", "role": "detail",
        "sa": "CUSR0000SEHF01", "nsa": "CUUR0000SEHF01",
    },
    "utility_gas": {
        "name": "Utility (piped) gas service", "bls": "SEHF02", "role": "detail",
        "sa": "CUSR0000SEHF02", "nsa": "CUUR0000SEHF02",
    },
}


# ---------------------------------------------------------------------------
# Leading indicators on FRED.
#   freq  D daily, W weekly, M monthly
#   lag   typical publication lag (our reading of the source; the measured
#         median lag from ALFRED is in outputs/catalog_check.csv)
#   leads which CPI component(s) it helps nowcast
# PPI timing (measured with ppi_cpi_release_timing(), ref months 2024-01 to
# 2026-11): PPI for month m usually comes out the day AFTER CPI for month m
# (median +1 day; 5 of 28 normal months it came 1 day before). After the
# Oct-Nov 2025 shutdown PPI lagged CPI by 4-32 days until April 2026.
# So same-month PPI is generally NOT available before CPI; what is always
# available is PPI for month m-1. ALFRED PPI vintages start 2015-03/2015-04.
# WPS511104 has gaps in its ALFRED vintages (96 vs ~147); prefer WPU511104.
# ---------------------------------------------------------------------------
LEADING_SERIES = {
    # --- EIA weekly retail fuel prices (Monday survey, $/gallon) ----------
    "GASREGW": {"name": "EIA US regular gasoline, all formulations", "freq": "W",
                "lag": "same day / next day (Monday survey)", "leads": "gasoline"},
    "GASREGCOVW": {"name": "EIA US regular gasoline, conventional", "freq": "W",
                   "lag": "same day / next day", "leads": "gasoline"},
    "GASREGREFW": {"name": "EIA US regular gasoline, reformulated", "freq": "W",
                   "lag": "same day / next day", "leads": "gasoline"},
    "GASALLW": {"name": "EIA US all grades gasoline, all formulations", "freq": "W",
                "lag": "same day / next day", "leads": "gasoline"},
    "GASALLCOVW": {"name": "EIA US all grades gasoline, conventional", "freq": "W",
                   "lag": "same day / next day", "leads": "gasoline"},
    "GASDESW": {"name": "EIA US on-highway diesel", "freq": "W",
                "lag": "same day / next day", "leads": "other_energy (other motor fuel)"},

    # --- EIA daily spot prices (posted with about a one-week lag) ----------
    "DJFUELUSGULF": {"name": "Kerosene-type jet fuel, US Gulf Coast spot", "freq": "D",
                     "lag": "about 1 week (EIA spot prices, weekly update)", "leads": "airfares"},
    "DHOILNYH": {"name": "No. 2 heating oil, New York Harbor spot", "freq": "D",
                 "lag": "about 1 week", "leads": "other_energy (fuel oil)"},
    "DCOILWTICO": {"name": "WTI crude oil, Cushing spot", "freq": "D",
                   "lag": "about 1 week", "leads": "gasoline, other_energy"},
    "DCOILBRENTEU": {"name": "Brent crude oil spot", "freq": "D",
                     "lag": "about 1 week", "leads": "gasoline, other_energy"},
    "DHHNGSP": {"name": "Henry Hub natural gas spot", "freq": "D",
                "lag": "about 1 week", "leads": "other_energy (utility gas)"},
    "DGASUSGULF": {"name": "Conventional regular gasoline, US Gulf Coast spot", "freq": "D",
                   "lag": "about 1 week", "leads": "gasoline"},
    "DGASNYH": {"name": "Conventional regular gasoline, NY Harbor spot", "freq": "D",
                "lag": "about 1 week", "leads": "gasoline"},

    # --- PPI: airfares -----------------------------------------------------
    "WPU3022": {"name": "PPI commodity: airline passenger services (NSA)", "freq": "M",
                "lag": "PPI release, ~2 weeks after month end", "leads": "airfares"},
    "WPS3022": {"name": "PPI commodity: airline passenger services (SA)", "freq": "M",
                "lag": "PPI release", "leads": "airfares"},
    "PCU481111481111": {"name": "PPI industry: scheduled passenger air transportation",
                        "freq": "M", "lag": "PPI release", "leads": "airfares"},
    # Note: WPU3011 is rail freight, not airline passenger services.

    # --- PPI: motor vehicle insurance --------------------------------------
    "PCU9241269241261": {"name": "PPI: premiums for private passenger auto insurance",
                         "freq": "M", "lag": "PPI release",
                         "leads": "motor_vehicle_insurance"},
    "PCU5241265241261": {"name": "PPI: direct P&C insurers, private passenger auto insurance",
                         "freq": "M", "lag": "PPI release",
                         "leads": "motor_vehicle_insurance"},
    # Note: PCU9241269241262 is homeowner's insurance, not auto.

    # --- PPI: medical care services ----------------------------------------
    "WPU51": {"name": "PPI commodity: health care services", "freq": "M",
              "lag": "PPI release", "leads": "medical_services"},
    "WPU511101": {"name": "PPI commodity: physician care (NSA)", "freq": "M",
                  "lag": "PPI release", "leads": "medical_services"},
    "WPS511101": {"name": "PPI commodity: physician care (SA)", "freq": "M",
                  "lag": "PPI release", "leads": "medical_services"},
    "WPU512101": {"name": "PPI commodity: hospital inpatient care (NSA)", "freq": "M",
                  "lag": "PPI release", "leads": "medical_services"},
    "WPS512101": {"name": "PPI commodity: hospital inpatient care (SA)", "freq": "M",
                  "lag": "PPI release", "leads": "medical_services"},
    "WPU511104": {"name": "PPI commodity: hospital outpatient care (NSA)", "freq": "M",
                  "lag": "PPI release", "leads": "medical_services"},
    "WPS511104": {"name": "PPI commodity: hospital outpatient care (SA)", "freq": "M",
                  "lag": "PPI release", "leads": "medical_services"},
    "PCU621111621111": {"name": "PPI industry: offices of physicians ex mental health",
                        "freq": "M", "lag": "PPI release", "leads": "medical_services"},
    "PCU622110622110": {"name": "PPI industry: general medical and surgical hospitals",
                        "freq": "M", "lag": "PPI release", "leads": "medical_services"},

    # --- PPI: new vehicles -------------------------------------------------
    "WPU1411": {"name": "PPI commodity: motor vehicles", "freq": "M",
                "lag": "PPI release", "leads": "new_vehicles"},
    "WPU141101": {"name": "PPI commodity: passenger cars and chassis", "freq": "M",
                  "lag": "PPI release", "leads": "new_vehicles"},
    "WPU141105": {"name": "PPI commodity: light trucks <=14,000 lb incl. minivans/SUVs",
                  "freq": "M", "lag": "PPI release", "leads": "new_vehicles"},
    "PCU336110336110": {"name": "PPI industry: automobile, light truck and utility vehicle mfg",
                        "freq": "M", "lag": "PPI release", "leads": "new_vehicles"},

    # --- Used vehicles ------------------------------------------------------
    # Manheim Used Vehicle Value Index is NOT on FRED (proprietary, Cox
    # Automotive). The only free used-vehicle price-ish series on FRED is the
    # PPI for new car dealers' used vehicle sales, which measures dealer
    # MARGINS, not vehicle prices, so it is a weak proxy at best.
    "PCU441110441110102": {"name": "PPI: new car dealers, used vehicle sales (margin)",
                           "freq": "M", "lag": "PPI release",
                           "leads": "used_vehicles (weak; margin not price)"},
}


# IDs that were tried and are not on FRED, with what to use instead.
MISSING_ON_FRED = {
    "CUSR0000SA0": "use CPIAUCSL",
    "CUUR0000SA0": "use CPIAUCNS",
    "CUSR0000SA0L1E": "use CPILFESL",
    "CUUR0000SA0L1E": "use CPILFENS",
    "CUSR0000SAF1": "use CPIUFDSL",
    "CUUR0000SAF1": "use CPIUFDNS",
    "CUSR0000SA0E": "use CPIENGSL",
    "CUUR0000SA0E": "use CPIENGNS",
    "CUSR0000SETE": "motor vehicle insurance not on FRED; PPI PCU9241269241261 as proxy",
    "CUUR0000SETE": "motor vehicle insurance not on FRED; PPI PCU9241269241261 as proxy",
    "CUSR0000SETB02": "other motor fuel not on FRED; back out from SETB and SETB01",
    "CUUR0000SETB02": "other motor fuel not on FRED; back out from SETB and SETB01",
    "GASREGCONVW": "wrong guess; FRED's conventional regular gasoline is GASREGCOVW",
    "Manheim UVVI": "proprietary, not on FRED; no free price index substitute on FRED",
}


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------
def _all_ids():
    """(id, name, role) for every FRED ID in the catalog."""
    out = []
    for key, c in CPI_SERIES.items():
        for adj in ("sa", "nsa"):
            if c[adj]:
                out.append((c[adj], f"CPI {c['name']} ({adj.upper()})", f"cpi_{c['role']}"))
    for sid, c in LEADING_SERIES.items():
        out.append((sid, c["name"], "leading"))
    return out


def _median_first_release_lag(vintages, freq):
    """Median days from the end of the observation period to its first appearance.

    Uses observations dated 2023 or later so early rows (which first appear at
    the start of ALFRED's history, not at their real release) do not distort it.
    """
    first_seen = vintages.groupby("date")["realtime_start"].min()
    first_seen = first_seen[first_seen.index >= "2023-01-01"]
    if first_seen.empty:
        return None
    period_end = first_seen.index
    if freq == "M":
        period_end = period_end + pd.offsets.MonthEnd(0)
    elif freq == "W":
        period_end = period_end  # EIA weekly is dated the Monday of the survey
    lag = (first_seen.values - period_end.values) / pd.Timedelta(days=1)
    return float(pd.Series(lag).median())


def verify_catalog(with_lag=True):
    """Pull every catalog ID and report what FRED / ALFRED has.

    Returns a DataFrame with columns
        id, name, role, freq, first, last, n_vintages, first_vintage,
        median_lag_days, ok
    where first/last are the first and last non-missing observation dates,
    n_vintages is the number of ALFRED vintage dates (1 means no real-time
    history; FRED caps the list at 10000) and first_vintage is the earliest
    vintage date, i.e. where an honest real-time backtest can start.
    """
    rows = []
    for sid, name, role in _all_ids():
        row = {"id": sid, "name": name, "role": role, "freq": None, "first": None,
               "last": None, "n_vintages": None, "first_vintage": None,
               "median_lag_days": None, "ok": False}
        try:
            meta = fred._get("series", {"series_id": sid})["seriess"][0]
            row["freq"] = meta["frequency_short"]
            s = fred.get_series(sid).dropna()
            row["first"] = s.index.min().date()
            row["last"] = s.index.max().date()
            vdates = fred.get_vintage_dates(sid)
            row["n_vintages"] = len(vdates)
            row["first_vintage"] = vdates.min().date()
            if with_lag:
                row["median_lag_days"] = _median_first_release_lag(
                    fred.get_all_vintages(sid), row["freq"])
            row["ok"] = len(s) > 0
        except Exception as e:  # keep going; the row records the failure
            row["name"] = f"{name} [ERROR: {str(e)[:80]}]"
        rows.append(row)
        print(f"{sid:22s} ok={row['ok']} {row['first']} -> {row['last']} vintages={row['n_vintages']}")
    return pd.DataFrame(rows)


def first_release_dates(series_id):
    """For each monthly reference period, the date its first value was published.

    Rows with a missing value are dropped (e.g. October 2025 CPI, which BLS
    never collected because of the federal shutdown; FRED shows it as ".").
    """
    v = fred.get_all_vintages(series_id).dropna(subset=["value"])
    return v.groupby("date")["realtime_start"].min()


def ppi_vs_cpi_release_timing(ppi_ids=("WPU3022", "PCU9241269241261", "WPU511101", "WPU1411"),
                              start="2024-01-01"):
    """Days between PPI and CPI first releases for the same reference month.

    Negative days_vs_cpi = PPI came out before CPI.
    """
    cpi = first_release_dates("CPIAUCSL").rename("cpi_release")
    out = []
    for pid in ppi_ids:
        ppi = first_release_dates(pid).rename("ppi_release")
        df = pd.concat([cpi, ppi], axis=1, join="inner")
        df = df[df.index >= start]
        df["days_vs_cpi"] = (df["ppi_release"] - df["cpi_release"]).dt.days
        df["ppi_id"] = pid
        out.append(df.reset_index().rename(columns={"index": "ref_month"}))
    return pd.concat(out, ignore_index=True)


def check_component_vintages(start="2015-01-01",
                             components=("CUUR0000SETB01", "CUSR0000SAM2")):
    """Is every CPIAUCSL vintage date since `start` also a vintage date of each component?

    Finding (2015-2026): every CPI release date is a vintage date of both
    CUUR0000SETB01 and CUSR0000SAM2. CPIAUCSL also has a few extra February
    vintages (2015, 2017, 2019-2024) that are seasonal-factor revision dates,
    not releases; SA components share them, NSA components do not. So do not
    treat raw CPIAUCSL vintage dates as the CPI release calendar.
    """
    cpi_dates = fred.get_vintage_dates("CPIAUCSL")
    cpi_dates = cpi_dates[(cpi_dates >= start)]
    df = pd.DataFrame({"cpi_vintage_date": cpi_dates})
    for cid in components:
        comp_dates = set(fred.get_vintage_dates(cid))
        df[f"in_{cid}"] = df["cpi_vintage_date"].isin(comp_dates)
    return df


if __name__ == "__main__":
    check = verify_catalog()
    check.to_csv(OUTPUTS / "catalog_check.csv", index=False)
    print(f"\n{int(check['ok'].sum())}/{len(check)} IDs ok -> outputs/catalog_check.csv")

    timing = ppi_vs_cpi_release_timing()
    timing.to_csv(OUTPUTS / "ppi_cpi_release_timing.csv", index=False)
    print("\nPPI first release minus CPI first release (days), ref months 2024+:")
    print(timing.groupby("ppi_id")["days_vs_cpi"].describe())

    comp = check_component_vintages()
    comp.to_csv(OUTPUTS / "cpi_component_vintage_check.csv", index=False)
    print(f"\nCPIAUCSL vintage dates since 2015: {len(comp)}")
    for c in comp.columns[1:]:
        print(f"  {c}: {int(comp[c].sum())}/{len(comp)} matched")
    miss = comp[~comp.iloc[:, 1:].all(axis=1)]
    if len(miss):
        print("  CPI vintage dates not matched by a component:")
        print(miss.to_string(index=False))
