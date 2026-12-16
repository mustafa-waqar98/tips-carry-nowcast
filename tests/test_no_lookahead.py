"""Look-ahead tests for the real-time backtest.

The key test is a perturbation test: take one historical nowcast, then
multiply every piece of data that was published AFTER the nowcast date by 10
(CPI vintages, gasoline/jet/heating oil/natural gas prices, PPI vintages,
Zillow rents) and recompute. If the nowcast changes at all, it was peeking.

These tests need the cached FRED data (run run_all.py once); they skip otherwise.
"""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.config import DATA_RAW


def _have_cache():
    return (DATA_RAW / "fred" / "CPIAUCSL__vintages.parquet").exists()


pytestmark = pytest.mark.skipif(not _have_cache(), reason="FRED cache not built")


@pytest.fixture(scope="module")
def setup():
    from src import vintages as vt
    vint = vt.load_all_vintages()
    cal = vt.release_calendar()
    return vt, vint, cal


def test_known_panel_excludes_target_and_later(setup):
    vt, vint, cal = setup
    T = pd.Timestamp("2024-06-01")
    known, actual = vt.realtime_panel(vint, cal[T], cal)
    for (node, kind), s in known.items():
        assert s.dropna().index.max() <= T - pd.DateOffset(months=1), (node, kind)
    assert actual[("all", "nsa")].index.max() == T


def test_sa_known_values_are_the_vintage_live_on_as_of(setup):
    vt, vint, cal = setup
    # May 2023 SA headline as known before the Jan-2024 release must differ from
    # today's value (seasonal factors were revised in Feb 2024): proves we are
    # not using revised data.
    T = pd.Timestamp("2024-01-01")
    known, _ = vt.realtime_panel(vint, cal[T], cal)
    from src.data import fred
    latest = fred.get_series("CPIAUCSL", max_age_hours=1e9)
    m = pd.Timestamp("2023-05-01")
    assert known[("all", "sa")][m] != latest[m]


def test_vintage_end_date_is_inclusive():
    from src.data import fred
    v = pd.DataFrame({"date": pd.to_datetime(["2015-01-01", "2015-01-01"]),
                      "realtime_start": pd.to_datetime(["2015-02-26", "2016-02-19"]),
                      "realtime_end": pd.to_datetime(["2016-02-18", "2262-01-01"]),
                      "value": [1.0, 2.0]})
    assert fred.as_of(v, "2016-02-18").iloc[0] == 1.0   # last day of the old vintage
    assert fred.as_of(v, "2016-02-19").iloc[0] == 2.0   # first day of the new one
    assert fred.as_of(v, "2015-02-25").empty


@pytest.mark.parametrize("year", [2016, 2017, 2018, 2025, 2026])
def test_january_targets_have_full_sa_history(setup, year):
    """In 2016, 2018, 2025 and 2026 BLS revised seasonal factors on the January
    release day itself. The SA history known the day before must still be
    complete, and must be the pre-revision vintage."""
    vt, vint, cal = setup
    from src import seasonals
    T = pd.Timestamp(f"{year}-01-01")
    known, _ = vt.realtime_panel(vint, cal[T], cal)
    sa = known[("all", "sa")][T - pd.DateOffset(months=60):].drop(pd.Timestamp("2025-10-01"), errors="ignore")
    assert sa.notna().all()  # October 2025 was never published
    sf = seasonals.factors(known[("all", "nsa")], known[("all", "sa")])
    assert np.isfinite(seasonals.project_factor(sf, T, "drift"))


def _corrupt_vintages(v, as_of):
    v = v.copy()
    late = v["realtime_start"] > as_of
    v.loc[late, "value"] = v.loc[late, "value"] * 10
    return v


def test_perturbing_future_data_does_not_change_nowcast(setup, monkeypatch):
    vt, vint, cal = setup
    from src import nowcast as nc
    from src import weights as W
    T = pd.Timestamp("2023-09-01")
    R = cal[T]
    as_of = R - pd.Timedelta(days=1)

    known, _ = vt.realtime_panel(vint, R, cal)
    _, base = nc.leaf_candidates(known, T, as_of)

    # 1. CPI vintages published after as_of
    bad_vint = {k: _corrupt_vintages(v, as_of) for k, v in vint.items()}
    # 2. Indicators observed after as_of
    for name in nc.INDICATORS:
        s = nc.indicator(name).copy()
        s[s.index > as_of] *= 10
        monkeypatch.setitem(nc._indicator_cache, name, s)
    # 3. PPI vintages published after as_of
    for name in nc.PPI:
        nc.ppi_mm(name, T, as_of)  # make sure it is loaded
        monkeypatch.setitem(nc._ppi_vint, name, _corrupt_vintages(nc._ppi_vint[name], as_of))
    monkeypatch.setattr(nc, "_ppi_snap", {})
    # 4. Zillow months not yet public on as_of (published ~16th of next month)
    nc.zori_yoy(T, as_of)
    z = nc._zori.copy()
    z[z.index >= T - pd.DateOffset(months=1)] *= 10
    monkeypatch.setattr(nc, "_zori", z)
    # 5. NSA index levels after the last known month (weights use these)
    lv = W.nsa_levels().copy()
    lv[lv.index > T - pd.DateOffset(months=1)] *= 10
    monkeypatch.setattr(W, "_levels", lv)

    known2, _ = vt.realtime_panel(bad_vint, R, cal)
    _, pert = nc.leaf_candidates(known2, T, as_of)
    a = base.sort_values(["leaf", "model"])[["sa_mm", "nsa_mm"]].to_numpy()
    b = pert.sort_values(["leaf", "model"])[["sa_mm", "nsa_mm"]].to_numpy()
    assert np.allclose(a, b, equal_nan=True)


