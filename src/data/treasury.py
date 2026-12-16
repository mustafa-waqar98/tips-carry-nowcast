"""TreasuryDirect data: the TIPS universe, FedInvest daily prices, and the
published daily reference CPI / index ratio tables.

Sources and mechanics (all checked by hand in December 2026):

  TIPS universe
    GET https://www.treasurydirect.gov/TA_WS/securities/search?type=TIPS&format=json
    One record per auction (original issue and every reopening), including
    matured issues back to 1997. Fallback if that fails:
    GET https://www.treasurydirect.gov/TA_WS/securities/auctioned?type=TIPS&format=json
    (fewer historical rows, same outstanding CUSIPs).
    The reference CPI field is called referenceCpiOnOriginalDatedDate in the
    JSON (not refCpiOnDatedDate as some older docs say).
    Amount outstanding per CUSIP comes from the Monthly Statement of the
    Public Debt on Fiscal Data:
    https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/debt/mspd/mspd_table_3_market

  FedInvest prices
    1. GET https://www.treasurydirect.gov/GA-FI/FedInvest/selectSecurityPriceDate
       to get a session cookie and the hidden _csrf token from the form.
    2. POST the same URL with priceDate=YYYY-MM-DD, submit="Show Prices" and
       _csrf. It answers 302 -> /GA-FI/FedInvest/securityPriceDetail, an HTML
       page with "Prices For: <Month D, YYYY>" and one table of all marketable
       Treasuries. Weekends and holidays return the same page with an empty
       table. (The page also has a "CSV FORMAT" form that POSTs
       priceDateDay/Month/Year + fileType=csv to securityPriceDetail and returns
       the same numbers without a header or a date; we use the HTML because
       it states the date, so we can check we got the day we asked for.)

  Index ratios
    GET https://www.treasurydirect.gov/TA_WS/secindex/search?cusip=<CUSIP>&format=json
    gives the full daily history for one CUSIP, and each row names the monthly
    XML file it came from (e.g. CPI_20261210.xml is the January 2027 table,
    published on the day November CPI came out). The monthly file itself is at
    https://www.treasurydirect.gov/xml/<file> and holds every outstanding TIPS.
    We read the monthly XML files and use the JSON only to find the file names
    and to cross-check the values.

Everything is cached under data/raw/treasury/.
"""
import io
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import date as _date

import numpy as np
import pandas as pd
import requests

from src.config import DATA_RAW

CACHE = DATA_RAW / "treasury"
CACHE.mkdir(parents=True, exist_ok=True)
(CACHE / "fedinvest").mkdir(exist_ok=True)
(CACHE / "tipscpi").mkdir(exist_ok=True)

TD = "https://www.treasurydirect.gov"
FEDINVEST_URL = TD + "/GA-FI/FedInvest/selectSecurityPriceDate"
MSPD_URL = ("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/"
            "v1/debt/mspd/mspd_table_3_market")

# TreasuryDirect sometimes refuses the default python-requests user agent.
HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                         "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}

# Pause between requests so we do not hammer the site.
SLEEP = 0.5


def _today():
    return pd.Timestamp(_date.today())


def _get(url, params=None, session=None, retries=4):
    """GET with a few retries. TreasuryDirect occasionally answers 5xx."""
    s = session or requests
    last = None
    for attempt in range(retries):
        try:
            r = s.get(url, params=params, headers=HEADERS, timeout=90)
            if r.status_code >= 500:
                last = f"HTTP {r.status_code}"
                time.sleep(3 * (attempt + 1))
                continue
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            last = str(e)
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"GET failed for {url}: {last}")


def _fresh(path, max_age_hours):
    return path.exists() and (time.time() - path.stat().st_mtime) < max_age_hours * 3600


def _cached_json(url, params, name, max_age_hours=12):
    """Download a JSON document once and keep the raw text on disk."""
    path = CACHE / name
    if _fresh(path, max_age_hours):
        return json.loads(path.read_text())
    r = _get(url, params)
    data = r.json()
    path.write_text(r.text)
    return data


def _num(x):
    """Treasury sends numbers as strings, with '' for missing."""
    if x is None or str(x).strip() in ("", "null"):
        return np.nan
    return float(str(x).strip())


