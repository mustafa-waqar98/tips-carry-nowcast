"""Bottom-up CPI nowcast: 12 components -> headline and core, SA and NSA.

How it works for a target month T, nowcast made on date as_of:

1. Weights. CPI is a fixed-basket (Laspeyres) index within each year, so the
   month-over-month change of a parent index is a weighted average of its
   children's changes, with weights = relative importance at T-1:

       parent_mm(T) = sum_j  s_j(T-1) * child_mm_j(T)

   We estimate the shares s_j from the last 48 months of NSA data by
   constrained least squares, letting shares drift with relative prices
   (exactly how BLS rolls relative importance forward between weight updates).
   A parent with unlisted children gets a residual component whose history is
   backed out from the identity, so recombining the leaves always gives back
   the published parent.

2. Components. Each leaf has candidate models: trailing means of its own SA
   change (3, 6, 12 months), an AR(1), and where a free leading indicator
   exists, an indicator regression (EIA gasoline for gasoline, heating oil and
   Henry Hub gas for other energy, jet fuel for airfares, Zillow rents for rent
   and OER). Every month each leaf uses whichever candidate had the lowest
   real-time RMSE over the previous 36 months. Simple models are the default
   and a complex model is used only once it has beaten them in real time.

3. SA and NSA. Models produce either an SA change (core items) or an NSA change
   (gasoline and other energy, whose indicators are NSA prices). The other one
   comes from the projected seasonal factor (see seasonals.py).

4. Aggregate the leaf changes with the step-1 weights into headline and core.
"""
import warnings

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

from src import seasonals, weights
from src.data import fred
from src.vintages import CORE_LEAVES, LEAVES, TREE

HIST_MONTHS = 132

# Empty-month averages (an indicator with no data yet) are expected; they give NaN.
warnings.filterwarnings("ignore", message="Mean of empty slice")
warnings.filterwarnings("ignore", message="invalid value encountered in scalar divide")  # how much leaf history we rebuild each month


def monthly(s):
    s = s.dropna()
    s.index = pd.DatetimeIndex(s.index)
    return s.asfreq("MS")


def mm(s):
    """Month-over-month change as a decimal. NaN where a month is missing."""
    return s / s.shift(1) - 1


# ---------------------------------------------------------------------------
# 1. Weights and leaf histories
# ---------------------------------------------------------------------------

def build_leaves(known, end):
    """Leaf histories and weights from data known at nowcast time.

    known: {(node, 'sa'|'nsa'): Series}. end: last published month (T-1).
    Weights come from weights.py (exact partitions of NSA indexes up to `end`).
    A residual leaf (e.g. other core services) has its history backed out of
    the parent's identity, with weights rolled back in time by relative price:

        w_node(t) = w_node(end) * (node(t)/node(end)) / (all(t)/all(end))

    Returns dict with nsa, sa (leaf index levels), w_all, w_core.
    """
    start = end - relativedelta(months=HIST_MONTHS)
    lv = {k: monthly(s)[start:end] for k, s in known.items()}
    wn, _ = weights.node_weights(end)
    leaf_w = weights.leaf_weights(end) / 100

    # Time-varying node weights (in all items), from NSA relative prices.
    all_n = lv[("all", "nsa")]

    def w_path(node):
        s = lv[(node, "nsa")]
        return wn[node] * (s / s[end]) / (all_n / all_n[end])

    levels = {"nsa": {}, "sa": {}}
    for parent, (kids, resid) in TREE.items():
        if resid is None:
            continue
        wp = w_path(parent)
        wk = {k: w_path(k) for k in kids}
        w_res = wp - sum(wk.values())
        for kind in ("nsa", "sa"):
            p_mm = mm(lv[(parent, kind)])
            contrib = sum(wk[k].shift(1) * mm(lv[(k, kind)]) for k in kids)
            r_mm = (wp.shift(1) * p_mm - contrib) / w_res.shift(1)
            idx = (1 + r_mm.fillna(0)).cumprod() * 100
            idx[r_mm.isna()] = np.nan
            idx.iloc[0] = 100.0
            levels[kind][resid] = idx
    for leaf in LEAVES:
        for kind in ("nsa", "sa"):
            if leaf not in levels[kind]:
                levels[kind][leaf] = lv[(leaf, kind)]

    w_all = leaf_w[LEAVES]
    w_core = leaf_w[CORE_LEAVES] / leaf_w[CORE_LEAVES].sum()
    return {"nsa": pd.DataFrame(levels["nsa"]), "sa": pd.DataFrame(levels["sa"]),
            "w_all": w_all, "w_core": w_core, "node_w": wn}


