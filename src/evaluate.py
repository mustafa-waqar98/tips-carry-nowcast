"""Real-time backtest of the nowcast against Cleveland Fed, a random walk and an AR(1).

For every target month T (2012 onwards, the start of ALFRED component vintages):
  * as_of = the day before T's first CPI release
  * every input is what ALFRED / the indicator series showed on as_of
  * the score is against the first-release print

Metrics: RMSE, share of months where the rounded (0.1) nowcast equals the
rounded print, multi-category Brier score over 0.1 buckets, interval
coverage (calibration), and Diebold-Mariano tests (Harvey-Leybourne-Newbold
small-sample version) on squared errors.
"""
import json
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta
from scipy import stats

from src import nowcast as nc
from src import seasonals
from src import vintages as vt
from src.config import DATA_PROCESSED, OUTPUTS

EVAL_START = "2015-10-01"  # first target with 24 past real-time errors for every model
SKIP = {pd.Timestamp("2025-10-01"), pd.Timestamp("2025-11-01")}  # no October 2025 print
SELECT_WINDOW = 36
SELECT_MIN = 24
SIGMA_WINDOW = 60
SIGMA_MIN = 24
BUCKETS = np.round(np.arange(-1.5, 2.01, 0.1), 1)


def print_round(x):
    """Round a percent change to 0.1 the way BLS prints it (half up)."""
    if pd.isna(x):
        return np.nan
    return float(Decimal(repr(float(x))).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def pct(level, T):
    prev = T - relativedelta(months=1)
    return (level.get(T, np.nan) / level.get(prev, np.nan) - 1) * 100


# ---------------------------------------------------------------------------
# Step 1: run every candidate model for every target month (slow part, cached)
# ---------------------------------------------------------------------------

def run_candidates(start="2013-10-01", end=None, cheat=False, tag=""):
    """cheat=True deliberately uses today's revised SA data instead of the
    vintage live at the time (a look-ahead experiment, never the real result)."""
    vint = vt.load_all_vintages()
    if cheat:
        far = pd.Timestamp("2262-01-01") - pd.Timedelta(days=1)
        vint = {k: (v.assign(realtime_start=pd.Timestamp("1900-01-01"))[v["realtime_end"] > far]
                    if k[1] == "sa" else v) for k, v in vint.items()}
    full_cal = vt.release_calendar()
    cal = full_cal[start:end] if end else full_cal[start:]
    cand_rows, act_rows, w_rows, tgt_rows = [], [], [], []
    for T, R in cal.items():
        if T in SKIP:
            continue
        as_of = R - pd.Timedelta(days=1)
        known, actual = vt.realtime_panel(vint, R, full_cal)
        L, cand = nc.leaf_candidates(known, T, as_of)
        cand["target"] = T
        cand_rows.append(cand)
        act = nc.actual_leaf_mm(actual, T, L)
        for leaf in vt.LEAVES:
            act_rows.append({"target": T, "leaf": leaf, "sa_mm": act["sa"].get(leaf), "nsa_mm": act["nsa"].get(leaf)})
            w_rows.append({"target": T, "leaf": leaf, "w_all": L["w_all"].get(leaf),
                           "w_core": L["w_core"].get(leaf, 0.0)})

        prev = T - relativedelta(months=1)
        k_all_sa = nc.monthly(known[("all", "sa")])
        k_all_nsa = nc.monthly(known[("all", "nsa")])
        k_core_sa = nc.monthly(known[("core", "sa")])
        # Benchmarks, built only from data known on as_of
        rw_head = pct(k_all_sa, prev)
        rw_core = pct(k_core_sa, prev)
        ar_head = ar1_forecast(k_all_sa)
        ar_core = ar1_forecast(k_core_sa)
        sf_head = seasonals.factors(k_all_nsa, k_all_sa)
        tgt_rows.append({
            "target": T, "release": R, "as_of": as_of,
            "head_sa_prev": k_all_sa.get(prev), "head_nsa_prev": k_all_nsa.get(prev),
            "sf_prev": sf_head.get(prev),
            "sf_proj_same": seasonals.project_factor(sf_head, T, "same_month"),
            "sf_proj_drift": seasonals.project_factor(sf_head, T, "drift"),
            "rw_head": rw_head, "rw_core": rw_core, "ar_head": ar_head, "ar_core": ar_core,
            "act_head": pct(nc.monthly(actual[("all", "sa")]), T),
            "act_core": pct(nc.monthly(actual[("core", "sa")]), T),
            "act_head_nsa": pct(nc.monthly(actual[("all", "nsa")]), T),
            "act_nsa_level": nc.monthly(actual[("all", "nsa")]).get(T),
            "act_sf": seasonals.factors(nc.monthly(actual[("all", "nsa")]), nc.monthly(actual[("all", "sa")])).get(T),
        })
        print(T.date(), end=" ", flush=True)
    out = {
        "cand": pd.concat(cand_rows, ignore_index=True),
        "leaf_actual": pd.DataFrame(act_rows),
        "weights": pd.DataFrame(w_rows),
        "targets": pd.DataFrame(tgt_rows),
    }
    for k, v in out.items():
        v.to_parquet(DATA_PROCESSED / f"bt{tag}_{k}.parquet")
    return out


def ar1_forecast(level, n=120):
    """AR(1) on SA m/m percent changes over the last n months, one step ahead."""
    x = (level / level.shift(1) - 1).dropna().iloc[-n:] * 100
    y, xl = x.values[1:], x.values[:-1]
    X = np.column_stack([np.ones(len(xl)), xl])
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    return b[0] + b[1] * x.values[-1]


def load_candidates(tag=""):
    return {k: pd.read_parquet(DATA_PROCESSED / f"bt{tag}_{k}.parquet") for k in ("cand", "leaf_actual", "weights", "targets")}


def lookahead_experiment():
    """Deliberate look-ahead: rerun the backtest on revised SA data and compare.

    In the cheat run the model's inputs are today's (revised) SA history, but
    the score is still against the first print, as in the honest run.
    """
    try:
        bt = load_candidates("_cheat")
    except FileNotFoundError:
        bt = run_candidates(cheat=True, tag="_cheat")
    # Score against the honest first prints (the cheat panel's "actuals" are revised).
    honest_t = load_candidates()["targets"].set_index("target")
    act_cols = ["act_head", "act_core", "act_head_nsa", "act_nsa_level", "act_sf"]
    tg = bt["targets"].set_index("target")
    tg[act_cols] = honest_t.loc[tg.index, act_cols]
    bt["targets"] = tg.reset_index()
    # Leaf-level model selection also has to be scored on first-release components
    bt["leaf_actual"] = load_candidates()["leaf_actual"]
    chosen = select_models(bt)
    t = add_cleveland(aggregate_nowcast(bt, chosen))
    t, summ = score(t)
    honest = pd.read_csv(OUTPUTS / "nowcast_eval_summary.csv")
    m = honest.merge(summ, on=["series", "model"], suffixes=("_honest", "_lookahead"))
    m = m[["series", "model", "rmse_honest", "rmse_lookahead", "rounded_hit_honest", "rounded_hit_lookahead"]]
    m.to_csv(OUTPUTS / "lookahead_experiment.csv", index=False)
    return m


# ---------------------------------------------------------------------------
# Step 2: real-time model selection per leaf and aggregation
# ---------------------------------------------------------------------------

def select_models(bt, default="mean3"):
    """For each target and leaf pick the candidate with the lowest RMSE on the
    previous SELECT_WINDOW targets (all released before this nowcast)."""
    cand = bt["cand"].merge(bt["leaf_actual"], on=["target", "leaf"], suffixes=("", "_act"))
    cand["err2"] = (cand["sa_mm"] - cand["sa_mm_act"]) ** 2
    targets = sorted(cand["target"].unique())
    chosen = []
    for i, T in enumerate(targets):
        past = targets[max(0, i - SELECT_WINDOW):i]
        hist = cand[cand["target"].isin(past)]
        now = cand[cand["target"] == T]
        for leaf, g in now.groupby("leaf"):
            h = hist[hist["leaf"] == leaf].dropna(subset=["err2"])
            stats_ = h.groupby("model")["err2"].agg(["mean", "count"])
            stats_ = stats_[stats_["count"] >= SELECT_MIN]
            avail = g.dropna(subset=["sa_mm"])
            stats_ = stats_[stats_.index.isin(avail["model"])]
            model = stats_["mean"].idxmin() if len(stats_) else default
            if model not in set(avail["model"]):
                model = default
            row = g[g["model"] == model].iloc[0]
            chosen.append({"target": T, "leaf": leaf, "model": model, "sa_mm": row["sa_mm"], "nsa_mm": row["nsa_mm"]})
    return pd.DataFrame(chosen)


def aggregate_nowcast(bt, chosen):
    df = chosen.merge(bt["weights"], on=["target", "leaf"])
    g = df.groupby("target")
    out = pd.DataFrame({
        "nc_head": g.apply(lambda d: (d.w_all * d.sa_mm).sum() / d.w_all.sum() * 100, include_groups=False),
        "nc_core": g.apply(lambda d: (d.w_core * d.sa_mm).sum() / d.w_core.sum() * 100, include_groups=False),
        "nc_head_nsa": g.apply(lambda d: (d.w_all * d.nsa_mm).sum() / d.w_all.sum() * 100, include_groups=False),
    }).reset_index()
    t = bt["targets"].merge(out, on="target", how="left")
    t = select_core(t)
    # NSA level: bottom-up, and top-down through the projected headline factor
    t["nc_nsa_level_bottom_up"] = t["head_nsa_prev"] * (1 + t["nc_head_nsa"] / 100)
    for m in ("same", "drift"):
        t[f"nc_nsa_level_td_{m}"] = (t["head_sa_prev"] * (1 + t["nc_head"] / 100)) * t[f"sf_proj_{m}"]
    # The NSA nowcast used downstream: top-down with the drift-adjusted factor
    # (it beat bottom-up NSA aggregation in the backtest; see DECISIONS.md).
    t["nc_nsa_level"] = t["nc_nsa_level_td_drift"]
    return t


CORE_SELECT_WINDOW = 36


def select_core(t):
    """Final core nowcast: real-time choice among bottom-up, AR(1) and their 50/50 mix.

    Bottom-up core alone lost to a 10-year AR(1) out of sample (RMSE 0.161 vs 0.149),
    mostly because used-vehicle prices cannot be forecast without the Manheim
    index. Each month this rule picks whichever of the three had the lowest
    RMSE over the previous 36 months (24 minimum, bottom-up before that).
    It only uses errors of months already released, so it is out of sample.
    """
    t = t.sort_values("target").reset_index(drop=True)
    t["nc_core_bottom_up"] = t["nc_core"]
    cands = pd.DataFrame({"bottom_up": t["nc_core"], "ar1": t["ar_core"], "mix": 0.5 * t["nc_core"] + 0.5 * t["ar_core"]})
    err2 = cands.sub(t["act_core"], axis=0) ** 2
    roll = err2.shift(1).rolling(CORE_SELECT_WINDOW, min_periods=24).mean()
    pick = roll.apply(lambda r: r.idxmin() if r.notna().all() else "bottom_up", axis=1)
    t["core_choice"] = pick
    t["nc_core"] = [cands.loc[i, pick[i]] for i in cands.index]
    return t


def live_core_choice(t):
    """The core rule's choice for the next (unreleased) month."""
    t = t.sort_values("target")
    cands = pd.DataFrame({"bottom_up": t["nc_core_bottom_up"], "ar1": t["ar_core"],
                          "mix": 0.5 * t["nc_core_bottom_up"] + 0.5 * t["ar_core"]})
    err2 = cands.sub(t["act_core"], axis=0) ** 2
    return err2.iloc[-CORE_SELECT_WINDOW:].mean().idxmin()


def add_cleveland(t):
    from src.data import cleveland
    rt = cleveland.release_table()[["target_month", "final_nowcast_date", "cpi_mom", "core_cpi_mom"]]
    rt = rt.rename(columns={"target_month": "target", "cpi_mom": "cf_head", "core_cpi_mom": "cf_core",
                            "final_nowcast_date": "cf_date"})
    rt["target"] = pd.to_datetime(rt["target"])
    return t.merge(rt, on="target", how="left")


# ---------------------------------------------------------------------------
# Step 3: distributions and scores
# ---------------------------------------------------------------------------

def rolling_sigma(err):
    """Real-time error scale from the previous SIGMA_WINDOW errors (needs SIGMA_MIN).

    Robust: 1.4826 * median absolute error, which equals the standard deviation
    for normal errors but is not blown up by a few 2020-2022 outliers. RMS-based
    sigmas gave bands that were too wide (68% bands covering ~80%). The same
    rule is applied to every model so the Brier comparison is fair.
    """
    e = pd.Series(err)
    s = 1.4826 * e.abs().shift(1).rolling(SIGMA_WINDOW, min_periods=SIGMA_MIN).median()
    return s.values


def bucket_probs(mu, sigma, buckets=BUCKETS):
    """P(printed m/m == b) for each 0.1 bucket, under N(mu, sigma). Tails go to the ends."""
    edges = np.concatenate([[-np.inf], buckets[1:] - 0.05, [np.inf]])
    cdf = stats.norm.cdf((edges - mu) / sigma)
    return np.diff(cdf)


def brier(mu, sigma, actual_print):
    p = bucket_probs(mu, sigma)
    o = (np.abs(BUCKETS - np.clip(actual_print, BUCKETS[0], BUCKETS[-1])) < 1e-9).astype(float)
    return np.sum((p - o) ** 2)


def dm_test(e1, e2, h=1):
    """Diebold-Mariano with HLN correction on squared-error loss. Negative stat = model 1 better."""
    d = np.asarray(e1) ** 2 - np.asarray(e2) ** 2
    d = d[np.isfinite(d)]
    n = len(d)
    dbar = d.mean()
    gamma0 = np.var(d, ddof=0)
    var = gamma0 / n  # h=1: no autocovariance terms
    dm = dbar / np.sqrt(var)
    hln = dm * np.sqrt((n + 1 - 2 * h + h * (h - 1) / n) / n)
    p = 2 * stats.t.sf(abs(hln), df=n - 1)
    return hln, p, n


def score(t, eval_start=EVAL_START):
    """Point and probabilistic metrics for each model, headline and core."""
    t = t.sort_values("target").reset_index(drop=True)
    t["print_head"] = t["act_head"].map(print_round)
    t["print_core"] = t["act_core"].map(print_round)
    models = {"nowcast": "nc", "cleveland": "cf", "random_walk": "rw", "ar1": "ar"}
    for series in ("head", "core"):
        for name, pfx in models.items():
            col = f"{pfx}_{series}"
            err = t[col] - t[f"act_{series}"]
            t[f"err_{col}"] = err
            t[f"sig_{col}"] = rolling_sigma(err.where(t[col].notna()))
    # NSA level sigma (index points)
    t["err_nsa_level"] = t["nc_nsa_level"] - t["act_nsa_level"]
    t["sig_nsa_level"] = rolling_sigma(t["err_nsa_level"])

    ev = t[t["target"] >= eval_start]
    rows = []
    for series in ("head", "core"):
        common = ev.dropna(subset=[f"{p}_{series}" for p in models.values()] + [f"sig_{p}_{series}" for p in models.values()])
        for name, pfx in models.items():
            col = f"{pfx}_{series}"
            e = common[f"err_{col}"]
            briers = [brier(m, s, a) for m, s, a in zip(common[col], common[f"sig_{col}"], common[f"print_{series}"])]
            z = (common[f"print_{series}"] - common[col]) / common[f"sig_{col}"]
            cov68 = np.mean(np.abs(common[f"act_{series}"] - common[col]) <= common[f"sig_{col}"])
            cov90 = np.mean(np.abs(common[f"act_{series}"] - common[col]) <= 1.645 * common[f"sig_{col}"])
            cov50 = np.mean(np.abs(common[f"act_{series}"] - common[col]) <= 0.674 * common[f"sig_{col}"])
            # probability assigned to the bucket that actually printed
            p_hit = np.mean([bucket_probs(m, s)[np.argmin(np.abs(BUCKETS - a))]
                             for m, s, a in zip(common[col], common[f"sig_{col}"], common[f"print_{series}"])])
            dm = dm_test(common["err_nc_" + series], e) if pfx != "nc" else (np.nan, np.nan, len(e))
            rows.append({
                "series": "headline" if series == "head" else "core", "model": name, "n": len(e),
                "rmse": np.sqrt(np.mean(e ** 2)), "mae": np.mean(np.abs(e)), "bias": e.mean(),
                "rounded_hit": np.mean(common[col].map(print_round) == common[f"print_{series}"]),
                "brier": np.mean(briers), "p_printed_bucket": p_hit,
                "cov50": cov50, "cov68": cov68, "cov90": cov90,
                "dm_vs_nowcast": dm[0], "dm_p": dm[1],
            })
    return t, pd.DataFrame(rows)


def regime_table(t):
    """RMSE by regime (stretch goal): pre-COVID, COVID/inflation surge, post-surge."""
    regimes = [("2015-2019", "2015-10-01", "2019-12-31"), ("2020-2022", "2020-01-01", "2022-12-31"),
               ("2023-2026", "2023-01-01", "2026-12-31")]
    rows = []
    for name, a, b in regimes:
        sub = t[(t["target"] >= a) & (t["target"] <= b)]
        for series in ("head", "core"):
            for pfx, label in (("nc", "nowcast"), ("cf", "cleveland"), ("rw", "random_walk"), ("ar", "ar1")):
                e = sub[f"err_{pfx}_{series}"].dropna()
                rows.append({"regime": name, "series": series, "model": label, "n": len(e),
                             "rmse": np.sqrt(np.mean(e ** 2)) if len(e) else np.nan})
    return pd.DataFrame(rows).pivot_table(index=["series", "model"], columns="regime", values="rmse")


def nsa_table(t, eval_start=EVAL_START):
    """How well do we nowcast the NSA index level that TIPS settle on?"""
    ev = t[t["target"] >= eval_start].dropna(subset=["act_nsa_level"])
    rows = []
    for col, label in (("nc_nsa_level_bottom_up", "bottom-up NSA"), ("nc_nsa_level_td_same", "top-down, factor = same month last year"),
                       ("nc_nsa_level_td_drift", "top-down, factor with drift")):
        e = (ev[col] - ev["act_nsa_level"]).dropna()
        rows.append({"method": label, "n": len(e), "rmse_index_pts": np.sqrt(np.mean(e ** 2)),
                     "rmse_pct": np.sqrt(np.mean((e / ev.loc[e.index, "act_nsa_level"] * 100) ** 2))})
    # Seasonal factor projection error alone
    for m in ("same", "drift"):
        e = (ev[f"sf_proj_{m}"] / ev["act_sf"] - 1) * 100
        rows.append({"method": f"seasonal factor projection error ({m}), % of index", "n": e.notna().sum(),
                     "rmse_index_pts": np.nan, "rmse_pct": np.sqrt(np.mean(e.dropna() ** 2))})
    return pd.DataFrame(rows)


def run(refresh=False):
    try:
        if refresh:
            raise FileNotFoundError
        bt = load_candidates()
    except FileNotFoundError:
        bt = run_candidates()
    chosen = select_models(bt)
    t = aggregate_nowcast(bt, chosen)
    t = add_cleveland(t)
    t, summary = score(t)
    chosen.to_csv(OUTPUTS / "nowcast_model_choices.csv", index=False)
    # Full table (with Cleveland Fed values) stays in the git-ignored data folder;
    # the committed copy leaves out third-party nowcast values.
    t.to_csv(DATA_PROCESSED / "nowcast_backtest_full.csv", index=False)
    t[[c for c in t.columns if "cf_" not in c]].to_csv(OUTPUTS / "nowcast_backtest.csv", index=False)
    summary.to_csv(OUTPUTS / "nowcast_eval_summary.csv", index=False)
    regime_table(t).to_csv(OUTPUTS / "nowcast_eval_by_regime.csv")
    nsa_table(t).to_csv(OUTPUTS / "nowcast_eval_nsa.csv", index=False)
    return t, summary


if __name__ == "__main__":
    t, summary = run(refresh=True)
    pd.set_option("display.width", 200)
    print()
    print(summary.round(3).to_string())
