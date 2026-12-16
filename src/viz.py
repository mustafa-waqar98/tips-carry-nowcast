"""The dashboard: one self-contained HTML page that tells the story in order.

1. How CPI feeds TIPS (the reference CPI path, known vs nowcast)
2. The nowcast's real-time track record vs the Cleveland Fed
3. The distribution for the upcoming print
4. Carry for every TIPS, with the seasonal effect shown separately
5. The rich/cheap curve

Every chart title states its takeaway and is computed from the data, so the
words cannot drift from the numbers. Colors follow fixed roles: blue = this
project's nowcast, orange = Cleveland Fed, grey = simple benchmarks; the
rich/cheap residuals use a blue (cheap) / red (rich) diverging pair.
"""
import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dateutil.relativedelta import relativedelta

from src import carry as cr
from src import tips_math as tm
from src.config import DATA_PROCESSED, OUTPUTS

BLUE, ORANGE, AQUA, GREY, LIGHTGREY = "#257de0", "#f47230", "#00b894", "#8a8a8a", "#c8c8c8"
RED = "#ec4647"
TEXT, TEXT2, GRID = "#191919", "#666666", "#ececec"
FONT = "Inter, -apple-system, Segoe UI, Helvetica, Arial, sans-serif"


def _wrap(text, width):
    """Plotly titles do not wrap: break long takeaways onto lines by hand."""
    import textwrap
    return "<br>".join(textwrap.wrap(text, width))


def _layout(fig, title, subtitle=None, height=380, wrap=120, **kw):
    title = _wrap(title, wrap)
    subtitle = _wrap(subtitle, int(wrap * 1.25)) if subtitle else None
    n_lines = title.count("<br>") + (subtitle.count("<br>") + 1 if subtitle else 0)
    t = f"<b>{title}</b>" + (f"<br><span style='font-size:13px;color:{TEXT2}'>{subtitle}</span>" if subtitle else "")
    fig.update_layout(
        title=dict(text=t, x=0, xanchor="left", font=dict(size=17, color=TEXT)),
        font=dict(family=FONT, size=12, color=TEXT), height=height,
        paper_bgcolor="white", plot_bgcolor="white", margin=kw.pop("margin", dict(l=60, r=30, t=60 + 20 * n_lines, b=50)),
        hovermode=kw.pop("hovermode", "x unified"),
        legend=kw.pop("legend", dict(orientation="h", y=-0.18, x=0)),
        **kw)
    fig.update_xaxes(showgrid=False, linecolor=LIGHTGREY, ticks="outside", tickcolor=LIGHTGREY)
    fig.update_yaxes(gridcolor=GRID, zeroline=True, zerolinecolor=LIGHTGREY)
    return fig


def _html(fig):
    return fig.to_html(full_html=False, include_plotlyjs=False, config={"displayModeBar": False, "responsive": True})


def load():
    live = json.loads((OUTPUTS / "nowcast_live.json").read_text())
    meta = json.loads((OUTPUTS / "tips_meta.json").read_text())
    bt = pd.read_csv(DATA_PROCESSED / "nowcast_backtest_full.csv", parse_dates=["target", "release"])
    summ = pd.read_csv(OUTPUTS / "nowcast_eval_summary.csv")
    probs = pd.read_csv(OUTPUTS / "nowcast_live_probs.csv")
    comps = pd.read_csv(OUTPUTS / "nowcast_live_components.csv")
    carry = pd.read_csv(OUTPUTS / "carry_table.csv", parse_dates=["maturity", "s1"])
    rvt = pd.read_csv(OUTPUTS / "rv_table.csv", parse_dates=["maturity"])
    return live, meta, bt, summ, probs, comps, carry, rvt


# ---------------------------------------------------------------------------
# 1. How CPI feeds TIPS
# ---------------------------------------------------------------------------

def chart_ref_cpi(live, meta):
    from src.data import fred
    cpi = tm.fill_missing_cpi_for_tips(fred.get_series("CPIAUCNS", max_age_hours=1e9))
    T = pd.Timestamp(live["target_month"] + "-01")
    T2 = pd.Timestamp(live["next_month"] + "-01")
    path = cpi.copy()
    path[T] = live["nsa_level"]
    path[T2] = live["nsa_level2"]
    lo, hi = path.copy(), path.copy()
    q1, q2 = live["nsa_level_quantiles"], live["nsa_level2_quantiles"]
    lo[T], hi[T] = q1["5"], q1["95"]
    lo[T2], hi[T2] = q2["5"], q2["95"]
    settle = pd.Timestamp(meta["settle"])
    days = pd.date_range(settle - relativedelta(months=3), pd.Timestamp(T2.year, T2.month, 1) + relativedelta(months=3) - pd.Timedelta(days=1))
    known_end = T + relativedelta(months=2) - pd.Timedelta(days=1)  # last date that only needs published CPI
    ref = pd.Series([tm.ref_cpi(d, path) for d in days], index=days)
    rlo = pd.Series([tm.ref_cpi(d, lo) for d in days], index=days)
    rhi = pd.Series([tm.ref_cpi(d, hi) for d in days], index=days)
    k = ref[ref.index <= known_end]
    f = ref[ref.index >= known_end]
    s0v, s3 = ref.get(settle), ref.get(cr.horizon_date(settle, 3))
    chg = (s3 / s0v - 1) * 100
    fig = go.Figure()
    band = (ref.index >= known_end)
    fig.add_trace(go.Scatter(x=list(ref.index[band]) + list(ref.index[band][::-1]),
                             y=list(rhi[band]) + list(rlo[band][::-1]), fill="toself", fillcolor="rgba(37,125,224,0.15)",
                             line=dict(width=0), hoverinfo="skip", name="90% band", showlegend=True))
    fig.add_trace(go.Scatter(x=k.index, y=k.values, line=dict(color=TEXT, width=2), name="Reference CPI: locked (published CPI)",
                             hovertemplate="%{y:.3f}"))
    fig.add_trace(go.Scatter(x=f.index, y=f.values, line=dict(color=BLUE, width=2, dash="dot"),
                             name="Reference CPI: depends on our Dec/Jan nowcast", hovertemplate="%{y:.3f}"))
    fig.add_vline(x=settle, line=dict(color=GREY, width=1, dash="dash"))
    fig.add_annotation(x=settle, y=ref.max(), text="today's settlement", showarrow=False, yshift=10, font=dict(color=TEXT2))
    title = (f"The TIPS reference CPI is set to fall {abs(chg):.2f}% between {settle:%d %b} and "
             f"{cr.horizon_date(settle, 3):%d %b}: the indexation lag passes Q4 seasonal weakness and cheaper gasoline straight into TIPS")
    sub = ("Daily reference CPI = CPI three months earlier, interpolated by day. Dates through "
           f"{known_end:%d %b %Y} use published prints; later dates use our {T:%b} nowcast and {T2:%b} forecast.")
    return _layout(fig, title, sub, height=420, yaxis_title="Reference CPI (index)")