# ---------------------------------------------------------------------------
# 2. Leading indicators (all as known on as_of)
# ---------------------------------------------------------------------------

INDICATORS = {
    "gas": "GASREGW",        # EIA weekly US regular gasoline, $/gal (Monday survey)
    "heating_oil": "DHOILNYH",  # NY Harbor No.2 heating oil spot, daily
    "natgas": "DHHNGSP",     # Henry Hub spot, daily
    "jet": "DJFUELUSGULF",   # Gulf Coast jet fuel spot, daily
}

_indicator_cache = {}


def indicator(name):
    if name not in _indicator_cache:
        _indicator_cache[name] = fred.get_series(INDICATORS[name]).dropna()
    return _indicator_cache[name]


def month_avg(series, month, as_of):
    """Average of an indicator over `month`, using only data dated <= as_of.

    If the month is not over yet, the dates still to come are filled with the
    last observed price (a random walk, the standard assumption for gasoline).
    Weekly series are filled on their usual weekday, daily series on weekdays.
    """
    month = pd.Timestamp(month)
    as_of = pd.Timestamp(as_of)
    month_end = month + relativedelta(months=1) - pd.Timedelta(days=1)
    s = series[(series.index >= month) & (series.index <= month_end)]
    s = s[s.index <= as_of]
    if as_of >= month_end:
        return s.mean() if len(s) else np.nan
    hist = series[series.index <= as_of]
    if hist.empty:
        return np.nan
    last = hist.iloc[-1]
    weekly = (hist.index[-1] - hist.index[-2]).days >= 6 if len(hist) > 1 else False
    future = pd.date_range(max(as_of + pd.Timedelta(days=1), month), month_end, freq="D")
    if weekly:
        future = future[future.weekday == hist.index[-1].weekday()]
    else:
        future = future[future.weekday < 5]
    vals = list(s.values) + [last] * len(future)
    return float(np.mean(vals)) if vals else np.nan


def indicator_dlog(name, month, as_of):
    """log change in the monthly average of an indicator, month vs month-1."""
    s = indicator(name)
    a = month_avg(s, month, as_of)
    b = month_avg(s, month - relativedelta(months=1), as_of)
    return np.log(a / b) if a > 0 and b > 0 else np.nan


_zori = None


def zori_yoy(month, as_of):
    """Zillow observed rent index y/y growth for `month`, if public by as_of.

    Zillow publishes month M around the 16th of M+1. Zillow does not keep
    vintages, so history may have been revised since; we only ever use it with
    a lag of 6+ months, where revisions are small.
    """
    global _zori
    if _zori is None:
        from src.data import rents
        _zori = monthly(rents.zillow_zori(sa=False))
    month = pd.Timestamp(month)
    if month + relativedelta(months=1, days=16) > pd.Timestamp(as_of):
        return np.nan
    if month not in _zori.index or month - relativedelta(months=12) not in _zori.index:
        return np.nan
    return _zori[month] / _zori[month - relativedelta(months=12)] - 1


# ---------------------------------------------------------------------------
# 3. Component models. Each returns (kind, predicted m/m) for month T.
# ---------------------------------------------------------------------------

def _ols(y, X):
    X = np.column_stack([np.ones(len(y)), X])
    ok = np.all(np.isfinite(X), axis=1) & np.isfinite(y)
    if ok.sum() < 24:
        return None
    beta, *_ = np.linalg.lstsq(X[ok], y[ok], rcond=None)
    return beta


def model_mean(k):
    def f(ctx, leaf):
        h = ctx["sa_mm"][leaf].dropna()
        return "sa", h.iloc[-k:].mean()
    f.__name__ = f"mean{k}"
    return f


def model_ar(n):
    """AR(1) on the last n months of the leaf's SA change."""
    def f(ctx, leaf):
        h = ctx["sa_mm"][leaf].dropna().iloc[-n:]
        beta = _ols(h.values[1:], h.values[:-1])
        if beta is None:
            return "sa", np.nan
        return "sa", beta[0] + beta[1] * h.values[-1]
    f.__name__ = "model_ar1" if n == 60 else f"model_ar1_{n}"
    return f


