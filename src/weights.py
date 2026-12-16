"""CPI relative importance weights, recovered from published index levels.

Why this exists: the BLS relative importance tables live on bls.gov, which
refuses automated downloads. But the weights are implied by the indexes
themselves. Within each year CPI is a fixed-basket (Laspeyres) index, so

    parent_mm(t) = sum_j  s_j(t-1) * child_mm_j(t)            (exact)

where s_j(t-1) is child j's share of the parent at t-1, and shares drift with
relative prices:  s_j(t) = theta_j * (C_j(t)/C_j(b)) / (P(t)/P(b)).

When the listed children make up the WHOLE parent (an exact partition) the
only noise in this identity is index rounding (3 decimals), so the shares are
pinned down very precisely by least squares, even for smooth series such as
rent and OER. The window is the last 48 months. A 13-month window (one BLS
weight period) aggregated slightly more tightly but gave implausibly jumpy
weights; backtest accuracy was the same either way (see DECISIONS.md). We therefore walk down a tree of exact partitions that FRED
publishes in NSA form:

    All items   = food&bev + housing + apparel + transportation + medical
                  + recreation + education&communication + other goods&services
    Food&bev    = food + alcoholic beverages
    Housing     = shelter + fuels&utilities + furnishings&operations
    Shelter     = rent + OER + lodging away from home + tenants' insurance
    Medical     = medical commodities + medical services
    Transport   = private transportation + public transportation
    Private tr. = new&used vehicles + motor fuel + parts + maintenance + [insurance, fees]
    New&used    = new vehicles + used vehicles + [leased cars, rental]
    Motor fuel  = gasoline + [other motor fuel]
    Public tr.  = airline fares + [other public transport]
    All items   = food + energy + core
    Core        = core goods + core services

Brackets are small residuals (an intercept absorbs their average change).

Transportation services weight uses the BLS definition: transportation =
transportation commodities (new vehicles, used vehicles, motor fuel, parts and
equipment) + transportation services.

NSA CPI is not revised (only seasonal factors are), so using today's vintage
of NSA data, cut off at the nowcast's last known month, has no look-ahead.
"""
import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta
from scipy.optimize import lsq_linear

from src.data import fred

NSA = {
    "all": "CPIAUCNS", "food": "CPIUFDNS", "energy": "CPIENGNS", "core": "CPILFENS",
    "fab": "CPIFABNS", "housing": "CPIHOSNS", "apparel": "CPIAPPNS", "transport": "CPITRNNS",
    "medical": "CPIMEDNS", "recreation": "CPIRECNS", "educ_comm": "CPIEDUNS", "other_gs": "CPIOGSNS",
    "alcohol": "CUUR0000SAF116", "shelter": "CUUR0000SAH1", "fuels_util": "CUUR0000SAH2",
    "furnishings": "CUUR0000SAH3", "rent": "CUUR0000SEHA", "oer": "CUUR0000SEHC",
    "lodging": "CUUR0000SEHB", "tenant_ins": "CUUR0000SEHD", "med_goods": "CUUR0000SAM1",
    "medical_services": "CUUR0000SAM2", "private_tr": "CUUR0000SAT1", "public_tr": "CUUR0000SETG",
    "new_used": "CUUR0000SETA", "motor_fuel": "CUUR0000SETB", "parts": "CUUR0000SETC",
    "maintenance": "CUUR0000SETD", "new_vehicles": "CUUR0000SETA01", "used_vehicles": "CUUR0000SETA02",
    "gasoline": "CUUR0000SETB01", "airfares": "CUUR0000SETG01", "core_goods": "CUUR0000SACL1E",
    "core_services": "CUUR0000SASLE", "transport_services": "CUUR0000SAS4",
}

# parent: (children, has_small_residual)
PARTITIONS = {
    "all": (["fab", "housing", "apparel", "transport", "medical", "recreation", "educ_comm", "other_gs"], False),
    "fab": (["food", "alcohol"], False),
    "housing": (["shelter", "fuels_util", "furnishings"], False),
    "shelter": (["rent", "oer", "lodging", "tenant_ins"], False),
    "medical": (["med_goods", "medical_services"], False),
    "transport": (["private_tr", "public_tr"], False),
    "private_tr": (["new_used", "motor_fuel", "parts", "maintenance"], True),
    "new_used": (["new_vehicles", "used_vehicles"], True),
    "motor_fuel": (["gasoline"], True),
    "public_tr": (["airfares"], True),
}
WINDOW_EXACT = 48
WINDOW_RESID = 48
TOP3 = ["food", "energy", "core"]
CORE2 = ["core_goods", "core_services"]