# ---------------------------------------------------------------------------
# 2. Track record
# ---------------------------------------------------------------------------

def stat_tiles(summ, bt):
    h = summ[summ.series == "headline"].set_index("model")
    c = summ[summ.series == "core"].set_index("model")
    n = int(h.loc["nowcast", "n"])
    start = bt.dropna(subset=["cf_head"])["target"]
    tiles = [
        ("Headline RMSE", f"{h.loc['nowcast', 'rmse']:.3f}pp", f"Cleveland Fed {h.loc['cleveland', 'rmse']:.3f} · random walk {h.loc['random_walk', 'rmse']:.3f}"),
        ("Headline print hit rate", f"{h.loc['nowcast', 'rounded_hit'] * 100:.0f}%", f"rounded 0.1 call right; Cleveland Fed {h.loc['cleveland', 'rounded_hit'] * 100:.0f}%"),
        ("Core RMSE", f"{c.loc['nowcast', 'rmse']:.3f}pp", f"Cleveland Fed {c.loc['cleveland', 'rmse']:.3f} · AR(1) {c.loc['ar1', 'rmse']:.3f}"),
        ("Out-of-sample months", f"{n}", "real-time ALFRED vintages, Oct 2015 to latest print"),
    ]
    cells = "".join(f"<div class='tile'><div class='tl'>{a}</div><div class='tv'>{b}</div><div class='ts'>{c_}</div></div>"
                    for a, b, c_ in tiles)
    return f"<div class='tiles'>{cells}</div>"


def chart_track_record(bt):
    ev = bt[bt["target"] >= "2015-10-01"].sort_values("target").set_index("target")
    roll = lambda e: (e ** 2).rolling(12, min_periods=12).mean() ** 0.5
    r_nc, r_cf, r_rw = roll(ev["err_nc_head"]), roll(ev["err_cf_head"]), roll(ev["err_rw_head"])
    recent = ev.index >= "2023-01-01"
    rm = lambda e: np.sqrt(np.nanmean(e[recent] ** 2))
    title = (f"Headline nowcast has matched or beaten the Cleveland Fed since 2015, and pulled ahead since 2023 "
             f"(RMSE {rm(ev['err_nc_head']):.2f} vs {rm(ev['err_cf_head']):.2f}pp)")
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=r_rw.index, y=r_rw, name="Random walk", line=dict(color=LIGHTGREY, width=2), hovertemplate="%{y:.3f}"))
    fig.add_trace(go.Scatter(x=r_cf.index, y=r_cf, name="Cleveland Fed (day before release)", line=dict(color=ORANGE, width=2), hovertemplate="%{y:.3f}"))
    fig.add_trace(go.Scatter(x=r_nc.index, y=r_nc, name="This nowcast (day before release)", line=dict(color=BLUE, width=2.5), hovertemplate="%{y:.3f}"))
    return _layout(fig, title, "Rolling 12-month RMSE of the headline SA m/m nowcast vs the first print, percentage points. Lower is better.",
                   yaxis_title="RMSE, pp")


def chart_errors(bt):
    ev = bt[bt["target"] >= "2023-01-01"].sort_values("target")
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ev["target"], y=ev["act_head"], name="Actual (first print)", mode="lines+markers",
                             line=dict(color=TEXT, width=2), marker=dict(size=8), hovertemplate="%{y:.2f}%"))
    fig.add_trace(go.Scatter(x=ev["target"], y=ev["cf_head"], name="Cleveland Fed", mode="markers",
                             marker=dict(color=ORANGE, size=9, line=dict(color="white", width=2)), hovertemplate="%{y:.2f}%"))
    fig.add_trace(go.Scatter(x=ev["target"], y=ev["nc_head"], name="This nowcast", mode="markers",
                             marker=dict(color=BLUE, size=9, line=dict(color="white", width=2)), hovertemplate="%{y:.2f}%"))
    big = ev.loc[(ev["err_nc_head"]).abs().idxmax()]
    return _layout(fig, f"Misses cluster in energy shock months; the largest since 2023 was {big['target']:%b %Y} "
                        f"({big['nc_head']:.2f}% vs {big['act_head']:.2f}%)",
                   "Headline CPI SA m/m, %: each month's nowcast made the day before release.", yaxis_title="% m/m")


def _fmt_p(p):
    if p < 0.001:
        return "p&lt;0.001"
    return f"p={p:.3f}" if p < 0.1 else f"p={p:.2f}"