model_ar1 = model_ar(60)


def _indicator_regression(ctx, leaf, kind, features, window=96):
    """Regress the leaf's m/m (kind 'sa' or 'nsa') on indicator features.

    features: function(month, as_of) -> list of floats. History uses the same
    as_of, so every regressor value was observable at nowcast time.
    """
    y_hist = ctx[f"{kind}_mm"][leaf].dropna().iloc[-window:]
    X = np.array([features(m, ctx["as_of"]) for m in y_hist.index], dtype=float)
    beta = _ols(y_hist.values, X)
    if beta is None:
        return kind, np.nan
    x_now = np.array(features(ctx["T"], ctx["as_of"]), dtype=float)
    if not np.all(np.isfinite(x_now)):
        return kind, np.nan
    return kind, beta[0] + beta[1:] @ x_now


def model_gas(ctx, leaf):
    return _indicator_regression(ctx, leaf, "nsa", lambda m, a: [indicator_dlog("gas", m, a)])


def model_energy(ctx, leaf):
    return _indicator_regression(ctx, leaf, "nsa", lambda m, a: [
        indicator_dlog("heating_oil", m, a), indicator_dlog("natgas", m, a),
        indicator_dlog("natgas", m - relativedelta(months=1), a)])


def model_jet(ctx, leaf):
    return _indicator_regression(ctx, leaf, "sa", lambda m, a: [
        indicator_dlog("jet", m, a), indicator_dlog("jet", m - relativedelta(months=1), a)])


_aptlist = None


def market_rent_yoy(source, month, as_of):
    """Year-over-year growth of a market rent index for `month`, if public by as_of.

    zillow:   ZORI, month M published around the 16th of M+1 (since 2015)
    aptlist:  Apartment List national rent, month M published around the 1st of M+1 (since 2017)
    Neither keeps vintages, so history may have been revised a little since.
    """
    global _zori, _aptlist
    month = pd.Timestamp(month)
    if source == "zillow":
        if _zori is None:
            from src.data import rents
            _zori = monthly(rents.zillow_zori(sa=False))
        s, lag_days = _zori, 16
    else:
        if _aptlist is None:
            from src.data import rents
            _aptlist = monthly(rents.apartment_list())
        s, lag_days = _aptlist, 1
    if month + relativedelta(months=1, days=lag_days) > pd.Timestamp(as_of):
        return np.nan
    prev = month - relativedelta(months=12)
    if month not in s.index or prev not in s.index:
        return np.nan
    return s[month] / s[prev] - 1


def model_rent_market(source, lag, own_k=6):
    """Rent/OER SA m/m on its own trailing mean plus market rent y/y `lag` months back.

    Why a lag: BLS prices each rental unit only every 6 months (six panels) and
    CPI rent is an average over the whole stock of existing leases, so new-lease
    market rents (Zillow, Apartment List) lead CPI rent by roughly 6-12 months.
    """
    def f(ctx, leaf):
        sa_mm = ctx["sa_mm"][leaf]

        def feats(m, a):
            own = sa_mm[:m - relativedelta(months=1)].dropna().iloc[-own_k:].mean()
            return [own, market_rent_yoy(source, m - relativedelta(months=lag), a)]
        return _indicator_regression(ctx, leaf, "sa", feats, window=72)
    f.__name__ = f"model_rent_{source}_lag{lag}"
    return f


def model_rent_zillow(ctx, leaf):
    return model_rent_market("zillow", 9, own_k=3)(ctx, leaf)


# PPI leaders. Same-month PPI is usually released the day AFTER CPI (checked
# for 2024-2026 in outputs/ppi_cpi_release_timing.csv), so these models use the
# previous month's PPI change, read from the ALFRED vintage live on as_of.
PPI = {
    "physician": "WPS511101",       # PPI physician care, SA
    "hospital_in": "WPS512101",     # PPI hospital inpatient care, SA
    "airline": "WPS3022",           # PPI airline passenger services, SA
    "auto_ins": "PCU9241269241261", # PPI private passenger auto insurance premiums, NSA
    "motor_veh": "WPS141101",       # PPI passenger cars, SA
}
_ppi_vint = {}
_ppi_snap = {}


