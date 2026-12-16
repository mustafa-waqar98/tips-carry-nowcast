"""Seasonal carry strategy in front-end breakevens, backtested from 2015.

Idea
----
TIPS accrue on NSA CPI with a 3-month lag, so over the next few months a
front-end TIPS earns an inflation accrual that is partly known and partly
forecastable. A long breakeven position (long TIPS, short the matched
nominal Treasury, real-DV01 neutral) earns that accrual minus what the
market already prices in. When our projected carry on that position is
bigger than the cost of getting in and out, we take it: long breakeven if
the projected carry is positive, short breakeven if it is negative.

Timing (all real time)
----------------------
Entry is at the FedInvest close on the day before each CPI release, which
is the day our nowcast for that month is made. Call the month about to be
released T. At entry, CPI through T-1 is published.
- 1-month hold (exit the day before the next CPI release): the exit
  reference CPI needs CPI for T-1 (known) and T (our nowcast). So the
  1-month trade is a pure bet on tomorrow's NSA print.
- 2- and 3-month holds also need T+1 and T+2.

Projection variants (the only thing that differs between them)
---------------------------------------------------------------
- nowcast: CPI for month T = our real-time NSA level nowcast.
- naive:   CPI for month T = CPI[T-1] x CPI[T-12] / CPI[T-13] (last year's
           same-month NSA change).
- oracle:  CPI for month T = the actual print (an upper bound, not tradable).
Months T+1 and T+2 use the naive same-month change in every variant, so
any difference between nowcast and naive comes from the month-T nowcast.

Instruments
-----------
The three shortest TIPS that mature at least 30 days after the exit, from
every TIPS ever issued (no survivorship bias). Each is paired with the
nominal note or bond (maturing on the 15th, so the coupon schedule is
regular) whose maturity is closest, within 92 days. Prices are FedInvest
end-of-day marks; TIPS prices are real clean prices.

Costs ("1x")
------------
- Bid/ask: half of max(FedInvest buy/sell spread, a floor) on each leg on
  entry and exit. Floors: 1/32 for TIPS and 1/128 for nominals (full
  spread, per 100 face).
- Financing: both legs at the overnight rate (SOFR, or fed funds before
  SOFR existed) plus a repo bid/offer of 10bp a year on the cash of both
  legs.
"2x" doubles the bid/ask and the repo bid/offer.

Everything is in bp of breakeven: P&L divided by the position's real DV01.
"""

import warnings

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

from src import tips_math as tm
from src.config import DATA_PROCESSED, OUTPUTS
from src.data import curves, fred, treasury

HORIZONS = (1, 2, 3)
N_BONDS = 3
TIPS_FLOOR = 1 / 32
NOM_FLOOR = 1 / 128
REPO_BIDOFFER = 0.0010
MAX_MATURITY_GAP = 92
VARIANTS = ("nowcast", "naive", "oracle")


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

def load_inputs():
    bt = pd.read_csv(DATA_PROCESSED / "nowcast_backtest_full.csv", parse_dates=["target", "release", "as_of"])
    bt = bt[bt["target"] >= "2015-09-01"].dropna(subset=["nc_nsa_level"]).reset_index(drop=True)
    cpi = tm.fill_missing_cpi_for_tips(fred.get_series("CPIAUCNS").asfreq("MS"))
    tips = treasury.tips_universe(as_of="2015-06-01", with_outstanding=False)
    # Overnight rate: SOFR when it exists, effective fed funds before (April 2018).
    sofr = curves.sofr()["SOFR"].dropna() / 100
    dff = fred.get_series("DFF").dropna() / 100
    rate = pd.concat([dff[dff.index < sofr.index.min()], sofr]).sort_index()
    rate = rate.asfreq("D").ffill()
    return bt, cpi, tips, rate


def prices_on(day):
    """FedInvest prices on `day`, stepping back to the previous business day if needed."""
    for back in range(5):
        d = pd.Timestamp(day) - pd.Timedelta(days=back)
        p = treasury.fedinvest_prices(d)
        if len(p) and p["end_of_day"].notna().any():
            return d, p
    raise RuntimeError(f"no FedInvest prices near {day}")


def projected_cpi(cpi, target, variant, nowcast_level, horizon):
    """CPI path known at entry plus projected months T .. T+horizon-1."""
    path = cpi[cpi.index < target].copy()
    for k in range(horizon):
        m = target + relativedelta(months=k)
        if k == 0 and variant == "nowcast":
            path[m] = nowcast_level
        elif k == 0 and variant == "oracle":
            path[m] = cpi[m]
        else:
            same = cpi[m - relativedelta(months=12)] / cpi[m - relativedelta(months=13)]
            path[m] = path[m - relativedelta(months=1)] * same
    return path.sort_index()