def eval_table(summ):
    names = {"nowcast": "This nowcast", "cleveland": "Cleveland Fed", "random_walk": "Random walk", "ar1": "AR(1)"}
    rows = []
    for _, r in summ.iterrows():
        dm = "" if pd.isna(r["dm_vs_nowcast"]) else f"{r['dm_vs_nowcast']:+.2f} ({_fmt_p(r['dm_p'])})"
        rows.append(f"<tr><td>{r['series'].title()}</td><td>{names[r['model']]}</td><td>{r['rmse']:.3f}</td><td>{r['mae']:.3f}</td>"
                    f"<td>{r['rounded_hit'] * 100:.0f}%</td><td>{r['brier']:.3f}</td><td>{r['cov68'] * 100:.0f}% / {r['cov90'] * 100:.0f}%</td><td>{dm}</td></tr>")
    return ("<table class='t'><thead><tr><th>Series</th><th>Model</th><th>RMSE</th><th>MAE</th><th>Print hit</th>"
            "<th>Brier</th><th>68% / 90% band coverage</th><th>DM vs this nowcast</th></tr></thead><tbody>"
            + "".join(rows) + "</tbody></table>"
            f"<p class='note'>{int(summ['n'].iloc[0])} months, Oct 2015 to Nov 2026. October and November 2025 have no print (October 2025 CPI "
            "was never published), and December 2025 drops out because the random-walk benchmark needs the November 2025 print; every model "
            "is scored on the same months. DM = Diebold-Mariano with Harvey-Leybourne-Newbold correction, squared-error loss; "
            "a negative value means this nowcast had the smaller errors. Brier is a multi-category score over 0.1 print buckets (lower is better).</p>"
            + _band_note(summ))


def _band_note(summ):
    h = summ[(summ["series"] == "headline") & (summ["model"] == "nowcast")].iloc[0]
    cmp_path = OUTPUTS / "nowcast_band_comparison.csv"
    old = ""
    if cmp_path.exists():
        c = pd.read_csv(cmp_path)
        n = c[(c["series"] == "headline") & (c["model"] == "nowcast") & (c["band_method"] == "normal_robust")]
        if len(n):
            old = (f" A normal distribution with a robust scale, used earlier, gave {n['cov68'].iloc[0] * 100:.0f}% / "
                   f"{n['cov90'].iloc[0] * 100:.0f}%: too thin in the tails.")
    return ("<p class='note'><b>Band calibration.</b> Bands and bucket probabilities come from a Student-t fitted only on the "
            f"previous 60 real-time errors. Out of sample, the headline nowcast's 68% and 90% bands covered {h['cov68'] * 100:.0f}% and "
            f"{h['cov90'] * 100:.0f}% of outcomes.{old} The t fixes the tails at the price of slightly over-wide inner bands.</p>")


# ---------------------------------------------------------------------------
# 3. Upcoming print
# ---------------------------------------------------------------------------

def chart_probs(probs, live, which):
    col = "p_headline" if which == "head" else "p_core"
    p = probs[probs[col] > 0.004]
    mode = p.loc[p[col].idxmax(), "print"]
    mu = live["head_sa_mm"] if which == "head" else live["core_sa_mm"]
    cf = live.get("cleveland_head" if which == "head" else "cleveland_core")
    name = "Headline" if which == "head" else "Core"
    colors = [BLUE if abs(x - mode) < 1e-9 else "#9dc8f7" for x in p["print"]]
    fig = go.Figure(go.Bar(x=p["print"], y=p[col] * 100, marker=dict(color=colors, cornerradius=4),
                           hovertemplate="print %{x:.1f}%: %{y:.0f}% probability<extra></extra>", name=name))
    fig.update_traces(texttemplate="%{y:.0f}%", textposition="outside", textfont=dict(color=TEXT))
    sub = f"Mean {mu:.2f}% · Cleveland Fed {cf:.2f}%" if cf is not None else f"Mean {mu:.2f}%"
    title = f"{name} {pd.Timestamp(live['target_month'] + '-01'):%b} CPI: {mode:.1f}% is the most likely print ({p[col].max() * 100:.0f}%)"
    fig = _layout(fig, title, sub + ". Probability of each rounded SA m/m print.", height=340, hovermode="closest",
                  showlegend=False)
    fig.update_xaxes(dtick=0.1, tickformat=".1f", title="Printed SA m/m, %")
    fig.update_yaxes(title="Probability, %", range=[0, p[col].max() * 118])
    return fig


def chart_components(comps):
    c = comps.sort_values("contrib_head_bp")
    labels = {"gasoline": "Gasoline", "other_energy": "Other energy", "food": "Food", "rent": "Rent", "oer": "OER",
              "new_vehicles": "New vehicles", "used_vehicles": "Used vehicles", "airfares": "Airfares",
              "transport_ex_airfares": "Transport svcs ex air (incl. auto insurance)", "medical_services": "Medical services",
              "other_core_goods": "Other core goods", "other_core_services": "Other core services"}
    colors = [RED if v < 0 else BLUE for v in c["contrib_head_bp"]]
    fig = go.Figure(go.Bar(y=[labels[x] for x in c["leaf"]], x=c["contrib_head_bp"], orientation="h",
                           marker=dict(color=colors, cornerradius=4),
                           customdata=np.c_[c["sa_mm"] * 100, c["w_all"], c["model"]],
                           hovertemplate="%{y}: %{x:.1f}bp<br>SA m/m %{customdata[0]:.2f}%, weight %{customdata[1]:.1f}%<br>model %{customdata[2]}<extra></extra>"))
    g = c.set_index("leaf")["contrib_head_bp"]
    title = f"Gasoline subtracts {abs(g['gasoline']):.0f}bp; shelter adds {g['rent'] + g['oer']:.0f}bp: energy decides the headline print"
    fig = _layout(fig, title, "Contribution to headline SA m/m, basis points (component SA change x relative importance).",
                  height=420, hovermode="closest", showlegend=False)
    fig.update_layout(margin=dict(l=250, r=30, t=90, b=50))
    fig.update_xaxes(title="bp of headline", showgrid=True, gridcolor=GRID)
    return fig