def test_month_avg_ignores_data_after_as_of():
    from src import nowcast as nc
    idx = pd.date_range("2024-03-04", periods=5, freq="7D")  # Mondays
    s = pd.Series([3.0, 3.1, 3.2, 100.0, 100.0], index=idx)
    # As of 2024-03-20 only the first three are known; the rest of March is
    # filled with the last known price (3.2): mean of 3.0, 3.1, 3.2, 3.2 = 3.125
    assert nc.month_avg(s, pd.Timestamp("2024-03-01"), pd.Timestamp("2024-03-20")) == pytest.approx(3.125)


def test_model_selection_only_uses_past_targets():
    from src import evaluate as ev
    try:
        bt = ev.load_candidates()
    except FileNotFoundError:
        # CI: a committed copy of the backtest's candidate nowcasts (our own results)
        fx = Path(__file__).resolve().parent / "fixtures" / "processed"
        if not (fx / "bt_cand.parquet").exists():
            pytest.skip("backtest not run")
        bt = {k: pd.read_parquet(fx / f"bt_{k}.parquet") for k in ("cand", "leaf_actual")}
    full = ev.select_models(bt)
    cut = pd.Timestamp("2020-06-01")
    bt_cut = {k: v[v["target"] <= cut] for k, v in bt.items()}
    part = ev.select_models(bt_cut)
    a = full[full["target"] <= cut].sort_values(["target", "leaf"]).reset_index(drop=True)
    b = part.sort_values(["target", "leaf"]).reset_index(drop=True)
    assert (a["model"] == b["model"]).all()


def test_error_bands_only_use_past_errors():
    from src import evaluate as ev
    e = pd.Series(np.r_[np.ones(30) * 0.1, [5.0]])
    s = ev.rolling_sigma(e)
    # The big error in the last month must not widen that month's own band
    assert s[-1] == pytest.approx(1.4826 * 0.1)


@pytest.mark.parametrize("method", ["normal_robust", "student_t", "empirical"])
def test_band_distributions_only_use_past_errors(method):
    from src import evaluate as ev
    rng = np.random.default_rng(1)
    e = pd.Series(rng.normal(0, 0.1, 80))
    base = ev.rolling_dists(e, method)
    bumped = e.copy()
    bumped.iloc[50:] *= 10  # corrupt month 50 and everything after it
    pert = ev.rolling_dists(bumped, method)
    q = [0.05, 0.5, 0.95]
    # months up to and including 50 must not see the corruption...
    for i in (30, 45, 50):
        assert np.allclose(base[i].ppf(q), pert[i].ppf(q))
    # ...and month 51 must (positive control)
    assert not np.allclose(base[51].ppf(q), pert[51].ppf(q))
    assert base[ev.SIGMA_MIN - 1] is None and base[ev.SIGMA_MIN] is not None


def test_band_methods_are_valid_distributions():
    from src import evaluate as ev
    rng = np.random.default_rng(2)
    e = rng.standard_t(4, 60) * 0.1
    for m in ev.BAND_METHODS:
        d = ev.ErrorDist(e, m)
        p = ev.bucket_probs(0.2, d)
        assert p.sum() == pytest.approx(1.0) and (p >= 0).all()
        assert d.ppf(0.05) < d.ppf(0.5) < d.ppf(0.95)
        assert d.cdf(d.ppf(0.9)) == pytest.approx(0.9, abs=1e-3)


def test_positive_control_perturbing_past_data_does_change_nowcast(setup, monkeypatch):
    """Guard against the perturbation test passing trivially: corrupting data
    that WAS known on as_of must move the nowcast."""
    vt, vint, cal = setup
    from src import nowcast as nc
    T = pd.Timestamp("2023-09-01")
    R = cal[T]
    as_of = R - pd.Timedelta(days=1)
    known, _ = vt.realtime_panel(vint, R, cal)
    _, base = nc.leaf_candidates(known, T, as_of)
    s = nc.indicator("gas").copy()
    s[(s.index >= T) & (s.index <= as_of)] *= 1.2
    monkeypatch.setitem(nc._indicator_cache, "gas", s)
    _, pert = nc.leaf_candidates(known, T, as_of)
    g0 = base[(base.leaf == "gasoline") & (base.model == "model_gas")]["nsa_mm"].iloc[0]
    g1 = pert[(pert.leaf == "gasoline") & (pert.model == "model_gas")]["nsa_mm"].iloc[0]
    assert abs(g1 - g0) > 0.05