# ---------------------------------------------------------------------------
# One pair: value at constant yields (projected) and with realised prices
# ---------------------------------------------------------------------------

def _leg_value(clean, settle, coupon, maturity, ir_fn):
    """Cash value per 100 face at `settle`: (clean + accrued) x index ratio."""
    return (clean + tm.real_accrued(settle, coupon, maturity)) * ir_fn(settle)


def _coupons(s0, s1, coupon, maturity, ir_fn):
    """Coupon cash paid in (s0, s1], each at its own index ratio."""
    return sum(100 * coupon / 2 * ir_fn(d) for d in tm.coupon_dates(maturity) if s0 < d <= s1)


def pair_trade(tip, nom, t0, t1, px0, px1, cpi_known, paths, rate):
    """Projected carry under every variant and the realised P&L, for long breakeven.

    Long 100 face TIPS, short k face nominal, k set so the real DV01 of the
    TIPS (times its index ratio) equals the nominal DV01. Returns a dict in bp.
    """
    s0, s1 = tm.settlement_date(t0), tm.settlement_date(t1)
    days = (s1 - s0).days
    c_t, m_t, ref = tip["coupon"], tip["maturity_date"], tip["ref_cpi_dated_date"]
    c_n, m_n = nom["rate"], nom["maturity_date"]

    ir_known = lambda d: tm.index_ratio(d, ref, cpi_known)
    one = lambda d: 1.0

    clean_t0, clean_n0 = px0[tip["cusip"]], px0[nom["cusip"]]
    y_t = tm.yield_from_clean(clean_t0, s0, c_t, m_t)
    y_n = tm.yield_from_clean(clean_n0, s0, c_n, m_n)
    ir0 = ir_known(s0)
    dv_t = tm.real_dv01(y_t, s0, c_t, m_t) * ir0
    dv_n = tm.real_dv01(y_n, s0, c_n, m_n)
    k = dv_t / dv_n

    cash_t0 = _leg_value(clean_t0, s0, c_t, m_t, ir_known)
    cash_n0 = _leg_value(clean_n0, s0, c_n, m_n, one)
    r_entry = rate.asof(t0)
    r_real = rate[s0:s1 - pd.Timedelta(days=1)].mean()

    def position_pnl(clean_t1, clean_n1, ir_fn, r):
        v_t = _leg_value(clean_t1, s1, c_t, m_t, ir_fn) + _coupons(s0, s1, c_t, m_t, ir_fn)
        v_n = _leg_value(clean_n1, s1, c_n, m_n, one) + _coupons(s0, s1, c_n, m_n, one)
        pnl_t = v_t - cash_t0 * (1 + r * days / 360)
        pnl_n = v_n - cash_n0 * (1 + r * days / 360)
        return (pnl_t - k * pnl_n) / dv_t

    out = {}
    # Constant-yield exit prices: carry and roll-down at unchanged yields.
    clean_t1_cy = tm.clean_from_yield(y_t, s1, c_t, m_t)
    clean_n1_cy = tm.clean_from_yield(y_n, s1, c_n, m_n)
    for v, path in paths.items():
        ir_fn = lambda d, p=path: tm.index_ratio(d, ref, p)
        out[f"carry_{v}"] = position_pnl(clean_t1_cy, clean_n1_cy, ir_fn, r_entry)

    # Realised: actual exit prices, actual CPI, actual average overnight rate.
    ir_act = lambda d: tm.index_ratio(d, ref, paths["actual"])
    out["pnl"] = position_pnl(px1[tip["cusip"]], px1[nom["cusip"]], ir_act, r_real)

    # Costs in bp (round trip).
    def half(p_full_spread, floor):
        return max(p_full_spread if np.isfinite(p_full_spread) else 0.0, floor) / 2
    ba_t = 2 * half(tip["spread0"], TIPS_FLOOR) * ir0
    ba_n = 2 * k * half(nom["spread0"], NOM_FLOOR)
    bidask = ba_t + ba_n
    repo = REPO_BIDOFFER * (cash_t0 + k * cash_n0) * days / 360
    out.update(bidask_bp=bidask / dv_t, repo_bp=repo / dv_t, bidask_tips_bp=ba_t / dv_t, bidask_nom_bp=ba_n / dv_t,
               fi_spread_tips=tip["spread0"], fi_spread_nom=nom["spread0"],
               # FedInvest buy/sell spread expressed in bp of yield on each bond
               fi_spread_tips_bp=tip["spread0"] / (dv_t / ir0) if np.isfinite(tip["spread0"]) else np.nan,
               fi_spread_nom_bp=nom["spread0"] / dv_n if np.isfinite(nom["spread0"]) else np.nan,
               years_to_maturity=(m_t - s0).days / 365.25,
               hedge_k=k, real_yield=y_t,
               nominal_yield=y_n, be_bp=(y_n - y_t) * 1e4, days=days, dv01_tips=dv_t)
    return out


