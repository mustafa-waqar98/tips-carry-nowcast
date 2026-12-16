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
import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

from src import seasonals, weights
from src.data import fred
from src.vintages import CORE_LEAVES, LEAVES, TREE

HIST_MONTHS = 132  # how much leaf history we rebuild each month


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
    """Average of observations dated in `month` and on or before as_of."""
    month = pd.Timestamp(month)
    s = series[(series.index >= month) & (series.index < month + relativedelta(months=1))]
    s = s[s.index <= pd.Timestamp(as_of)]
    return s.mean() if len(s) else np.nan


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


def model_rent_zillow(ctx, leaf):
    sa_mm = ctx["sa_mm"][leaf]

    def feats(m, a):
        own = sa_mm[:m - relativedelta(months=1)].dropna().iloc[-3:].mean()
        return [own, zori_yoy(m - relativedelta(months=9), a)]
    return _indicator_regression(ctx, leaf, "sa", feats, window=72)


CANDIDATES = {leaf: [model_mean(3), model_mean(6), model_mean(12), model_mean(24), model_ar1, model_ar(120)]
              for leaf in LEAVES}
CANDIDATES["gasoline"] = [model_gas, model_mean(3), model_ar1]
CANDIDATES["other_energy"] = CANDIDATES["other_energy"] + [model_energy]
CANDIDATES["airfares"] = CANDIDATES["airfares"] + [model_jet]
CANDIDATES["rent"] = CANDIDATES["rent"] + [model_rent_zillow]
CANDIDATES["oer"] = CANDIDATES["oer"] + [model_rent_zillow]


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