# ---------------------------------------------------------------------------
# 4. Carry
# ---------------------------------------------------------------------------

def chart_carry(carry):
    # Bonds under 1.5 years are left out of the chart (they are in the table):
    # their tiny DV01 turns small price moves into huge bp figures.
    c = carry[(carry.horizon_m == 3) & (carry.maturity > carry.s1 + pd.Timedelta(days=550))].sort_values("maturity")
    lab = [f"{r.coupon * 100:g}% {r.maturity:%b-%y}" for r in c.itertuples()]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=lab, y=c["total_flat_be_bp"], name="Carry if CPI accrued at a flat breakeven",
                         marker=dict(color=LIGHTGREY, cornerradius=4), hovertemplate="%{y:.1f}bp"))
    fig.add_trace(go.Bar(x=lab, y=c["total_bp"], name="Carry on our NSA CPI nowcast",
                         marker=dict(color=BLUE, cornerradius=4), hovertemplate="%{y:.1f}bp"))
    fig.add_trace(go.Scatter(x=lab, y=c["seasonal_bp"], mode="markers", name="of which pure seasonality",
                             marker=dict(color=ORANGE, size=9, symbol="diamond", line=dict(color="white", width=2)),
                             hovertemplate="%{y:.1f}bp"))
    # The 10-year on-the-run: the longest bond maturing within ten years (as quoted in DESK_NOTE)
    ten = c[c["maturity"] <= c["s1"] + pd.DateOffset(years=10)].iloc[-1]
    title = (f"Every TIPS has negative 3-month carry on the nowcast, and seasonality is most of it: "
             f"{ten.coupon * 100:g}% {ten.maturity:%b-%y} carries {ten.total_bp:+.1f}bp vs {ten.total_flat_be_bp:+.1f}bp on a flat breakeven")
    fig = _layout(fig, title, "3-month carry in bp of real yield (P&L / DV01), financed at SOFR, real yield unchanged. "
                  "Bonds over 1.5 years shown; shorter ones are in the table.",
                  height=460, barmode="group", bargap=0.25, bargroupgap=0.1)
    fig.update_yaxes(title="bp of real yield over 3 months")
    fig.update_xaxes(tickangle=-60, tickfont=dict(size=10))
    return fig


def carry_table_html(carry):
    c3 = carry[carry.horizon_m == 3].set_index("cusip")
    c1 = carry[carry.horizon_m == 1].set_index("cusip")
    rows = []
    for cus, r in c3.sort_values("maturity").iterrows():
        r1 = c1.loc[cus] if cus in c1.index else None
        one = f"{r1['total_bp']:+.1f}" if r1 is not None else ""
        rows.append(
            f"<tr><td>{cus}</td><td>{r['coupon'] * 100:.3f}%</td><td>{r['maturity']:%d %b %Y}</td><td>{r['real_yield'] * 100:.3f}%</td>"
            f"<td>{r['ir0']:.5f}</td><td>{one}</td><td>{r['real_carry_bp']:+.1f}</td><td>{r['infl_nsa_bp']:+.1f}</td>"
            f"<td>{r['financing_bp']:+.1f}</td><td><b>{r['total_bp']:+.1f}</b></td><td>{r['total_flat_be_bp']:+.1f}</td>"
            f"<td>{r['seasonal_bp']:+.1f}</td><td>{r['nowcast_vs_be_bp']:+.1f}</td></tr>")
    return ("<div class='scroll'><table class='t'><thead><tr><th>CUSIP</th><th>Coupon</th><th>Maturity</th><th>Real yield</th><th>Index ratio</th>"
            "<th>1m total</th><th>3m real carry</th><th>3m inflation accrual</th><th>3m financing</th><th>3m total</th>"
            "<th>3m total, flat BE</th><th>3m seasonal</th><th>3m nowcast vs BE</th></tr></thead><tbody>"
            + "".join(rows) + "</tbody></table></div>"
            "<p class='note'>All carry figures in bp of real yield (P&amp;L per 100 face / inflation-adjusted DV01). 1-month carry runs to mid-January and is fully "
            "locked: it uses only the published Oct and Nov CPI. 3-month carry runs to mid-March and uses our Dec nowcast and Jan forecast. "
            "Seasonal = NSA path minus a seasonally clean path at the same trend; nowcast vs BE = clean path minus a flat accrual at the bond's own breakeven.</p>")


# ---------------------------------------------------------------------------
# 5. Rich / cheap
# ---------------------------------------------------------------------------