# ---------------------------------------------------------------------------
# Backtest
# ---------------------------------------------------------------------------

def _price_table(p):
    p = p.copy()
    p["spread0"] = p["buy"] - p["sell"]
    return p.set_index("cusip")


def build_trades():
    warnings.filterwarnings("ignore")
    bt, cpi, tips, rate = load_inputs()
    entries = bt[["target", "as_of", "nc_nsa_level"]].copy()
    price_cache = {}

    def get_px(day):
        if day not in price_cache:
            price_cache[day] = prices_on(day)
        return price_cache[day]

    rows = []
    for i, e in entries.iterrows():
        target, t0 = e["target"], e["as_of"]
        d0, p0 = get_px(t0)
        p0 = _price_table(p0)
        for h in HORIZONS:
            # Exit: the day before the CPI release h months later.
            later = entries[entries["target"] == target + relativedelta(months=h)]
            if later.empty:
                continue
            d1, p1 = get_px(later["as_of"].iloc[0])
            p1 = _price_table(p1)
            known = cpi[cpi.index < target]
            paths = {v: projected_cpi(cpi, target, v, e["nc_nsa_level"], h) for v in VARIANTS}
            # Actual path: every month needed at exit is published by then.
            paths["actual"] = cpi
            elig = tips[(tips["maturity_date"] > d1 + pd.Timedelta(days=30))
                        & tips["cusip"].isin(p0.index) & tips["cusip"].isin(p1.index)
                        & (tips["dated_date"] <= d0)]
            elig = elig.sort_values("maturity_date").head(N_BONDS)
            noms = p0[p0["security_type"].isin(["MARKET BASED NOTE", "MARKET BASED BOND"])
                      & (p0["maturity_date"].dt.day == 15)
                      & p0.index.isin(p1.index)].reset_index()
            for rank, (_, tip) in enumerate(elig.iterrows(), start=1):
                gap = (noms["maturity_date"] - tip["maturity_date"]).abs().dt.days
                if gap.empty or gap.min() > MAX_MATURITY_GAP:
                    continue
                nom = noms.loc[gap.idxmin()]
                tip = tip.copy()
                tip["spread0"] = p0.loc[tip["cusip"], "spread0"]
                try:
                    r = pair_trade(tip, nom, d0, d1, p0["end_of_day"], p1["end_of_day"],
                                   known, paths, rate)
                except (KeyError, ValueError) as err:
                    print(f"skip {target:%Y-%m} h={h} {tip['cusip']}: {err}")
                    continue
                r.update(target=target, entry=d0, exit=d1, horizon=h, rank=rank,
                         tips_cusip=tip["cusip"], tips_maturity=tip["maturity_date"],
                         nominal_cusip=nom["cusip"], nominal_maturity=nom["maturity_date"],
                         maturity_gap_days=int(gap.min()))
                rows.append(r)
    trades = pd.DataFrame(rows)
    trades.to_csv(OUTPUTS / "seasonal_carry_pairs.csv", index=False)
    return trades


def _hac_t(x, lags):
    """t-statistic of the mean with a Newey-West variance (Bartlett weights)."""
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 5:
        return np.nan
    d = x - x.mean()
    v = d @ d / n
    for l in range(1, lags + 1):
        v += 2 * (1 - l / (lags + 1)) * (d[l:] @ d[:-l]) / n
    return x.mean() / np.sqrt(v / n) if v > 0 else np.nan