def ppi_mm(name, month, as_of):
    """PPI m/m change for `month` as known on as_of (NaN if not yet published)."""
    key = (name, pd.Timestamp(as_of))
    if key not in _ppi_snap:
        if name not in _ppi_vint:
            _ppi_vint[name] = fred.get_all_vintages(PPI[name])
        _ppi_snap[key] = monthly(fred.as_of(_ppi_vint[name], as_of))
    s = _ppi_snap[key]
    month = pd.Timestamp(month)
    prev = month - relativedelta(months=1)
    if month in s.index and prev in s.index:
        return s[month] / s[prev] - 1
    return np.nan


def model_ppi(names, own_k=6):
    """Leaf SA m/m on its own trailing mean plus last month's PPI changes."""
    def f(ctx, leaf):
        sa_mm = ctx["sa_mm"][leaf]

        def feats(m, a):
            own = sa_mm[:m - relativedelta(months=1)].dropna().iloc[-own_k:].mean()
            return [own] + [ppi_mm(n, m - relativedelta(months=1), a) for n in names]
        return _indicator_regression(ctx, leaf, "sa", feats, window=72)
    f.__name__ = "model_ppi_" + "_".join(names)
    return f


CANDIDATES = {leaf: [model_mean(3), model_mean(6), model_mean(12), model_mean(24), model_ar1, model_ar(120)]
              for leaf in LEAVES}
CANDIDATES["gasoline"] = [model_gas, model_mean(3), model_ar1]
CANDIDATES["other_energy"] = CANDIDATES["other_energy"] + [model_energy]
CANDIDATES["airfares"] = CANDIDATES["airfares"] + [model_jet]
RENT_MODELS = [model_rent_market(src, lag) for src in ("zillow", "aptlist") for lag in (6, 9, 12)]
CANDIDATES["rent"] = CANDIDATES["rent"] + RENT_MODELS
CANDIDATES["oer"] = CANDIDATES["oer"] + RENT_MODELS
CANDIDATES["medical_services"] = CANDIDATES["medical_services"] + [model_ppi(["physician", "hospital_in"])]
CANDIDATES["airfares"] = CANDIDATES["airfares"] + [model_ppi(["airline"])]
CANDIDATES["transport_ex_airfares"] = CANDIDATES["transport_ex_airfares"] + [model_ppi(["auto_ins"])]
CANDIDATES["new_vehicles"] = CANDIDATES["new_vehicles"] + [model_ppi(["motor_veh"])]


# ---------------------------------------------------------------------------
# 4. One nowcast
# ---------------------------------------------------------------------------

def leaf_candidates(known, T, as_of, sf_method="same_month"):
    """All candidate predictions for every leaf for month T.

    Returns (leaves dict from build_leaves, DataFrame rows=leaf x model with
    columns sa_mm, nsa_mm).
    """
    T = pd.Timestamp(T)
    end = T - relativedelta(months=1)
    L = build_leaves(known, end)
    ctx = {
        "T": T,
        "as_of": as_of,
        "sa_mm": mm(L["sa"]),
        "nsa_mm": mm(L["nsa"]),
    }
    rows = []
    for leaf in LEAVES:
        sf = seasonals.factors(L["nsa"][leaf], L["sa"][leaf])
        sf_prev = sf.get(end, np.nan)
        sf_T = seasonals.project_factor(sf, T, sf_method)
        for model in CANDIDATES[leaf]:
            try:
                kind, val = model(ctx, leaf)
            except Exception:
                kind, val = "sa", np.nan
            if kind == "sa":
                sa_v, nsa_v = val, seasonals.sa_to_nsa_mm(val, sf_prev, sf_T)
            else:
                nsa_v, sa_v = val, seasonals.nsa_to_sa_mm(val, sf_prev, sf_T)
            rows.append({"leaf": leaf, "model": model.__name__, "sa_mm": sa_v, "nsa_mm": nsa_v})
    return L, pd.DataFrame(rows)


def aggregate(leaf_pred, w_all, w_core):
    """Weighted sum of leaf changes. leaf_pred: Series indexed by leaf."""
    head = (w_all * leaf_pred.reindex(w_all.index)).sum() / w_all.sum()
    core = (w_core * leaf_pred.reindex(w_core.index)).sum() / w_core.sum()
    return head, core