_levels = None


def nsa_levels():
    global _levels
    if _levels is None:
        _levels = pd.DataFrame({k: fred.get_series(v) for k, v in NSA.items()}).asfreq("MS")
    return _levels


def fit_partition(lv, parent, children, has_residual, end, window=13):
    """Shares of each child in parent at month `end` (dict), plus fit RMSE."""
    months = pd.date_range(end - relativedelta(months=window), end, freq="MS")
    P = lv[parent].reindex(months)
    C = lv[children].reindex(months)
    # Base month for relative prices: first month with every index present
    # (October 2025 was never published, so it cannot be a base).
    full = P.notna() & C.notna().all(axis=1)
    b = full[full].index[0]
    rel = C.div(C.loc[b]).div(P / P[b], axis=0)
    X = (rel.shift(1) * (C / C.shift(1) - 1)).iloc[1:]
    y = (P / P.shift(1) - 1).iloc[1:]
    ok = X.notna().all(axis=1) & y.notna()
    X, y = X[ok].values, y[ok].values
    k = X.shape[1]
    if has_residual:
        X = np.column_stack([X, np.ones(len(y))])
        res = lsq_linear(X, y, bounds=([0] * k + [-0.01], [1] * k + [0.01]))
    else:
        res = lsq_linear(X, y, bounds=([0] * k, [1] * k))
    theta = res.x[:k]
    fit_rmse = np.sqrt(np.mean((X @ res.x - y) ** 2))
    shares = dict(zip(children, theta * rel.loc[end].values))
    if not has_residual:
        tot = sum(shares.values())
        shares = {c: v / tot for c, v in shares.items()}
    return shares, fit_rmse


def node_weights(end):
    """Weight of every tree node in all items at month `end` (fractions summing to 1).

    Uses only NSA data up to and including `end`.
    """
    lv = nsa_levels()[:end]
    w = {"all": 1.0}
    diag = {}
    # Walk the exact partitions top-down (dict order is top-down).
    for parent, (kids, resid) in PARTITIONS.items():
        # Exact partitions are pinned down by 13 months; partitions with a
        # residual are noisier and need a longer window (48 months).
        sh, rmse = fit_partition(lv, parent, kids, resid, end, window=WINDOW_RESID if resid else WINDOW_EXACT)
        diag[parent] = rmse
        for c, s in sh.items():
            w[c] = w[parent] * s
    for group, kids in (("all", TOP3), ("core", CORE2)):
        sh, rmse = fit_partition(lv, group, kids, False, end, window=WINDOW_EXACT)
        diag[group + "_split"] = rmse
        for c, s in sh.items():
            w[c] = w[group] * s
    # Transportation services by the BLS definition (see docstring).
    w["transport_services"] = w["transport"] - w["new_vehicles"] - w["used_vehicles"] - w["motor_fuel"] - w["parts"]
    return pd.Series(w), pd.Series(diag)


LEAF_FORMULAS = {
    "gasoline": lambda w: w["gasoline"],
    "other_energy": lambda w: w["energy"] - w["gasoline"],
    "food": lambda w: w["food"],
    "rent": lambda w: w["rent"],
    "oer": lambda w: w["oer"],
    "new_vehicles": lambda w: w["new_vehicles"],
    "used_vehicles": lambda w: w["used_vehicles"],
    "airfares": lambda w: w["airfares"],
    "transport_ex_airfares": lambda w: w["transport_services"] - w["airfares"],
    "medical_services": lambda w: w["medical_services"],
    "other_core_goods": lambda w: w["core_goods"] - w["new_vehicles"] - w["used_vehicles"],
    "other_core_services": lambda w: (w["core_services"] - w["rent"] - w["oer"]
                                      - w["medical_services"] - w["transport_services"]),
}


def leaf_weights(end):
    """Relative importance (percent of all items) of the 12 nowcast leaves at `end`."""
    w, _ = node_weights(end)
    return pd.Series({k: f(w) for k, f in LEAF_FORMULAS.items()}) * 100