def evaluate(trades, cost_mult=1.0):
    """Apply the rule for each variant and summarise.

    Rule: trade if |projected carry| > round-trip bid/ask + repo bid/offer
    (financing at the overnight rate is already inside the carry). Direction
    is the sign of the projected carry.
    """
    t = trades.copy()
    t["cost_bp"] = cost_mult * (t["bidask_bp"] + t["repo_bp"])
    summary, monthly = [], {}
    for v in VARIANTS:
        sig = t[f"carry_{v}"]
        trade = sig.abs() > t["cost_bp"]
        side = np.sign(sig).where(trade, 0)
        t[f"side_{v}"] = side
        t[f"net_{v}"] = (side * t["pnl"] - trade * t["cost_bp"]).where(trade, 0.0)
        for h in HORIZONS:
            th = t[t["horizon"] == h]
            taken = th[th[f"side_{v}"] != 0]
            # One number per entry month: the sum over the (up to 3) bonds.
            m = th.groupby("target")[f"net_{v}"].sum()
            monthly[(v, h)] = m
            summary.append(dict(
                variant=v, horizon_m=h, cost_mult=cost_mult,
                pairs_available=len(th), trades=len(taken),
                share_long=(taken[f"side_{v}"] > 0).mean() if len(taken) else np.nan,
                hit_rate=(taken[f"net_{v}"] > 0).mean() if len(taken) else np.nan,
                mean_gross_bp=(taken[f"side_{v}"] * taken["pnl"]).mean() if len(taken) else np.nan,
                mean_cost_bp=taken["cost_bp"].mean() if len(taken) else np.nan,
                mean_net_bp=taken[f"net_{v}"].mean() if len(taken) else np.nan,
                total_net_bp=taken[f"net_{v}"].sum(),
                months=len(m),
                monthly_t_hac=_hac_t(m.values, max(h - 1, 1)),
                usd_per_10k_dv01=taken[f"net_{v}"].sum() * 1e4,
            ))
    summ = pd.DataFrame(summary)
    # Value of the nowcast: paired difference of monthly P&L, nowcast minus naive.
    diffs = []
    for h in HORIZONS:
        d = (monthly[("nowcast", h)] - monthly[("naive", h)]).dropna()
        diffs.append(dict(horizon_m=h, cost_mult=cost_mult, months=len(d),
                          mean_diff_bp_per_month=d.mean(), total_diff_bp=d.sum(),
                          t_hac=_hac_t(d.values, max(h - 1, 1))))
    return t, summ, pd.DataFrame(diffs)


def carry_accuracy(trades):
    """How well each variant's projected carry predicted the carry that actually
    accrued (the oracle carry), and how much of the realised P&L was carry."""
    out = []
    for h in HORIZONS:
        th = trades[trades["horizon"] == h]
        for v in ("nowcast", "naive"):
            err = th[f"carry_{v}"] - th["carry_oracle"]
            out.append(dict(horizon_m=h, variant=v, carry_rmse_bp=np.sqrt((err ** 2).mean()),
                            sign_agree_with_oracle=(np.sign(th[f"carry_{v}"]) == np.sign(th["carry_oracle"])).mean()))
        mtm = th["pnl"] - th["carry_oracle"]
        slope, lo, hi = _slope_ci(th)
        out.append(dict(horizon_m=h, variant="realised",
                        corr_pnl_with_oracle_carry=th["pnl"].corr(th["carry_oracle"]),
                        std_oracle_carry_bp=th["carry_oracle"].std(), std_mtm_bp=mtm.std(),
                        slope_pnl_on_carry=slope, slope_ci95_lo=lo, slope_ci95_hi=hi))
    return pd.DataFrame(out)


def _slope_ci(th, n_boot=2000, seed=0):
    """Slope of total P&L on realised carry, with a 95% interval from a bootstrap
    that resamples whole entry months (the three pairs of a month move together).

    If the market ignored the seasonal path, P&L would be carry plus unrelated
    noise and the slope would be 1. A slope near 0 means carry did not show up
    in P&L; the interval says how much of it could have.
    """
    slope = np.polyfit(th["carry_oracle"], th["pnl"], 1)[0]
    groups = [g for _, g in th.groupby("target")]
    rng = np.random.default_rng(seed)
    boot = []
    for _ in range(n_boot):
        d = pd.concat([groups[i] for i in rng.integers(0, len(groups), len(groups))])
        boot.append(np.polyfit(d["carry_oracle"], d["pnl"], 1)[0])
    return slope, np.percentile(boot, 2.5), np.percentile(boot, 97.5)