def _dt(x):
    if x is None or str(x).strip() in ("", "null"):
        return pd.NaT
    return pd.Timestamp(str(x)[:10])


# ---------------------------------------------------------------------------
# 1. TIPS universe
# ---------------------------------------------------------------------------

def tips_auctions(max_age_hours=12):
    """Raw TreasuryDirect auction records for every TIPS ever auctioned.

    One row per auction (original issues and reopenings), all fields as the
    API sends them (strings).
    """
    try:
        data = _cached_json(TD + "/TA_WS/securities/search",
                            {"type": "TIPS", "format": "json"},
                            "td_securities_search_tips.json", max_age_hours)
    except RuntimeError as e:
        print(f"securities/search failed ({e}); trying securities/auctioned")
        data = _cached_json(TD + "/TA_WS/securities/auctioned",
                            {"type": "TIPS", "format": "json"},
                            "td_securities_auctioned_tips.json", max_age_hours)
    df = pd.DataFrame(data)
    # Only inflation-protected records, just in case the filter is ignored.
    return df[df["inflationProtected"] == "Yes"].reset_index(drop=True)


def mspd_tips_outstanding(max_age_hours=24):
    """Per-CUSIP TIPS amounts outstanding from the latest Monthly Statement of
    the Public Debt (MSPD table 3, marketable). Amounts in $ millions.

    MSPD lists one line per auction; the first line of each CUSIP carries the
    inflation-adjusted total. Par outstanding is issued minus redeemed (the
    redeemed column is negative and reflects buybacks).
    """
    path = CACHE / "mspd_tips_latest.json"
    if _fresh(path, max_age_hours):
        rows = json.loads(path.read_text())
    else:
        latest = _get(MSPD_URL, {"sort": "-record_date", "page[size]": 1}).json()
        record_date = latest["data"][0]["record_date"]
        js = _get(MSPD_URL, {
            "filter": f"record_date:eq:{record_date},"
                      "security_class1_desc:eq:Inflation-Protected Securities",
            "page[size]": 10000,
        }).json()
        rows = js["data"]
        path.write_text(json.dumps(rows))
    m = pd.DataFrame(rows)
    m = m[m["security_class2_desc"].str.match(r"^[0-9A-Z]{9}$")].copy()
    for c in ("issued_amt", "inflation_adj_amt", "redeemed_amt", "outstanding_amt"):
        m[c] = m[c].map(_num)
    out = m.groupby("security_class2_desc").agg(
        issued=("issued_amt", "sum"),
        redeemed=("redeemed_amt", "sum"),
        infl_adj_outstanding=("outstanding_amt", "sum"),  # only first line is non-null
        mspd_record_date=("record_date", "first"),
    )
    out["par_outstanding_mm"] = out["issued"] + out["redeemed"].fillna(0)
    out = out.rename(columns={"infl_adj_outstanding": "infl_adj_outstanding_mm"})
    out.index.name = "cusip"
    out["mspd_record_date"] = pd.to_datetime(out["mspd_record_date"])
    return out[["par_outstanding_mm", "infl_adj_outstanding_mm", "mspd_record_date"]].reset_index()