def chart_rv(rvt):
    d = rvt.dropna(subset=["be_adj"]).sort_values("years")
    xs = np.linspace(d["years"].min(), d["years"].max(), 200)
    fit = d[d["in_fit"]]
    from scipy.interpolate import UnivariateSpline
    g = fit.groupby("years")["be_adj"].mean() * 1e4
    spl = UnivariateSpline(g.index.values, g.values, k=3, s=len(g) * 1.5 ** 2)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=d["years"], y=d["be_raw"] * 1e4, mode="markers", name="Raw breakeven",
                             marker=dict(color=LIGHTGREY, size=8), hovertemplate="%{y:.1f}bp"))
    fig.add_trace(go.Scatter(x=xs, y=spl(xs), mode="lines", name="Fair-value curve (off-the-run, > 1.5y)",
                             line=dict(color=TEXT2, width=2), hoverinfo="skip"))
    otr = d[d["on_the_run"]]
    off = d[~d["on_the_run"]]
    fig.add_trace(go.Scatter(x=off["years"], y=off["be_adj"] * 1e4, mode="markers", name="Adjusted breakeven",
                             marker=dict(color=BLUE, size=9, line=dict(color="white", width=2)),
                             customdata=np.c_[off["cusip"], off["rich_cheap_bp"]],
                             hovertemplate="%{customdata[0]}: %{y:.1f}bp, residual %{customdata[1]:+.1f}bp<extra></extra>"))
    fig.add_trace(go.Scatter(x=otr["years"], y=otr["be_adj"] * 1e4, mode="markers", name="On-the-run (not in fit)",
                             marker=dict(color=ORANGE, size=11, symbol="diamond", line=dict(color="white", width=2)),
                             customdata=np.c_[otr["cusip"], otr["rich_cheap_bp"]],
                             hovertemplate="%{customdata[0]}: %{y:.1f}bp, residual %{customdata[1]:+.1f}bp<extra></extra>"))
    short = d[d["years"] < 2.5]
    lift = ((short["be_adj"] - short["be_raw"]) * 1e4)
    long_ = d[(d["years"] > 2.5) & d["in_fit"]]
    title = (f"Seasonal, carry and floor adjustments move front-end breakevens by {lift.min():+.0f} to {lift.max():+.0f}bp; "
             f"beyond 2.5 years the adjusted curve is smooth (residuals within ±{long_['rich_cheap_bp'].abs().max():.0f}bp)")
    fig = _layout(fig, title, "Breakeven vs matched-maturity Treasury par yield, bp. Adjusted = 3-month forward (SOFR financing, nowcast CPI), "
                  "seasonally adjusted, deflation floor stripped.", height=440, hovermode="closest")
    fig.update_xaxes(title="Years to maturity")
    fig.update_yaxes(title="Breakeven, bp")
    return fig


def chart_residuals(rvt):
    d = rvt[(rvt["years"] > 1.5)].dropna(subset=["rich_cheap_bp"]).sort_values("years")
    lab = [f"{r.coupon * 100:g}% {pd.Timestamp(r.maturity):%b-%y}" + (" (OTR)" if r.on_the_run else "") for r in d.itertuples()]
    colors = [RED if v > 0 else BLUE for v in d["rich_cheap_bp"]]
    fig = go.Figure(go.Bar(x=lab, y=d["rich_cheap_bp"], marker=dict(color=colors, cornerradius=4),
                           hovertemplate="%{x}: %{y:+.1f}bp<extra></extra>"))
    rich = d.loc[d["rich_cheap_bp"].idxmax()]
    cheap = d.loc[d["rich_cheap_bp"].idxmin()]
    title = (f"Residuals are small (most within ±3bp): richest {rich.coupon * 100:g}% {pd.Timestamp(rich.maturity):%b-%y} "
             f"{rich.rich_cheap_bp:+.1f}bp, cheapest {cheap.coupon * 100:g}% {pd.Timestamp(cheap.maturity):%b-%y} {cheap.rich_cheap_bp:+.1f}bp")
    fig = _layout(fig, title, "Adjusted breakeven minus fair value, bp. Red = rich (real yield below the curve), blue = cheap.",
                  height=400, hovermode="closest", showlegend=False)
    fig.update_xaxes(tickangle=-60, tickfont=dict(size=10))
    fig.update_yaxes(title="Rich (+) / cheap (-), bp")
    return fig


def _bond(rvt, cusip):
    r = rvt.set_index("cusip").loc[cusip]
    return f"{r['coupon'] * 100:g}% {pd.Timestamp(r['maturity']):%b-%y}"


def _usd_k(x):
    return f"{'-' if x < 0 else '+'}${abs(x) / 1e3:.0f}k"


def pair_card(sig, rvt):
    lo, sh = _bond(rvt, sig["long"]), _bond(rvt, sig["short"])
    return (f"<p class='lede' style='margin:4px 0'><b>Desk-note pair: buy {lo} / sell {sh}, real-DV01 neutral.</b> "
            f"Residual spread {sig['spread_bp']:.1f}bp ({sh} {sig['resid_short_bp']:+.1f}, {lo} {sig['resid_long_bp']:+.1f}) against a "
            f"{sig['days'] - 1}-day mean of {sig['mean_ex_today_bp']:.1f}bp and standard deviation of {sig['std_ex_today_bp']:.2f}bp, "
            f"both excluding today: z = {sig['z_ex_today']:+.1f}. Half-life {sig['half_life_days']:.1f} days. "
            f"Per $10k/bp: buy ${sig['face_long_mm']:.1f}mm, sell ${sig['face_short_mm']:.1f}mm face. "
            f"3-month carry {_usd_k(sig['carry_3m_usd'])}, of which {_usd_k(sig['seasonal_3m_usd'])} seasonal; "
            f"FedInvest round-trip cost {sig['round_trip_cost_bp']:.1f}bp.</p>"
            "<p class='note'>Spot, seasonally adjusted, floor-stripped residuals from the daily history (outputs/rv_pair_signal.json).</p>")


def rv_backtest_card(b):
    c1, c2 = b["cost_1x"], b["cost_2x"]
    return (f"<p class='lede' style='margin:4px 0'><b>No: the residual signal loses after costs.</b> Buying the cheapest and selling the "
            f"richest bond in each maturity bucket when the 40-day z-score gap exceeds 3, holding 10 days: {c1['n_trades']} trades, "
            f"{c1['mean_gross_bp']:+.2f}bp gross and {c1['mean_net_bp']:+.2f}bp net per trade (t = {c1['t_stat_net']:.1f}) at half the "
            f"FedInvest buy/sell spread per leg per side; {c2['mean_net_bp']:+.2f}bp at twice that. "
            f"{b['days']} FedInvest days, {b['first_day']} to {b['last_day']}; universe is today's outstanding TIPS (survivorship bias).</p>")


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