def run(rebuild=True):
    trades = build_trades() if rebuild else pd.read_csv(
        OUTPUTS / "seasonal_carry_pairs.csv", parse_dates=["target", "entry", "exit"])
    summs, diffs = [], []
    for mult in (1.0, 2.0):
        t, s, d = evaluate(trades, mult)
        summs.append(s)
        diffs.append(d)
        if mult == 1.0:
            t.to_csv(OUTPUTS / "seasonal_carry_trades.csv", index=False)
    summ = pd.concat(summs, ignore_index=True)
    diff = pd.concat(diffs, ignore_index=True)
    acc = carry_accuracy(trades)
    summ.to_csv(OUTPUTS / "seasonal_carry_summary.csv", index=False)
    diff.to_csv(OUTPUTS / "seasonal_carry_nowcast_value.csv", index=False)
    acc.to_csv(OUTPUTS / "seasonal_carry_accuracy.csv", index=False)
    return summ, diff, acc


# ---------------------------------------------------------------------------
# Cost grid: a fixed all-in round-trip cost per trade, in bp of breakeven
# ---------------------------------------------------------------------------

COST_GRID = (0.0, 2.0, 5.0, 10.0, 15.0)


def net_at_cost(trades, variant, horizon, cost):
    """Mean and total net bp per trade when every trade costs `cost` bp round trip
    and the rule trades only when |projected carry| > cost."""
    th = trades[trades["horizon"] == horizon]
    sig = th[f"carry_{variant}"]
    take = sig.abs() > cost
    net = (np.sign(sig) * th["pnl"] - cost)[take]
    monthly = net.groupby(th.loc[take, "target"]).sum().reindex(th["target"].unique(), fill_value=0.0)
    return dict(trades=int(take.sum()), mean_gross_bp=(net + cost).mean(), mean_net_bp=net.mean(),
                total_net_bp=net.sum(), hit_rate=(net > 0).mean(),
                monthly_t_hac=_hac_t(monthly.values, max(horizon - 1, 1)))


def breakeven_cost(trades, variant, horizon, step=0.25, top=40.0):
    """Highest all-in cost at which the strategy still makes money per trade.
    Scans upwards and returns the last cost before mean net P&L turns negative
    (0 if it is negative even at zero cost)."""
    last = 0.0
    for c in np.arange(0.0, top + step, step):
        r = net_at_cost(trades, variant, horizon, c)
        if r["trades"] == 0 or not (r["mean_net_bp"] > 0):
            return last if c > 0 else 0.0
        last = c
    return last


def cost_grid(trades):
    rows, be = [], []
    for v in VARIANTS:
        for h in HORIZONS:
            for c in COST_GRID:
                rows.append(dict(variant=v, horizon_m=h, cost_bp=c, **net_at_cost(trades, v, h, c)))
            be.append(dict(variant=v, horizon_m=h, breakeven_cost_bp=breakeven_cost(trades, v, h)))
    grid, be = pd.DataFrame(rows), pd.DataFrame(be)
    # Gross edge of the nowcast over naive at zero cost (every pair traded on the sign of carry).
    edge = []
    for h in HORIZONS:
        th = trades[trades["horizon"] == h]
        g_now = np.sign(th["carry_nowcast"]) * th["pnl"]
        g_nai = np.sign(th["carry_naive"]) * th["pnl"]
        d = (g_now - g_nai).groupby(th["target"]).sum()
        edge.append(dict(horizon_m=h, pairs=len(th), gross_nowcast_bp=g_now.mean(), gross_naive_bp=g_nai.mean(),
                         gross_oracle_bp=(np.sign(th["carry_oracle"]) * th["pnl"]).mean(),
                         edge_per_pair_bp=(g_now - g_nai).mean(), edge_per_month_bp=d.mean(),
                         edge_t_hac=_hac_t(d.values, max(h - 1, 1)),
                         sign_differs=(np.sign(th["carry_nowcast"]) != np.sign(th["carry_naive"])).mean()))
    edge = pd.DataFrame(edge)
    grid.to_csv(OUTPUTS / "seasonal_carry_cost_grid.csv", index=False)
    be.to_csv(OUTPUTS / "seasonal_carry_breakeven_cost.csv", index=False)
    edge.to_csv(OUTPUTS / "seasonal_carry_gross_edge.csv", index=False)
    return grid, be, edge


if __name__ == "__main__":
    pd.set_option("display.width", 200)
    s, d, a = run()
    print(s.round(2).to_string())
    print(d.round(3).to_string())
    print(a.round(3).to_string())
    trades = pd.read_csv(OUTPUTS / "seasonal_carry_pairs.csv", parse_dates=["target", "entry", "exit"])
    grid, be, edge = cost_grid(trades)
    print(be.to_string())
    print(edge.round(2).to_string())