def tips_universe(as_of=None, max_age_hours=12, with_outstanding=True):
    """One row per outstanding TIPS CUSIP (maturity after as_of, default today).

    Reopenings share the CUSIP, coupon, maturity and reference CPI of the
    original issue. For the reopening records the API's datedDate field moves
    to the coupon date before the reopening, so dated_date and
    original_issue_date are taken from the original issue record
    (reopening == "No"). We check that every auction of a CUSIP reports the
    same referenceCpiOnOriginalDatedDate; the column ref_cpi_consistent says
    whether it did (it does for all of them as of Dec 2026).
    """
    as_of = pd.Timestamp(as_of) if as_of is not None else _today()
    raw = tips_auctions(max_age_hours)
    raw = raw.assign(
        maturity=raw["maturityDate"].map(_dt),
        issue=raw["issueDate"].map(_dt),
        auction=raw["competitiveAuctionCloseDate"].map(_dt),
    )
    live = raw[raw["maturity"] > as_of]

    rows = []
    for cusip, g in live.groupby("cusip"):
        g = g.sort_values("issue")
        orig = g[g["reopening"] == "No"]
        orig = orig.iloc[0] if len(orig) else g.iloc[0]
        ref_cpis = g["referenceCpiOnOriginalDatedDate"].replace("", np.nan).dropna().unique()
        rows.append({
            "cusip": cusip,
            # interestRate is a percent string like "2.375"; round away float noise
            "coupon": round(_num(orig["interestRate"]) / 100.0, 8),
            "dated_date": _dt(orig["originalDatedDate"]) if orig["originalDatedDate"] else _dt(orig["datedDate"]),
            "original_issue_date": _dt(orig["originalIssueDate"]) if orig["originalIssueDate"] else orig["issue"],
            "maturity_date": orig["maturity"],
            "ref_cpi_dated_date": _num(orig["referenceCpiOnOriginalDatedDate"]),
            "ref_cpi_consistent": len(ref_cpis) == 1,
            "term": orig["originalSecurityTerm"] or orig["securityTerm"],
            "security_type": orig["securityType"],
            "n_auctions": len(g),
            "last_auction_date": g["auction"].max(),
            "last_issue_date": g["issue"].max(),
            # Sum of par awarded across all auctions, in $ millions (before buybacks)
            "total_issued_mm": g["grandTotalParAwarded"].map(_num).sum() / 1e6,
        })
    uni = pd.DataFrame(rows).sort_values(["maturity_date", "cusip"]).reset_index(drop=True)

    bad = uni.loc[~uni["ref_cpi_consistent"], "cusip"].tolist()
    if bad:
        print(f"Warning: reopenings report a different reference CPI for {bad}")

    if with_outstanding:
        try:
            uni = uni.merge(mspd_tips_outstanding(), on="cusip", how="left")
        except RuntimeError as e:
            print(f"MSPD amounts outstanding not available: {e}")
    return uni


# ---------------------------------------------------------------------------
# 2. FedInvest prices
# ---------------------------------------------------------------------------

class FedInvestSession:
    """Keeps the cookie and CSRF token so we can POST one date after another."""

    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update(HEADERS)
        self.token = None

    def _refresh_token(self):
        r = _get(FEDINVEST_URL, session=self.s)
        self.token = re.search(r'name="_csrf" value="([^"]+)"', r.text).group(1)

    def page(self, day):
        """HTML of the FedInvest price page for one date."""
        if self.token is None:
            self._refresh_token()
        for attempt in range(4):
            try:
                r = self.s.post(FEDINVEST_URL, timeout=90, data={
                    "priceDate": day.strftime("%Y-%m-%d"),
                    "submit": "Show Prices",
                    "_csrf": self.token,
                })
                if r.status_code == 200 and "Prices For:" in r.text:
                    # The result page carries a fresh token we can reuse.
                    tokens = re.findall(r'name="_csrf" value="([^"]+)"', r.text)
                    if tokens:
                        self.token = tokens[-1]
                    return r.text
            except requests.RequestException:
                pass
            # Token or session probably expired: start again.
            time.sleep(3 * (attempt + 1))
            self.s = requests.Session()
            self.s.headers.update(HEADERS)
            self._refresh_token()
        raise RuntimeError(f"FedInvest request failed for {day:%Y-%m-%d}")


PRICE_COLS = ["date", "cusip", "security_type", "rate", "maturity_date",
              "buy", "sell", "end_of_day"]


def _parse_fedinvest(html, day):
    """Turn the FedInvest result page into a DataFrame. Checks the date."""
    m = re.search(r"Prices For:\s*([A-Za-z]+ \d{1,2}, \d{4})", html)
    if m is None or pd.Timestamp(m.group(1)) != day:
        raise RuntimeError(f"FedInvest page is not for {day:%Y-%m-%d}: {m and m.group(1)}")
    tables = pd.read_html(io.StringIO(html), match="CUSIP", converters={
        "CUSIP": str, "RATE": str, "BUY": str, "SELL": str, "END OF DAY": str})
    t = tables[-1]
    if t.empty:
        return pd.DataFrame(columns=PRICE_COLS)
    out = pd.DataFrame({
        "date": day,
        "cusip": t["CUSIP"].str.strip(),
        "security_type": t["SECURITY TYPE"].str.strip(),
        # Rate is shown as a percent like "0.375%"; store it as a decimal.
        "rate": t["RATE"].str.rstrip("%").astype(float).div(100).round(8),
        "maturity_date": pd.to_datetime(t["MATURITY DATE"], format="%m/%d/%Y"),
        "buy": t["BUY"].astype(float),
        "sell": t["SELL"].astype(float),
        "end_of_day": t["END OF DAY"].astype(float),
    })
    # FedInvest shows 0.000000 when it has no buy (or sell) price.
    for c in ("buy", "sell", "end_of_day"):
        out.loc[out[c] == 0, c] = np.nan
    return out[PRICE_COLS]