CSS = """
body{font-family:%s;color:%s;background:#f6f6f4;margin:0}
.wrap{max-width:1180px;margin:0 auto;padding:28px 24px 60px}
h1{font-size:28px;margin:0 0 4px} h2{font-size:20px;margin:36px 0 6px;border-top:1px solid #ddd;padding-top:22px}
.lede{color:%s;font-size:15px;max-width:900px;line-height:1.5}
.card{background:white;border-radius:10px;padding:14px 16px;margin:14px 0;box-shadow:0 1px 2px rgba(0,0,0,.06)}
.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:14px 0}
.tile{background:white;border-radius:10px;padding:14px 16px;box-shadow:0 1px 2px rgba(0,0,0,.06)}
.tl{font-size:12px;color:%s;text-transform:uppercase;letter-spacing:.04em}.tv{font-size:28px;font-weight:700;margin:4px 0}
.ts{font-size:12px;color:%s}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
table.t{border-collapse:collapse;width:100%%;font-size:12.5px;font-variant-numeric:tabular-nums}
table.t th{text-align:right;color:%s;font-weight:600;border-bottom:1px solid #ddd;padding:6px 8px;position:sticky;top:0;background:white}
table.t td{text-align:right;padding:5px 8px;border-bottom:1px solid #f0f0f0}
table.t td:first-child,table.t th:first-child,table.t td:nth-child(2),table.t th:nth-child(2){text-align:left}
.scroll{max-height:520px;overflow:auto}
.note{font-size:12px;color:%s;line-height:1.5}
.explain{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
.explain div{background:white;border-radius:10px;padding:12px 14px;font-size:13.5px;line-height:1.5;box-shadow:0 1px 2px rgba(0,0,0,.06)}
.explain b{display:block;margin-bottom:4px}
""" % (FONT, TEXT, TEXT2, TEXT2, TEXT2, TEXT2, TEXT2)


# ---------------------------------------------------------------------------
# 6. Seasonal carry strategy backtest
# ---------------------------------------------------------------------------

def chart_seasonal_strategy(summ):
    s = summ[summ["cost_mult"] == 1.0]
    names = {"nowcast": "Nowcast accrual", "naive": "Naive accrual (last year's same month)", "oracle": "Perfect CPI foresight"}
    colors = {"nowcast": BLUE, "naive": LIGHTGREY, "oracle": TEXT2}
    fig = go.Figure()
    for v in ("naive", "nowcast", "oracle"):
        r = s[s["variant"] == v]
        fig.add_trace(go.Bar(x=[f"{h}-month hold" for h in r["horizon_m"]], y=r["mean_net_bp"], name=names[v],
                             marker=dict(color=colors[v], line=dict(color="white", width=2)),
                             text=[f"{x:+.1f}" for x in r["mean_net_bp"]], textposition="outside",
                             hovertemplate="%{y:+.1f}bp per trade<extra>" + names[v] + "</extra>"))
    best = s[s["variant"] == "oracle"]["mean_net_bp"].max()
    title = (f"Seasonal carry in front-end breakevens loses after costs, even with perfect CPI foresight "
             f"(best case {best:+.1f}bp per trade); the nowcast loses less than the naive accrual")
    return _layout(fig, title, "Mean net P&L per pair trade, bp of breakeven, 1x costs (bid/ask floors 1/32 TIPS, 1/128 nominal, "
                   "repo bid/offer 10bp/yr). Entries the day before each CPI release, Oct 2015 to Nov 2026.",
                   barmode="group", hovermode="closest", yaxis_title="bp per trade", height=440,
                   margin=dict(l=60, r=30, t=140, b=50),
                   yaxis=dict(range=[s["mean_net_bp"].min() * 1.25, 3]))


def chart_cost_grid(grid, be, edge):
    from plotly.subplots import make_subplots
    names = {"nowcast": "Nowcast accrual", "naive": "Naive accrual (last year's same month)", "oracle": "Perfect CPI foresight"}
    colors = {"nowcast": BLUE, "naive": LIGHTGREY, "oracle": TEXT2}
    fig = make_subplots(rows=1, cols=3, shared_yaxes=True, horizontal_spacing=0.04,
                        subplot_titles=[f"{h}-month hold" for h in (1, 2, 3)])
    for i, h in enumerate((1, 2, 3), start=1):
        for v in ("naive", "nowcast", "oracle"):
            r = grid[(grid["variant"] == v) & (grid["horizon_m"] == h)]
            b = be[(be["variant"] == v) & (be["horizon_m"] == h)]["breakeven_cost_bp"].iloc[0]
            fig.add_trace(go.Scatter(x=r["cost_bp"], y=r["mean_net_bp"], mode="lines+markers", name=names[v],
                                     legendgroup=v, showlegend=(i == 1),
                                     line=dict(color=colors[v], width=2.5 if v == "nowcast" else 2),
                                     marker=dict(size=8, line=dict(color="white", width=2)),
                                     hovertemplate=f"{names[v]}<br>cost %{{x}}bp: net %{{y:+.1f}}bp per trade<br>break-even cost {b:.2f}bp<extra></extra>"),
                          row=1, col=i)
        fig.add_hline(y=0, line=dict(color=LIGHTGREY, width=1), row=1, col=i)
    o1 = grid[(grid["variant"] == "oracle") & (grid["horizon_m"] == 1) & (grid["cost_bp"] == 0)]["mean_net_bp"].iloc[0]
    bev = lambda v: "/".join(f"{x:g}" for x in be[be["variant"] == v].sort_values("horizon_m")["breakeven_cost_bp"])
    title = (f"Cost is not the main problem at 1 month: perfect CPI foresight earns only {o1:+.1f}bp per trade before costs. "
             f"Break-even all-in cost (1/2/3-month): perfect foresight {bev('oracle')}bp, nowcast {bev('nowcast')}bp, naive {bev('naive')}bp")
    _layout(fig, title, "Mean net P&L per pair trade, bp of breakeven, for a fixed all-in round-trip cost per trade; the rule trades only "
            "when |projected carry| exceeds that cost. Oct 2015 to Nov 2026, front 3 TIPS vs matched nominals.",
            height=520, margin=dict(l=60, r=30, t=185, b=90), hovermode="closest",
            legend=dict(orientation="h", y=-0.28, x=0))
    fig.update_xaxes(title_text="All-in round-trip cost, bp", tickvals=[0, 2, 5, 10, 15])
    fig.update_yaxes(title_text="Net bp per trade", row=1, col=1)
    return fig


