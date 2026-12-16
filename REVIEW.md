# REVIEW: a cold read from an inflation-desk hiring manager

Reviewed 15 Dec 2026 at commit `649772c`, before any edits. I read README, DESK_NOTE, RESULTS and the dashboard (`outputs/dashboard.html`, `docs/dashboard_*.png`), then ran the tests. Every number quoted below was re-derived from the files in `outputs/` (and `data/processed/` where the committed CSVs leave a column out).

**Tests:** `pytest -q` gives **37 passed in 6s** locally, with the data cache present. In CI the data-dependent tests skip (index ratios vs Treasury, the look-ahead perturbation), so the headline "9,419 of 9,419" claim is not checked on push.

**Verdict:** I would interview this candidate. The TIPS plumbing is right, the testing discipline is better than most desk analysts', and negative results are reported honestly. Three things would make me hesitate:
- two arithmetic slips in the desk note;
- top-level files that make the repo look like a timeboxed agent run rather than the candidate's own work;
- an NSA claim that is not scored like-for-like.

---

## 1. What impresses

1. **Exact Treasury conventions.**
   - Reference CPI and index ratio match TreasuryDirect on all 9,419 CUSIP-days. That covers the 3-month lag, daily interpolation, truncate-6/round-5, and the Oct-2025 missing-CPI fallback (325.604).
   - Most candidates get the fallback or the rounding wrong. The deflation floor on final principal only, actual/actual accrued on real par × IR, T+1 and the simple-yield final coupon period are all right.
2. **Real-time discipline.**
   - ALFRED vintages, and the nowcast is made the day before release.
   - Look-ahead is tested with a ×10 perturbation of post-date data, *plus* a positive control.
   - The deliberate look-ahead experiment shows revised data make the first-print score *worse*. That is a non-obvious, correct insight about seasonal factors.
3. **Carry the way a desk thinks about it.**
   - Locked (1m) is separated from model-dependent (3m) carry.
   - Seasonal is separated from nowcast-vs-breakeven.
   - The headline insight is the right one: every TIPS screens positive on flat breakeven and negative on the NSA path. The front end (Jul-27, −132bp over 3m) shows it starkly.
4. **Honest negative results.**
   - The RV backtest loses after costs (−1.19bp/trade, t=−4.1).
   - The seasonal-carry strategy does not monetise even with perfect foresight at realistic costs.
   - Both are reported with cost grids and break-even costs, not buried. Finding that "constant-yield carry is the wrong yardstick at the front end; compare the nowcast with market-implied fixings" is a genuine desk insight.
5. **The desk note is shaped like a real one.** It has:
   - the call;
   - the bucket distribution;
   - the Cleveland Fed comparison;
   - sizing in $/bp;
   - the net CPI exposure of a "DV01-neutral" pair called out;
   - a "what would make me wrong" list;
   - a health warning pointing at the failed backtest.
6. **Weights from exact partitions,** then checked against the BLS relative-importance table (MAE 0.34pp), with the misses explained by missing FRED children.

## 2. What is confusing

1. **The desk note's 10y carry legs do not add up.** The bullets list seasonal −8.1, below-breakeven −3.7, financing −12.3 and real carry +8.0, which sum to −16.1. The stated total is −10.0. The missing leg is the **+6.0bp flat-breakeven inflation accrual** (`carry_table.csv`, `infl_flat_bp`). A trader will add these up in the first 30 seconds.
2. **Carry units are only defined in the dashboard footnote:** bp of real yield = P&L per 100 / inflation-adjusted DV01, over the horizon, not annualised. README and DESK_NOTE never say so, and "−132bp over 3 months" reads as a typo without it. A price (or 32nds) number alongside would help: the Jul-27 is −1.03 points over 3m.
3. **Top-level process files.**
   - `PLAN.md` has milestones with target times "0:10 … 4:00".
   - `PROGRESS.md` mentions "three data subagents" and a "user request".
   - `RESUME.md` is literally CV bullets.
   - Together they invite "how much of this did you build?", which is the wrong first question for a recruiter to have. `SELF_REVIEW`, `DECISIONS` and `LEARNING` are assets; the other three are not.
4. **"131 months" is unexplained.** Oct 2015 to Nov 2026 less the two missing 2025 months is 132. Dec 2025 drops out because the random-walk benchmark needs the never-published Nov 2025 print. That should be said, or someone will assume a month was cherry-picked.
5. **The "slope −1.0" finding is presented as stronger evidence than it is.** RESULTS 5b treats "MTM regressed on carry has slope −1.0" and "correlation of P&L with carry ≈ 0" as two pieces of evidence. MTM is defined as P&L − carry, so slope = cov(P&L, carry)/var(carry) − 1: a slope of −1 *is* the zero correlation, restated.
   - The conclusion (carry does not predict P&L) stands.
   - "The market prices the seasonal path" is an interpretation of it. Low power is the alternative: MTM std is 78bp against a carry std of 45bp at 1m.