def fedinvest_prices(date, session=None, refresh=False):
    """End-of-day FedInvest prices for every marketable Treasury on one date.

    Columns: date, cusip, security_type, rate (decimal), maturity_date,
    buy, sell, end_of_day. Empty DataFrame on weekends and holidays.

    Prices are per 100 par. For TIPS these are REAL clean prices: they are
    not multiplied by the index ratio and exclude accrued interest. We checked
    this against the 8 TIPS reopening auctions from Nov 2025 to Nov 2026 (see
    check_tips_prices_are_real). Read as real clean prices, the FedInvest end
    of day price on auction day implies a real yield 0 to 4.4 bp below the
    auction high yield every time (end of day marks sit a little rich to the
    1pm auction stop). Read as inflation-adjusted prices, the implied real
    yield is off by up to 43 bp, growing with the index ratio. Clearest case,
    30-year reopening on 20 Aug 2026 (index ratio 1.031): FedInvest 88.34,
    auction unadjusted price 88.32, adjusted price 91.02. When the index ratio
    is close to 1 (e.g. a reopening two months after the original issue) the
    check cannot tell the two apart, so rely on the longer seasoned cases.
    """
    day = pd.Timestamp(date).normalize()
    path = CACHE / "fedinvest" / f"{day:%Y-%m-%d}.csv"
    if path.exists() and not refresh:
        df = pd.read_csv(path, dtype={"cusip": str},
                         parse_dates=["date", "maturity_date"])
        return df[PRICE_COLS]
    session = session or FedInvestSession()
    df = _parse_fedinvest(session.page(day), day)
    # On the day itself FedInvest shows buy and sell prices but the end of day
    # column is still 0.000000 (it is filled in later). Only cache a day once
    # it is complete, or once it is a few days old (holidays stay empty), so
    # a day that is not finished yet gets downloaded again next time.
    complete = len(df) > 0 and df["end_of_day"].notna().any()
    if complete or day < _today() - pd.Timedelta(days=3):
        df.to_csv(path, index=False)
    return df


def _has_eod(df):
    return len(df) > 0 and df["end_of_day"].notna().any()


def fedinvest_history(start, end, sleep=SLEEP, verbose=False):
    """Stack fedinvest_prices over every weekday from start to end.

    Holidays and days with no prices are skipped. A day whose end of day
    prices are not posted yet (normally only today) is kept, with end_of_day
    missing. Each complete day is cached on disk so a rerun only downloads
    new days.
    """
    session = FedInvestSession()
    frames = []
    for day in pd.bdate_range(pd.Timestamp(start), pd.Timestamp(end)):
        cached = (CACHE / "fedinvest" / f"{day:%Y-%m-%d}.csv").exists()
        try:
            df = fedinvest_prices(day, session=session)
        except RuntimeError as e:
            print(f"  skipping {day:%Y-%m-%d}: {e}")
            continue
        if verbose:
            print(f"  {day:%Y-%m-%d}: {len(df)} rows{' (cache)' if cached else ''}")
        if len(df):
            frames.append(df)
        if not cached:
            time.sleep(sleep)
    if not frames:
        return pd.DataFrame(columns=PRICE_COLS)
    return pd.concat(frames, ignore_index=True)


def latest_price_date(max_back=10):
    """Most recent date (today or earlier) with FedInvest end of day prices.

    Today usually has buy/sell prices but no end of day price until later,
    so today is only returned once its end of day prices are up.
    """
    session = FedInvestSession()
    day = _today()
    for _ in range(max_back):
        if day.weekday() < 5 and _has_eod(fedinvest_prices(day, session=session)):
            return day
        day -= pd.Timedelta(days=1)
        time.sleep(SLEEP)
    raise RuntimeError("No FedInvest prices found in the last few days")