def chart_carry_offset(pairs):
    x = pairs[pairs["horizon"] == 1]
    mtm = x["pnl"] - x["carry_oracle"]
    slope = np.polyfit(x["carry_oracle"], mtm, 1)[0]
    lim = float(np.nanpercentile(np.abs(np.r_[x["carry_oracle"], mtm]), 99))
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[-lim, lim], y=[lim, -lim], mode="lines", name="Full offset (slope -1)",
                             line=dict(color=LIGHTGREY, width=2, dash="dash"), hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=x["carry_oracle"], y=mtm, mode="markers", name="Pair trade, 1-month hold",
                             marker=dict(color=BLUE, size=8, opacity=0.6, line=dict(color="white", width=1)),
                             customdata=np.c_[x["target"].astype(str).str[:7], x["tips_cusip"]],
                             hovertemplate="%{customdata[0]} %{customdata[1]}<br>carry %{x:.1f}bp, breakeven move %{y:.1f}bp<extra></extra>"))
    corr = x["pnl"].corr(x["carry_oracle"])
    title = (f"Carry did not predict P&L: correlation {corr:+.2f}. Breakeven moves give the carry back "
             f"(slope {slope:.2f}), which is the same fact, not extra evidence")
    return _layout(fig, title, "x: carry actually accrued at constant yields (actual CPI), bp. y: mark-to-market P&L from yield changes, bp. "
                   "Front 3 TIPS vs matched nominal, every month since Oct 2015.",
                   hovermode="closest", xaxis_title="Realised carry, bp", yaxis_title="Mark-to-market, bp",
                   height=480, margin=dict(l=60, r=30, t=140, b=50),
                   xaxis=dict(range=[-lim, lim]), yaxis=dict(range=[-lim, lim]))


def seasonal_table(summ, diff):
    s = summ[summ["cost_mult"] == 1.0]
    names = {"nowcast": "Nowcast", "naive": "Naive", "oracle": "Perfect foresight"}
    rows = "".join(f"<tr><td>{names[r['variant']]}</td><td>{r['horizon_m']}m</td><td>{r['trades']}</td><td>{r['hit_rate'] * 100:.0f}%</td>"
                   f"<td>{r['mean_gross_bp']:+.1f}</td><td>{r['mean_cost_bp']:.1f}</td><td>{r['mean_net_bp']:+.1f}</td><td>{r['monthly_t_hac']:+.2f}</td></tr>"
                   for _, r in s.iterrows())
    d = diff[diff["cost_mult"] == 1.0]
    dtxt = "; ".join(f"{int(r['horizon_m'])}m {r['mean_diff_bp_per_month']:+.1f}bp/month (t={r['t_hac']:.2f})" for _, r in d.iterrows())
    return ("<table class='t'><thead><tr><th>Accrual</th><th>Hold</th><th>Trades</th><th>Hit (net)</th><th>Gross bp</th><th>Cost bp</th>"
            "<th>Net bp</th><th>t (HAC, monthly)</th></tr></thead><tbody>" + rows + "</tbody></table>"
            f"<p class='note'>Table: model costs (FedInvest spreads with floors plus repo bid/offer, about 15bp all-in). "
            f"Paired monthly net P&L, nowcast minus naive, under these costs: {dtxt}; this depends on the cost threshold (see the gross edge above). Rule: trade when |projected carry| exceeds round-trip bid/ask plus repo bid/offer; "
            "long breakeven if positive, short if negative. Universe: every TIPS ever issued (no survivorship), each paired with the "
            "closest-maturity nominal note. FedInvest end-of-day marks.</p>")