6. **Mislabelled disclosure.** RESULTS §6 says "Core-model selection used the full sample in one place: the robust error scale". It was the *error-band rule* (median-absolute vs RMS scale) that was chosen after seeing the full sample (DECISIONS #7), not core-model selection. The README's "error bands use only past months" is true of the computation but reads as contradicting this.
7. **Numbering.** RESULTS has a "§5b". The same backtest is "section 6" on the dashboard.

## 3. Wrong conventions or numbers

No market convention is wrong as far as I can see. These numbers are wrong or not like-for-like:

| # | Where | Claim | What the outputs say | Severity |
|---|---|---|---|---|
| 1 | DESK_NOTE RV trade | Jan-31 +3.0 rich, Jan-33 −0.9 cheap, "entry spread 4.2bp" | +3.0/−0.9 come from `rv_table.csv`, the **3m-forward** basis, and give a spread of **3.9bp**. The 4.2bp and its 67-day mean 1.4 / σ 0.85 come from `rv_history.csv`, the **spot-adjusted** basis, where the residuals are +2.8/−1.4. The note mixes bases. The σ also includes today's point: ex-today mean 1.35, σ 0.78, z ≈ 3.6. | High: first number a trader re-derives |
| 2 | DESK_NOTE carry | 10y legs listed as summing to −10.0 | The +6.0bp flat-BE accrual leg is omitted | High |
| 3 | README, RESULTS §1 | NSA level RMSE: top-down 0.149% vs bottom-up 0.175% | Top-down is scored on **128** months and bottom-up on **132**. The 4 missing months are Januaries (2016, 2018, 2025, 2026), where `project_factor` returns NaN, and January is the most seasonal month. Like-for-like on 128 months, bottom-up is **0.158%**. Top-down still wins, by 0.009 rather than 0.026. | Medium: the method choice survives, the claim doesn't |
| 4 | DESK_NOTE, dashboard | "90% range 334.40–335.56" | The normal bands are mis-calibrated: headline 68% bands cover 75% and 90% bands cover 83% (`nowcast_eval_summary.csv`). The distribution is fat-tailed, so the 90% range is a ~83% range historically. | Medium |
| 5 | README table | Core nowcast 0.150 in **bold** | AR(1) is also 0.150 (0.1496 vs 0.1499, DM p=0.81). Bolding a tie is an overclaim, contradicted two lines later. | Low/medium |
| 6 | README | "Core error is dominated by used cars" | RESULTS says "largest source". Squared-error contributions of 0.092pp out of 0.150pp do not make it "dominated". | Low |
| 7 | Dashboard table | DM "p=0.00" | Should be p<0.001 (5.9e-5, 1.6e-5). Code change in `src/viz.py`. | Low |

The rest checks out:
- headline/core RMSE, hit rates, Brier and DM stats;
- regime RMSEs;
- 10y carry total and flat;
- the reference CPI −0.48%;
- RV backtest gross − cost = net;
- seasonal-strategy gross − cost = net in all 6 rows;
- the target/stop $ (2.8bp and 1.8bp × $10k);
- hedge ratio 21.3/16.7 = 1.28;
- net short $7.7mm, so +0.1% NSA costs about $8k;
- release dates: Wed 13 Jan 2027, Thu 11 Feb 2027.

## 4. Top 5 fixes, ranked by impact on a recruiter

| Rank | Fix | Why it matters to a recruiter | Type |
|---|---|---|---|
| 1 | **Fix the desk-note arithmetic:** quote the RV residuals on one basis (4.2bp = +2.8 − (−1.4) spot-adjusted) and add the +6.0bp breakeven-accrual leg to the carry list. Also state carry units. | The desk note is what a trader actually reads, and they will check the sums. Two non-adding numbers undo the credibility built by the 9,419-for-9,419 index-ratio match. | Docs: **done** |
| 2 | **Decide what to do with PLAN.md, PROGRESS.md and RESUME.md at the top level.** Move them out of the repo or into a `docs/process/` folder, and keep SELF_REVIEW, DECISIONS and LEARNING linked from the README. | Timeboxes, "subagents" and CV bullets at the root reframe the project as "generated", whatever the truth. That is the first impression for a non-technical screener. | Repo hygiene: **left for the owner** (it is your call what to publish) |
| 3 | **Tighten the README top section:** un-bold the core tie, give a one-line "what didn't work" summary (RV loses after costs; seasonal carry does not monetise; core ties AR(1)), add the seasonal-strategy result, and explain 131 months. | Recruiters read the first screen only. Leading with honest negatives is a differentiator, and right now they are buried in RESULTS. | Docs: **done** |
| 4 | **Make the NSA evaluation like-for-like** (0.149% vs 0.158% on the same 128 months) and disclose the missing Januaries. Then fix the January seasonal-factor projection gap in code. | NSA is "the number TIPS accrue on", the project's core pitch, and January drives the 3-month carry call. A desk interviewer who finds the gap will assume others. | Docs: **done**. Code fix (`seasonals.project_factor` for January targets): **not done** |
| 5 | **Disclose band calibration** (68%→75%, 90%→83%, fat tails) wherever a "90% range" is quoted. Later, switch to a Student-t or an empirical-quantile band, and print p<0.001 on the dashboard. Also commit a small public-domain Treasury index-ratio fixture so CI runs the exactness test. | Probabilistic calls are only credible if calibration is shown; it is already measured, just not surfaced. | Docs: **done**. Code (bands, `viz.py` p-value format, CI fixture): **not done** |

Smaller documentation fixes also made:
- RESULTS §5b finding 3 now presents slope −1 and zero correlation as one fact;
- the RESULTS §6 disclosure wording is corrected;
- 131 months is explained in RESULTS.

## 5. Not changed (code or a decision for the owner)

- `src/seasonals.py` / `src/evaluate.py`: the NaN projected seasonal factor for 4 January targets.
- `src/evaluate.py`: the normal bucket distribution, which is fat-tailed in practice.
- `src/viz.py`:
  - "p=0.00" formatting;
  - the dashboard does not state the 131-month explanation or the band calibration caveat;
  - section numbering vs RESULTS.
- The RV z-score includes the current observation in its own mean/σ (`rv_history`-based signal). This is minor, but worth excluding.
- CI: no committed fixture for the index-ratio exactness test.
- Top-level `PLAN.md`, `PROGRESS.md` and `RESUME.md`: whether to keep them public is the owner's decision.