# --- sanity check: are FedInvest TIPS prices real or inflation-adjusted? ----

def _coupon_dates(maturity, settle):
    """Previous and all remaining semiannual coupon dates for a bond."""
    dates = [maturity]
    while dates[-1] > settle:
        dates.append(dates[-1] - pd.DateOffset(months=6))
    prev = dates[-1]
    remaining = sorted(d for d in dates if d > settle)
    return prev, remaining


def real_yield_from_clean_price(price, coupon, maturity, settle):
    """Street-convention semiannual yield from a clean price (per 100).

    Only used for the sanity check below, not for analytics.
    """
    maturity, settle = pd.Timestamp(maturity), pd.Timestamp(settle)
    prev, rem = _coupon_dates(maturity, settle)
    period_days = (rem[0] - prev).days
    w = (rem[0] - settle).days / period_days
    accrued = 100 * coupon / 2 * (settle - prev).days / period_days
    dirty = price + accrued

    def pv(y):
        v = 1 / (1 + y / 2)
        k = np.arange(len(rem)) + w
        return (100 * coupon / 2 * v ** k).sum() + 100 * v ** k[-1]

    lo, hi = -0.05, 0.20
    for _ in range(200):
        mid = (lo + hi) / 2
        if pv(mid) > dirty:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def check_tips_prices_are_real(lookback_days=400, sleep=SLEEP):
    """Compare FedInvest end-of-day TIPS prices with TIPS reopening auctions.

    For every TIPS reopening in the lookback window (the CUSIP already trades,
    so FedInvest has a price on auction day) we compare the FedInvest price
    with the auction's unadjusted (real) and adjusted (times index ratio)
    prices, and the real yield implied by the FedInvest price with the auction
    high yield. Settlement for the yield is the auction issue date so the
    comparison is like for like.
    """
    raw = tips_auctions()
    raw = raw[raw["reopening"] == "Yes"].copy()
    raw["auction"] = raw["competitiveAuctionCloseDate"].map(_dt)
    raw = raw[raw["auction"] >= _today() - pd.Timedelta(days=lookback_days)]
    session = FedInvestSession()
    rows = []
    for _, a in raw.sort_values("auction").iterrows():
        cached = (CACHE / "fedinvest" / f"{a['auction']:%Y-%m-%d}.csv").exists()
        px = fedinvest_prices(a["auction"], session=session)
        if not cached:
            time.sleep(sleep)
        p = px.loc[px["cusip"] == a["cusip"], "end_of_day"]
        if p.empty:
            continue
        p = float(p.iloc[0])
        coupon = _num(a["interestRate"]) / 100
        ir = _num(a["indexRatioOnIssueDate"])
        mat, settle = _dt(a["maturityDate"]), _dt(a["issueDate"])
        rows.append({
            "auction_date": a["auction"], "cusip": a["cusip"], "term": a["securityTerm"],
            "fedinvest_eod": p,
            "auction_unadjusted_price": _num(a["unadjustedPrice"]),
            "auction_adjusted_price": _num(a["adjustedPrice"]),
            "auction_high_yield": _num(a["highYield"]),
            "yield_if_real_price": 100 * real_yield_from_clean_price(p, coupon, mat, settle),
            "yield_if_adjusted_price": 100 * real_yield_from_clean_price(p / ir, coupon, mat, settle),
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 3. Published reference CPI and index ratios
# ---------------------------------------------------------------------------

def _secindex_history(cusip, max_age_hours=12):
    """Full published daily reference CPI / index ratio history for one CUSIP
    from the TA_WS secindex service (JSON)."""
    data = _cached_json(TD + "/TA_WS/secindex/search",
                        {"cusip": cusip, "format": "json"},
                        f"secindex_{cusip}.json", max_age_hours)
    df = pd.DataFrame(data)
    df["date"] = pd.to_datetime(df["indexDate"].str[:10])
    return df


def index_xml_files(probe_cusip=None):
    """Map month ('YYYY-MM') -> name of the monthly XML file Treasury published.

    Uses the secindex history of a long-lived TIPS, whose rows name the file
    they came from. The default probe is the longest outstanding TIPS.
    """
    if probe_cusip is None:
        uni = tips_universe(with_outstanding=False)
        probe_cusip = uni.sort_values("maturity_date")["cusip"].iloc[-1]
    h = _secindex_history(probe_cusip)
    h = h[h["xmlFileName"].str.len() > 0]
    h["month"] = h["date"].dt.strftime("%Y-%m")
    return h.groupby("month")["xmlFileName"].last().to_dict()


def _parse_cpi_xml(path):
    """Rows of (cusip, date, ref_cpi, index_ratio) from one monthly XML file.

    The numbers are kept as the published text too (ref_cpi_text,
    index_ratio_text) so tests can compare digit for digit.

    Treasury switched XML layouts during 2026, so we read both:
      old (e.g. CPI_20260812.xml): <bpd:RefCPIData><MonthlyCPI>..., then flat
          <DailyIndexRatio> elements each with CUSIP, Date, RefCPI, IndexRatio
      new (e.g. CPI_20261210.xml): <Data><TreasuryReferenceCPI><Summary>...,
          then <Security> elements with CUSIP and nested <DailyIndexRatio>
          elements holding Date, ReferenceCPI, IndexRatio
    """
    root = ET.parse(path).getroot()
    summary = next(root.iter("Summary"), None)
    if summary is None:
        summary = next(root.iter("MonthlyCPI"))
    # Month is "November" in the new layout and "JUL" in the old one.
    cpi_month = pd.Timestamp(f"1 {summary.findtext('Month').strip()} "
                             f"{summary.findtext('Year').strip()}").strftime("%Y-%m")
    cpi_value = float(summary.findtext("CPI"))

    def row(cusip, d):
        ref_txt = (d.findtext("ReferenceCPI") or d.findtext("RefCPI")).strip()
        ir_txt = d.findtext("IndexRatio").strip()
        return {
            "cusip": cusip,
            "date": pd.Timestamp(d.findtext("Date").strip()),
            "ref_cpi": float(ref_txt),
            "index_ratio": float(ir_txt),
            "ref_cpi_text": ref_txt,
            "index_ratio_text": ir_txt,
            "source_file": path.name,
            # The CPI print that made this table available (e.g. the
            # January table is published with November CPI).
            "latest_cpi_month": cpi_month,
            "latest_cpi_nsa": cpi_value,
        }

    rows = []
    securities = list(root.iter("Security"))
    if securities:
        for sec in securities:
            cusip = sec.findtext("CUSIP").strip()
            rows += [row(cusip, d) for d in sec.iter("DailyIndexRatio")]
    else:
        rows = [row(d.findtext("CUSIP").strip(), d) for d in root.iter("DailyIndexRatio")]
    if not rows:
        raise RuntimeError(f"No index ratios found in {path.name}")
    return pd.DataFrame(rows)


def default_months(today=None):
    """Previous, current and next month as 'YYYY-MM' strings."""
    t = pd.Timestamp(today) if today is not None else _today()
    p = t.to_period("M")
    return [str(p - 1), str(p), str(p + 1)]


def index_ratio_tables(cusips=None, months=None, sleep=SLEEP):
    """Published daily reference CPI and index ratios.

    cusips: list of CUSIPs to keep (default: the outstanding universe).
    months: list of 'YYYY-MM' (default: previous, current and next month).
    A month whose table is not published yet is skipped with a message;
    the next month's table appears on CPI release day (around the 10th-15th).

    Columns: cusip, date, ref_cpi, index_ratio, plus the published text of
    both numbers, the source XML file and the CPI print behind it.
    """
    months = months or default_months()
    if cusips is None:
        cusips = tips_universe(with_outstanding=False)["cusip"].tolist()
    files = index_xml_files()
    frames = []
    for month in months:
        name = files.get(month)
        if name is None:
            print(f"  index ratio table for {month} is not published yet")
            continue
        path = CACHE / "tipscpi" / name
        if not path.exists():
            r = _get(f"{TD}/xml/{name}")
            path.write_bytes(r.content)
            time.sleep(sleep)
        df = _parse_cpi_xml(path)
        df = df[df["date"].dt.strftime("%Y-%m") == month]
        frames.append(df)

        # A TIPS first issued after the monthly file was posted (e.g. the new
        # 5-year dated 15 Oct 2026, auctioned after the November table came out)
        # is missing from that XML file. Treasury adds its rows to the secindex
        # database later, so fill those gaps from the JSON service.
        for cusip in sorted(set(cusips) - set(df["cusip"])):
            h = _secindex_history(cusip)
            h = h[h["date"].dt.strftime("%Y-%m") == month]
            if h.empty:
                continue
            frames.append(pd.DataFrame({
                "cusip": cusip,
                "date": h["date"],
                "ref_cpi": h["referenceCPI"].astype(float),
                "index_ratio": h["indexRatio"].astype(float),
                "ref_cpi_text": h["referenceCPI"],
                "index_ratio_text": h["indexRatio"],
                "source_file": "secindex_json:" + h["xmlFileName"],
                "latest_cpi_month": df["latest_cpi_month"].iloc[0],
                "latest_cpi_nsa": df["latest_cpi_nsa"].iloc[0],
            }))
    out = pd.concat(frames, ignore_index=True)
    out = out[out["cusip"].isin(cusips)]
    return out.sort_values(["cusip", "date"]).reset_index(drop=True)


def crosscheck_index_ratios(tables, cusip):
    """Compare the XML values for one CUSIP with the secindex JSON service.
    Returns the number of dates compared and the number that differ."""
    js = _secindex_history(cusip)
    js = js[["date", "referenceCPI", "indexRatio"]]
    x = tables[tables["cusip"] == cusip].merge(js, on="date")
    differ = ((x["ref_cpi_text"] != x["referenceCPI"]) |
              (x["index_ratio_text"] != x["indexRatio"])).sum()
    return len(x), int(differ)


# ---------------------------------------------------------------------------
# 4. Pull everything
# ---------------------------------------------------------------------------

def main(n_days=65):
    print("TIPS universe ...")
    uni = tips_universe()
    uni.to_parquet(CACHE / "tips_universe.parquet", index=False)
    print(f"  {len(uni)} outstanding TIPS, maturities "
          f"{uni.maturity_date.min():%Y-%m-%d} to {uni.maturity_date.max():%Y-%m-%d}; "
          f"ref CPI consistent across reopenings: {uni.ref_cpi_consistent.all()}")
    print(uni.head(3).to_string())

    print("\nFedInvest prices ...")
    last = latest_price_date()
    # Ask for a few extra weekdays so holidays still leave n_days price dates.
    start = pd.bdate_range(end=last, periods=n_days + 5)[0]
    px = fedinvest_history(start, last)
    px.to_parquet(CACHE / "fedinvest_prices.parquet", index=False)
    tips_px = px[px.security_type == "TIPS"]
    print(f"  {px.date.nunique()} price dates from {px.date.min():%Y-%m-%d} to "
          f"{px.date.max():%Y-%m-%d}; {len(px)} rows, {len(tips_px)} TIPS rows")
    missing = set(uni.cusip) - set(tips_px.loc[tips_px.date == last, "cusip"])
    print(f"  universe CUSIPs without a price on {last:%Y-%m-%d}: {sorted(missing) or 'none'}")
    print(tips_px.tail(3).to_string())

    print("\nAre FedInvest TIPS prices real clean prices? (reopening auctions)")
    chk = check_tips_prices_are_real()
    print(chk.round(4).to_string())

    print("\nIndex ratio tables ...")
    months = sorted({str(p) for p in pd.period_range(px.date.min(), last, freq="M")}
                    | set(default_months()))
    ir = index_ratio_tables(uni.cusip.tolist(), months=months)
    ir.to_parquet(CACHE / "index_ratios.parquet", index=False)
    by_month = ir.groupby(ir.date.dt.strftime("%Y-%m")).agg(
        rows=("cusip", "size"), cusips=("cusip", "nunique"), file=("source_file", "first"))
    print(f"  {len(ir)} rows")
    print(by_month.to_string())
    probe = uni.cusip.iloc[-1]
    n, bad = crosscheck_index_ratios(ir, probe)
    print(f"  XML vs secindex JSON for {probe}: {n} dates compared, {bad} differ")
    print(ir[["cusip", "date", "ref_cpi", "index_ratio", "source_file"]].tail(3).to_string())


if __name__ == "__main__":
    main()