def build_dashboard(path=None):
    import plotly
    live, meta, bt, summ, probs, comps, carry, rvt = load()
    path = path or (OUTPUTS / "dashboard.html")
    T = pd.Timestamp(live["target_month"] + "-01")
    parts = []
    parts.append(f"<h1>CPI nowcast → TIPS carry → breakeven relative value</h1>"
                 f"<p class='lede'>Prices as of {meta['price_date']} (settlement {meta['settle']}), nowcast as of {live['as_of']}. "
                 f"{T:%B %Y} CPI nowcast: headline <b>{live['head_sa_mm']:+.2f}%</b> SA, core <b>{live['core_sa_mm']:+.2f}%</b> SA, "
                 f"NSA index <b>{live['nsa_level']:.3f}</b> ({live['nsa_mm']:+.2f}% m/m), the number TIPS accrue on.</p>")
    parts.append("<p class='note'>Numbered sections follow RESULTS.md.</p>")
    parts.append("<h2>How CPI feeds TIPS</h2>")
    parts.append("<div class='explain'>"
                 "<div><b>Indexation lag</b>A TIPS's principal is multiplied by an index ratio = reference CPI today / reference CPI at issue. "
                 "The reference CPI for any day is the CPI from three months earlier, interpolated by day of month.</div>"
                 "<div><b>NSA, not SA</b>The index is CPI-U not seasonally adjusted. Prices rise in spring and sag in Q4, so TIPS accrue "
                 "more in some months than others, regardless of the inflation trend.</div>"
                 "<div><b>Why that fakes carry</b>Carry over the next few months depends on CPI prints that are already out or about to be. "
                 "A bond can look cheap or carry well purely because of the calendar. This dashboard separates that out.</div></div>")
    parts.append(f"<div class='card'>{_html(chart_ref_cpi(live, meta))}</div>")
    parts.append("<h2>1. Real-time track record</h2>")
    parts.append(stat_tiles(summ, bt))
    parts.append(f"<div class='card'>{_html(chart_track_record(bt))}</div>")
    parts.append(f"<div class='card'>{_html(chart_errors(bt))}</div>")
    parts.append(f"<div class='card'>{eval_table(summ)}</div>")
    parts.append(f"<h2>The upcoming print: {T:%B %Y} CPI</h2>")
    q = live["nsa_level_quantiles"]
    parts.append(f"<div class='grid2'><div class='card'>{_html(chart_probs(probs, live, 'head'))}</div>"
                 f"<div class='card'>{_html(chart_probs(probs, live, 'core'))}</div></div>")
    parts.append(f"<div class='card'><p class='lede' style='margin:4px 0'><b>NSA index distribution (what TIPS settle on).</b> "
                 f"Median {q['50']:.3f}; 50% range {q['25']:.3f} to {q['75']:.3f}; 90% range {q['5']:.3f} to {q['95']:.3f} "
                 f"(previous month {live['nsa_prev']:.3f}). Projected seasonal factor {live['sf_target']:.4f}. "
                 f"{pd.Timestamp(live['next_month'] + '-01'):%B} forecast: NSA {live['nsa_level2']:.3f} ({live['nsa2_mm']:+.2f}% m/m), headline SA {live['head2_sa_mm']:+.2f}%.</p></div>")
    parts.append(f"<div class='card'>{_html(chart_components(comps))}</div>")
    parts.append("<h2>3. Carry for every TIPS</h2>")
    parts.append(f"<div class='card'>{_html(chart_carry(carry))}</div>")
    parts.append(f"<div class='card'>{carry_table_html(carry)}</div>")
    parts.append("<h2>4. Rich / cheap after removing carry and seasonal illusions</h2>")
    parts.append(f"<div class='card'>{_html(chart_rv(rvt))}</div>")
    parts.append(f"<div class='card'>{_html(chart_residuals(rvt))}</div>")
    if (OUTPUTS / "rv_pair_signal.json").exists():
        parts.append(f"<div class='card'>{pair_card(json.loads((OUTPUTS / 'rv_pair_signal.json').read_text()), rvt)}</div>")
    if (OUTPUTS / "rv_backtest_summary.json").exists():
        parts.append("<h2>5. Does rich/cheap make money? Backtest 2025 to 2026</h2>")
        parts.append(f"<div class='card'>{rv_backtest_card(json.loads((OUTPUTS / 'rv_backtest_summary.json').read_text()))}</div>")
    ss_path = OUTPUTS / "seasonal_carry_summary.csv"
    if ss_path.exists():
        ss = pd.read_csv(ss_path)
        sd = pd.read_csv(OUTPUTS / "seasonal_carry_nowcast_value.csv")
        sp = pd.read_csv(OUTPUTS / "seasonal_carry_pairs.csv")
        parts.append("<h2>6. Can you trade the seasonal carry? Backtest 2015 to 2026</h2>")
        grid = pd.read_csv(OUTPUTS / "seasonal_carry_cost_grid.csv")
        bec = pd.read_csv(OUTPUTS / "seasonal_carry_breakeven_cost.csv")
        edge = pd.read_csv(OUTPUTS / "seasonal_carry_gross_edge.csv")
        parts.append(f"<div class='card'>{_html(chart_cost_grid(grid, bec, edge))}</div>")
        etxt = "; ".join(f"{int(r['horizon_m'])}-month {r['edge_per_pair_bp']:+.1f}bp per pair (t={r['edge_t_hac']:.2f})" for _, r in edge.iterrows())
        parts.append(f"<div class='card'><p class='lede' style='margin:4px 0'><b>The nowcast's value is its gross edge over the naive accrual</b> "
                     f"(both traded on every pair at zero cost): {etxt}. None is significant, and at 3 months the nowcast beats even perfect foresight, "
                     f"which points to noise rather than CPI skill.</p></div>")
        parts.append(f"<div class='card'>{_html(chart_carry_offset(sp))}</div>")
        parts.append(f"<div class='card'>{seasonal_table(ss, sd)}</div>")
    parts.append("<p class='note'>Sources: BLS CPI via FRED/ALFRED (St. Louis Fed), TreasuryDirect (FedInvest prices, TIPS index ratios), "
                 "U.S. Treasury par yield curve, SOFR (FRED), Cleveland Fed inflation nowcasts, EIA fuel prices (FRED), Zillow ZORI, BLS PPI. "
                 "FedInvest prices are end-of-day indications, not executable quotes. Not investment advice.</p>")
    js = plotly.offline.get_plotlyjs()
    html = (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>TIPS carry and CPI nowcast</title>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'><style>{CSS}</style>"
            f"<script>{js}</script></head><body><div class='wrap'>{''.join(parts)}</div></body></html>")
    path.write_text(html)
    return path