def actual_leaf_mm(actual, T, L_known):
    """First-release leaf m/m for month T, using the weights known at T-1."""
    T = pd.Timestamp(T)
    end = T - relativedelta(months=1)
    wn = L_known["node_w"]
    out = {}
    for kind in ("sa", "nsa"):
        lv = {node: monthly(s) for (node, k), s in actual.items() if k == kind}
        ch = {n: lv[n].get(T, np.nan) / lv[n].get(end, np.nan) - 1 for n in lv}
        vals = {leaf: ch[leaf] for leaf in LEAVES if leaf in ch}
        for parent, (kids, resid) in TREE.items():
            if resid is None:
                continue
            w_res = wn[parent] - sum(wn[k] for k in kids)
            vals[resid] = (wn[parent] * ch[parent] - sum(wn[k] * ch[k] for k in kids)) / w_res
        out[kind] = pd.Series(vals)
    return out


# ---------------------------------------------------------------------------
# 5. The live nowcast (what the dashboard and desk note use)
# ---------------------------------------------------------------------------

def choose_live_models(bt, window=36, min_obs=24, default="mean3"):
    """Same selection rule as the backtest, applied after the last released month."""
    cand = bt["cand"].merge(bt["leaf_actual"], on=["target", "leaf"], suffixes=("", "_act"))
    cand["err2"] = (cand["sa_mm"] - cand["sa_mm_act"]) ** 2
    last = sorted(cand["target"].unique())[-window:]
    h = cand[cand["target"].isin(last)].dropna(subset=["err2"])
    stats_ = h.groupby(["leaf", "model"])["err2"].agg(["mean", "count"])
    stats_ = stats_[stats_["count"] >= min_obs].reset_index()
    return {leaf: (g.loc[g["mean"].idxmin(), "model"] if len(g) else default)
            for leaf, g in stats_.groupby("leaf")}


def nowcast_live(as_of=None, horizon_extra=1):
    """Nowcast the next unreleased month (and a forecast for the month after).

    Returns a dict with the target month, leaf table, SA headline/core m/m,
    the NSA index level, error scales and bucket probabilities.
    """
    from src import evaluate as ev
    from src import vintages as vt

    as_of = pd.Timestamp(as_of) if as_of is not None else pd.Timestamp.today().normalize()
    vint = vt.load_all_vintages()
    known = {k: vt.snapshot(v, as_of) for k, v in vint.items()}
    last = monthly(known[("all", "nsa")]).index.max()
    T = last + relativedelta(months=1)
    L, cand = leaf_candidates(known, T, as_of, sf_method="drift")
    bt = ev.load_candidates()
    choice = choose_live_models(bt)
    sel = pd.DataFrame([cand[(cand.leaf == leaf) & (cand.model == choice.get(leaf, "mean3"))].iloc[0]
                        for leaf in LEAVES]).set_index("leaf")
    sel["w_all"] = L["w_all"] * 100
    sel["contrib_head_bp"] = sel["sa_mm"] * L["w_all"] * 1e4
    head, core_bu = aggregate(sel["sa_mm"], L["w_all"], L["w_core"])
    # Core: same real-time rule as the backtest (bottom-up, AR(1) or 50/50 mix)
    t_bt = pd.read_csv(ev.DATA_PROCESSED / "nowcast_backtest_full.csv", parse_dates=["target"])
    core_ar = ev.ar1_forecast(monthly(known[("core", "sa")])) / 100
    core_rule = ev.live_core_choice(t_bt)
    core = {"bottom_up": core_bu, "ar1": core_ar, "mix": 0.5 * core_bu + 0.5 * core_ar}[core_rule]

    # Error distributions from the backtest's last SIGMA_WINDOW real-time errors
    # (same method as evaluate.py; surprise = actual - nowcast)
    t = pd.read_csv(ev.DATA_PROCESSED / "nowcast_backtest_full.csv", parse_dates=["target"])
    sig, dist = {}, {}
    for col, err in (("head", t["err_nc_head"]), ("core", t["err_nc_core"]), ("nsa", t["err_nsa_level"])):
        e = err.dropna().iloc[-ev.SIGMA_WINDOW:]
        sig[col] = 1.4826 * e.abs().median()
        dist[col] = ev.ErrorDist(-e)

    sa_all = monthly(known[("all", "sa")])
    nsa_all = monthly(known[("all", "nsa")])
    sf = seasonals.factors(nsa_all, sa_all)
    sf_T = seasonals.project_factor(sf, T, "drift")
    sa_T = sa_all[last] * (1 + head)
    nsa_T = sa_T * sf_T

    # Month after: same leaf models (trailing means are flat), gasoline at the
    # latest weekly price held flat for the whole month.
    T2 = T + relativedelta(months=1)
    gas = indicator("gas")
    gas_T_avg = month_avg(gas, T, as_of)
    gas_last = gas[gas.index <= as_of].iloc[-1]
    gas_row = cand[(cand.leaf == "gasoline") & (cand.model == "model_gas")]
    leaf2 = sel["sa_mm"].copy()
    if len(gas_row):
        # re-use the gasoline regression slope by finite difference on the log change
        y_hist = mm(L["nsa"]["gasoline"]).dropna().iloc[-96:]
        X = np.array([indicator_dlog("gas", m, as_of) for m in y_hist.index])
        beta = _ols(y_hist.values, X)
        nsa_gas2 = beta[0] + beta[1] * np.log(gas_last / gas_T_avg)
        sf_g = seasonals.factors(L["nsa"]["gasoline"], L["sa"]["gasoline"])
        sf_g_T = seasonals.project_factor(sf_g, T, "drift")
        sf_g_T2 = seasonals.project_factor(pd.concat([sf_g, pd.Series({T: sf_g_T})]), T2, "drift")
        leaf2["gasoline"] = seasonals.nsa_to_sa_mm(nsa_gas2, sf_g_T, sf_g_T2)
    head2, _ = aggregate(leaf2, L["w_all"], L["w_core"])
    core2 = core  # trailing-mean/AR core: the two-step forecast is the same
    sf_ext = pd.concat([sf, pd.Series({T: sf_T})])
    sf_T2 = seasonals.project_factor(sf_ext, T2, "drift")
    sa_T2 = sa_T * (1 + head2)
    nsa_T2 = sa_T2 * sf_T2

    from scipy import stats as st
    out = {
        "as_of": as_of, "target": T, "last_released": last, "models": choice,
        "leaves": sel, "head_sa_mm": head * 100, "core_sa_mm": core * 100,
        "core_rule": core_rule, "core_bottom_up": core_bu * 100, "core_ar1": core_ar * 100,
        "sigma_head": sig["head"], "sigma_core": sig["core"], "sigma_nsa_level": sig["nsa"],
        "nsa_prev": nsa_all[last], "sa_prev": sa_all[last], "sf_T": sf_T, "nsa_level": nsa_T,
        "nsa_mm": (nsa_T / nsa_all[last] - 1) * 100,
        "head_probs": pd.Series(ev.bucket_probs(head * 100, dist["head"]), index=ev.BUCKETS),
        "core_probs": pd.Series(ev.bucket_probs(core * 100, dist["core"]), index=ev.BUCKETS),
        "target2": T2, "head2_sa_mm": head2 * 100, "core2_sa_mm": core2 * 100,
        "sf_T2": sf_T2, "nsa_level2": nsa_T2, "nsa2_mm": (nsa_T2 / nsa_T - 1) * 100,
        # Two-step error grows: one-step error on each month, compounding into the level.
        "sigma_nsa_level2": np.sqrt(sig["nsa"] ** 2 + (sig["head"] / 100 * nsa_T) ** 2),
        "sa_hist": sa_all, "nsa_hist": nsa_all, "sf_hist": sf,
    }
    qs = [5, 25, 50, 75, 95]
    out["band_method"] = ev.BAND_METHOD
    out["nsa_level_quantiles"] = pd.Series(nsa_T + dist["nsa"].ppf(np.array(qs) / 100), index=qs)
    # Month after: this month's NSA level error plus next month's headline error
    # carried into the level, drawn independently from the two fitted distributions.
    rng = np.random.default_rng(0)
    draws = nsa_T2 + dist["nsa"].sample(200_000, rng) + dist["head"].sample(200_000, rng) / 100 * nsa_T
    out["nsa_level2_quantiles"] = pd.Series(np.percentile(draws, qs), index=qs)
    return out
