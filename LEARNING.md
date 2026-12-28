# LEARNING: how this project works, in plain English

Each section has: what it is, why it matters, the formula written out plainly, the pitfalls, a one-line summary, and three multiple-choice questions. Answers are at the bottom. Part 3 explains the seasonal carry strategy without code and ends with ten interview questions.

---

## Part 1: The market ideas

### 1.1 What a TIPS is

**What.** A Treasury Inflation-Protected Security is a Treasury bond whose principal grows with US consumer prices (CPI-U).
**How.** Your principal is the original face value times an *index ratio*:

    adjusted principal = face value x index ratio
    index ratio        = reference CPI today / reference CPI on the bond's dated date

The coupon rate is fixed, but it is paid on the adjusted principal, so coupons grow with inflation too.
**Deflation floor.** At maturity you get back the larger of the adjusted principal and the original face value. Coupons have no floor.

**Summary:** a TIPS pays a fixed *real* coupon on a principal that is scaled up by CPI.

Q1. A TIPS with face 100 and index ratio 1.25 has an adjusted principal of:
 a) 100  b) 125  c) 80  d) 1.25

Q2. If CPI falls so the index ratio is 0.97 at maturity, the bond repays:
 a) 97  b) 100  c) 103  d) nothing

Q3. Does the deflation floor apply to coupons?
 a) yes, always  b) only the last coupon  c) no, only the final principal  d) only for 30-year bonds

---

### 1.2 The 3-month indexation lag

**What.** The CPI for a month is published in the middle of the *next* month. So TIPS use CPI from **three months earlier**, smoothed by day.
**Formula** (for a date in month m, on day d, with D days in month m):

    reference CPI = CPI[m-3] + (d - 1) / D x (CPI[m-2] - CPI[m-3])

On 1 April the reference CPI is exactly January's CPI. During April it slides towards February's CPI.
**Rounding.** Treasury truncates to 6 decimals, then rounds to 5 (`tips_math.treasury_round`).
**Why it matters.** The inflation a TIPS earns between today and two months from now is *already known* (it is in published CPI prints). A desk can see "locked" carry in advance.
**Pitfall.** People often lag by 2 months or forget the "minus 1" in (d - 1).

**Summary:** today's TIPS accrual uses CPI from 2 to 3 months ago, interpolated by day.

Q1. The reference CPI on 1 July uses:
 a) June CPI  b) April CPI  c) March CPI  d) May CPI

Q2. On 16 April (April has 30 days) the weight on February CPI is:
 a) 16/30  b) 15/30  c) 1/2 of a month ahead  d) zero

Q3. Why can the next month's TIPS carry be known today?
 a) Treasury announces it  b) it depends on CPI prints already published  c) it is always zero  d) it uses SA CPI

---

### 1.3 NSA vs SA CPI

**What.** NSA = not seasonally adjusted: the raw price level. SA = seasonally adjusted: with the normal calendar pattern (spring price rises, Q4 dips) taken out.
**Link:**

    seasonal factor SF(t) = NSA index(t) / SA index(t)
    NSA change = (1 + SA change) x SF(t) / SF(t-1) - 1

**Why it matters.** Economists and headlines talk SA ("CPI rose 0.2%"), but **TIPS settle on NSA**. The same SA print can mean an NSA rise in spring and an NSA fall in December.
**Pitfall.** SA history is revised every February (new seasonal factors). NSA is never revised. A backtest that uses today's SA history is cheating.

**Summary:** forecast SA to talk to the market, NSA to price TIPS, and convert with explicit seasonal factors.

Q1. Which CPI do TIPS use?
 a) SA CPI-U  b) NSA CPI-U  c) core CPI  d) PCE

Q2. If SF(Dec) / SF(Nov) = 0.997 and SA rises 0.1%, NSA changes by about:
 a) +0.4%  b) +0.1%  c) -0.2%  d) 0%

Q3. Which series gets revised every February?
 a) NSA  b) SA  c) both  d) neither

---

### 1.4 Why seasonality fakes carry

**Carry** is what you earn holding a bond if nothing moves (yields unchanged).
**What.** A TIPS earns the change in its index ratio. In Q4 and December, NSA CPI usually falls relative to trend. Three months later (because of the lag) TIPS accrue *less*, or even lose principal, for a while. In spring they accrue more.
**Example from this project (Dec 2026).** The reference CPI falls 0.48% from 15 Dec to 15 Mar. The 10-year TIPS's 3-month carry is −10.0bp on our nowcast versus +1.8bp if you assume CPI accrues at the breakeven rate. Seasonality alone is −8.1bp of that.
**Why it fakes value.** A bond that matures in a seasonally strong month, or a front-end bond over a seasonally weak window, can look rich or cheap without being mispriced. The market prices the seasonal pattern; a naive screen doesn't.

**Summary:** much of TIPS short-term carry and front-end breakeven variation is just the calendar.

Q1. In this project, the 10y TIPS's 3-month carry is negative mainly because of:
 a) a bad coupon  b) NSA seasonality in the reference CPI  c) a credit event  d) the deflation floor

Q2. A flat-breakeven carry screen assumes:
 a) CPI accrues smoothly at the breakeven rate  b) zero inflation  c) the NSA nowcast  d) the floor is worth 100

Q3. Short TIPS are hit hardest by seasonal carry in bp because:
 a) they have bigger coupons  b) the same price effect is divided by a small DV01  c) they are on the run  d) they are not indexed

---

### 1.5 How breakevens are quoted

**What.**

    breakeven = matched-maturity nominal Treasury yield - TIPS real yield

If inflation averages more than the breakeven, TIPS beat nominals.
**Matched maturity.** In this project the nominal yield is the Treasury par yield curve, interpolated to the TIPS's maturity date on the same day.
**Adjustments used here:**
- **seasonal:** rescale each cash flow by its reference-CPI seasonal factor;
- **carry:** compare both bonds 3 months forward, financed at SOFR;
- **floor:** strip the deflation floor's option value out of the TIPS price.

**Pitfall.** Raw front-end breakevens are dominated by known inflation accrual and seasonality. They are not a clean "inflation expectation".

**Summary:** breakeven = nominal minus real yield; adjust it before you call anything rich or cheap.

Q1. Nominal 4.80%, TIPS real 2.70%. The breakeven is:
 a) 7.50%  b) 2.10%  c) 1.78%  d) 2.70%

Q2. Removing the deflation floor's value from a new-issue TIPS's price makes its real yield:
 a) lower  b) higher  c) unchanged  d) negative

Q3. Why use a forward (carry-adjusted) breakeven?
 a) it is simpler  b) it puts bonds with different near-term accruals on equal footing  c) Treasury requires it  d) it removes coupons

---

## Part 2: The code, module by module

### 2.1 src/config.py and src/data/ (getting the data)

**What.**
- `config.py` holds the folder paths and loads the FRED key from `.env`, without ever printing it.
- `data/fred.py` downloads series, and **every historical version (vintage)** from ALFRED.
- `data/treasury.py` gets:
  - the list of TIPS and each bond's base CPI;
  - daily FedInvest prices (real clean prices);
  - Treasury's published index ratios.
- `data/cleveland.py` gets the Cleveland Fed's daily nowcast history.
- `data/rents.py` gets Zillow and Apartment List rents.
- `data/curves.py` gets the Treasury par curve, the Fed's GSW curves and SOFR.

**Why.** Everything downstream depends on the data being both right and *what was known at the time*.
**Pitfall.** bls.gov blocks scripts, so CPI comes from FRED, which mirrors BLS. Some series (motor vehicle insurance) are not on FRED at all.

**Summary:** download once, cache under `data/raw/`, keep every vintage.

Q1. ALFRED is useful because it stores:
 a) only the latest data  b) every past version of a series  c) bond prices  d) Treasury auctions

Q2. FedInvest prices for TIPS are:
 a) inflation-adjusted prices  b) real clean prices  c) yields  d) breakevens

Q3. Where does the code look for the FRED key?
 a) hard-coded  b) the environment or the .env file  c) GitHub secrets only  d) the dashboard

---

### 2.2 src/vintages.py (what was known when)

**What.** Builds the "real-time panel":
- for a target month T, everything known the **day before** T's CPI release;
- the first-release values used to score the nowcast.

**Rule:** a value is visible on date D if `realtime_start <= D < realtime_end`.
**Detail.** NSA CPI is never revised, so its known history is the latest data cut at the last released month. SA comes from the vintage live that day.
**Pitfall.** ALFRED vintage dates include February seasonal-revision days that are *not* CPI releases. The release calendar here is built from when each month *first appears*.

**Summary:** never let the model see data that was not public yet.

Q1. The nowcast for month T is made:
 a) on T's release day  b) the day before T's release  c) a month later  d) at the end of month T

Q2. The "actual" a nowcast is scored against is:
 a) today's revised value  b) the first release  c) the Cleveland Fed's number  d) the SA average

Q3. Why can NSA history be taken from the latest vintage?
 a) it is never revised  b) it is smaller  c) FRED requires it  d) it is seasonally adjusted

---

### 2.3 src/weights.py (how much each component counts)

**What.** CPI is a weighted average of its components, with weights called *relative importance*. BLS publishes them, but its site blocks scripts, so we **recover them from the indexes**.
**Idea.** Within a year CPI is a fixed basket, so for a parent index split exactly into children:

    parent change(t) = sum over children of  share_j(t-1) x child change_j(t)
    share_j(t)       = theta_j x (child_j(t) / child_j(base)) / (parent(t) / parent(base))

A least-squares fit over 48 months gives the theta values. Shares drift with relative prices, exactly as BLS rolls weights forward.
**Why exact partitions.** If the children cover the whole parent, the only noise is index rounding, so even smooth series like rent and OER are pinned down.
**Pitfall.** With an unobserved leftover piece, smooth components get confused with each other. The first version gave new vehicles 19% (nonsense) before switching to exact partitions.

**Summary:** the weights hide in the index arithmetic; exact partitions reveal them.

Q1. Relative importance is:
 a) a component's price level  b) its share of the CPI basket  c) its volatility  d) its seasonal factor

Q2. Why use exact partitions?
 a) fewer downloads  b) the identity holds up to rounding, so weights are well identified  c) BLS requires it  d) to remove seasonality

Q3. When a component's price rises faster than the parent, its share:
 a) falls  b) rises  c) stays fixed  d) becomes zero

---

### 2.4 src/seasonals.py (moving between SA and NSA)

**What.** Computes seasonal factors (NSA/SA), projects next month's factor, and converts changes between SA and NSA.
**Projection (both tested in real time):**

    same month:  SF(T) = SF(T-12)
    with drift:  SF(T) = SF(T-12) x SF(T-1) / SF(T-13)

Drift had the smaller factor error (0.030% vs 0.040% of the index).
**Pitfall.** BLS projects factors for the whole year each February. Using later, revised factors in a backtest would be look-ahead.

**Summary:** the seasonal factor is the exchange rate between SA and NSA.

Q1. The seasonal factor is:
 a) SA / NSA  b) NSA / SA  c) NSA - SA  d) the y/y change

Q2. To project December's factor we mainly use:
 a) November's  b) last December's  c) the average of all months  d) PCE

Q3. Why is the NSA nowcast built "top-down" (SA nowcast × projected headline factor)?
 a) it beat bottom-up NSA in the backtest  b) it is required by Treasury  c) it is faster  d) no reason

---

### 2.5 src/nowcast.py (the forecast itself)

**What.** For each of 12 components, several candidate models:
- trailing means (3/6/12/24 months);
- AR(1)s;
- gasoline vs EIA pump prices (R² 0.99);
- other energy vs heating oil and natural gas;
- airfares vs jet fuel;
- rent/OER vs Zillow and Apartment List rents 6/9/12 months back;
- prior-month PPI.

**Selection.** Each month each component uses the candidate with the lowest real-time error over the past 36 months.
**Aggregation:**

    headline change = sum over components of  weight x component change

**Core** uses a real-time choice among bottom-up, AR(1) and a 50/50 mix, because bottom-up alone lost to AR(1).
**Pitfall.** Partial months: the live December gasoline average fills the weeks not yet published with the last price.

**Summary:** many simple models, let real-time track records pick, add up with CPI weights.

Q1. The best single indicator in the project is:
 a) Zillow rents  b) EIA gasoline prices  c) PPI  d) jet fuel

Q2. Why use market rents with a 6 to 12 month lag?
 a) Zillow is late  b) BLS re-prices each rental unit every 6 months, so CPI rent moves slowly  c) rents are seasonal  d) random choice

Q3. A complex model is used for a component only when:
 a) it is newer  b) it beat the simple ones over the past 36 real-time months  c) someone overrides it  d) always

---

### 2.6 src/evaluate.py (is it any good?)

**What.** Runs the nowcast for every month since Oct 2013 in real time. Scores from Oct 2015 against:
- the Cleveland Fed;
- a random walk (last month's change);
- an AR(1).

**Metrics:**

    RMSE         = square root of the average squared error
    hit rate     = share of months where the rounded nowcast equals the rounded print
    Brier score  = sum over 0.1 buckets of (forecast probability - 1 if it happened else 0)^2
    DM test      = is the average difference in squared errors significantly different from zero?

**Probabilities.** A Student-t centred on the nowcast, fitted on the last 60 real-time errors only. The t has fatter tails than a normal, which matches how CPI surprises actually behave: with the normal, 90% bands caught only 85% of prints; with the t they catch 89%.
**Pitfall.** Choosing anything (models, scales) by looking at the whole sample is in-sample cheating. Selection here is rolling; the full-sample choices (the band method, the weight window) are disclosed in DECISIONS.md.

**Summary:** headline beats Cleveland (0.141 vs 0.157pp RMSE, marginally significant and not robust to dropping one month), core ties AR(1).

Q1. A Diebold-Mariano test compares:
 a) two forecasts' errors  b) two datasets  c) SA and NSA  d) weights

Q2. A lower Brier score means:
 a) worse probabilities  b) better probabilities  c) more months  d) higher inflation

Q3. If a 68% band contains the outcome 85% of the time, the bands are:
 a) too narrow  b) too wide  c) perfect  d) biased

---

### 2.7 src/tips_math.py (Treasury's arithmetic)

**What.** Reference CPI, index ratio, accrued interest, price ↔ real yield, DV01, deflation floor, settlement date, and the missing-CPI fallback.
**Price from yield** (semiannual, w = fraction of the coupon period left, n coupons left, c = annual coupon):

    dirty price = sum over k = 0 .. n-1 of  (100 c / 2) / (1 + y/2)^(k + w)  +  100 / (1 + y/2)^(n - 1 + w)
    clean price = dirty price - accrued
    accrued     = (100 c / 2) x days since last coupon / days in the coupon period
    settlement cash per 100 face = (clean + accrued) x index ratio

**Fallback** (used for October 2025, which BLS never published):

    CPI[M] = CPI[M-1] x (CPI[M-1] / CPI[M-13])^(1/12)   ->  325.604

**Test.** Our numbers equal Treasury's on all 9,419 published CUSIP-days.

**Summary:** get the conventions exactly right; one wrong rounding rule ruins it in front of a desk.

Q1. TIPS prices are quoted:
 a) inflation adjusted  b) in real terms, per 100 of original face  c) as yields only  d) in index points

Q2. Treasury's rounding rule for the index ratio is:
 a) round to 5  b) truncate to 6, then round to 5  c) truncate to 5  d) none

Q3. Why did October 2025 need a fallback?
 a) a holiday  b) BLS never published it (government shutdown)  c) negative CPI  d) a typo

---

### 2.8 src/carry.py (what you earn by holding)

**What.** Hold 100 face from today to a horizon, financed at SOFR, real yield unchanged.

    real carry        = (price at horizon + accrued + real coupon) x today's index ratio - today's cash price
    inflation accrual = (price + accrued) x (index ratio at horizon - index ratio today)
    financing         = - cash price x SOFR x days / 360
    carry in bp       = carry / DV01

The inflation accrual is computed three ways:
- **flat breakeven:** CPI accrues smoothly at the breakeven rate;
- **trend:** our SA nowcast, no seasonality;
- **NSA:** our NSA nowcast, the truth for TIPS.

Then:

    seasonal part = NSA - trend
    nowcast vs BE = trend - flat

**Pitfall.** The 1-month horizon (mid-January) uses only published CPI, so it is certain. The 3-month horizon depends on December and January CPI, our forecasts.

**Summary:** carry = real carry + CPI accrual − financing, with the seasonal piece shown on its own.

Q1. Financing at SOFR enters carry as:
 a) a gain  b) a cost  c) zero  d) part of the coupon

Q2. "Seasonal" carry is the difference between:
 a) NSA and SA-trend accruals  b) real and nominal  c) 1m and 3m  d) bid and ask

Q3. Carry in bp is computed by dividing money carry by:
 a) price  b) DV01  c) coupon  d) index ratio

---

### 2.9 src/rv.py (rich or cheap?)

**What.**
- Breakeven per bond vs the Treasury par curve.
- **Seasonal adjustment:** multiply each cash flow by SF_ref(payment date) / SF_ref(today) and solve for the yield again. A bond whose principal fixes in a seasonally high month gets a lower raw yield; adjusting raises it.
- **Carry adjustment:** 3-month forward real and nominal yields.
- **Floor:** a Black put on the index ratio, struck at 1, with inflation vol from 20 years of data (1.86%).
- **Fair value:** a smoothing spline through off-the-run bonds over 1.5 years. Residual = rich (+) / cheap (−).

**Pitfall.** On-the-run bonds trade rich for liquidity reasons, so they are kept out of the fit and flagged.

**Summary:** strip the calendar and the option out, then compare every bond with a smooth curve.

Q1. A positive residual (adjusted breakeven above the curve) means the TIPS is:
 a) cheap  b) rich  c) fair  d) defaulted

Q2. The deflation floor is worth most for:
 a) old bonds with an index ratio of 1.4  b) newly issued bonds with an index ratio near 1  c) all equally  d) none

Q3. Why exclude on-the-run bonds from the fit?
 a) they have no price  b) their liquidity premium would bias the curve  c) they mature soon  d) they are nominal

---

### 2.10 src/backtest_rv.py, src/viz.py, src/pipeline.py, run_all.py, update_daily.py

**What.**
- `backtest_rv.py` tests buying cheap and selling rich TIPS (DV01-neutral), with FedInvest buy/sell spreads as costs, and reports the result honestly.
- `viz.py` builds the dashboard; every title states its takeaway, computed from the numbers.
- `pipeline.py` glues the steps together.
- `run_all.py` rebuilds everything; `update_daily.py` refreshes prices and the nowcast each day.

**Pitfall.**
- A short price history and a survivorship-biased universe make any trading backtest fragile.
- Titles written by hand drift away from the numbers; computed titles cannot.

**Summary:** one command to rebuild, one to update, one page to read.

Q1. DV01-neutral means:
 a) equal face amounts  b) equal sensitivity to a 1bp real yield move  c) equal cash  d) equal coupons

Q2. What does update_daily.py NOT rerun?
 a) prices  b) the live nowcast  c) the full historical backtest  d) the dashboard

Q3. Why compute chart titles from data?
 a) speed  b) so the words cannot contradict the numbers  c) plotly requires it  d) colour

## Part 3: The seasonal carry strategy, in plain English

This part explains one experiment in the project (`src/seasonal_strategy.py`, RESULTS section 6) without any code. It is written to be copied out by hand: short sections, formulas written out in words, and a one-line summary after each section.

### 3.1 The trade

**What.** Buy a TIPS that matures in under a year and sell a nominal Treasury note that matures at about the same time. The amounts are set so that a 1bp move in yields makes or loses the same amount on each side. This is called being "long the breakeven".

**Why anyone would do it.** Over the next one to three months, the TIPS earns whatever CPI does over the months its reference CPI covers. The nominal note earns nothing from CPI. So the pair makes money if CPI accrues faster than the market's breakeven inflation rate, and loses if it accrues slower.

**Why the front end.** Near maturity, a TIPS has very little duration left, so a small difference in accrual is a large number in basis points of yield. That is where the seasonal pattern in CPI looks biggest.

**Summary:** the trade is a bet that CPI over the next few months beats the breakeven priced into short TIPS.

### 3.2 Constant-yield carry

**What it is.** Carry is what you earn by holding a position if nothing moves. "Constant-yield" means you assume the real yield of the TIPS and the yield of the nominal note are the same on the exit day as on the entry day.

**The formula, in words.**

    carry (in money) = CPI accrual on the TIPS principal
                       + coupon income on both legs
                       - cost of financing both legs at the overnight rate
    carry (in bp)    = carry in money / DV01 of the TIPS leg

For the breakeven pair the coupon and financing pieces mostly cancel, so roughly:

    carry in bp  ≈  (CPI accrual over the hold - breakeven rate x length of hold) / duration

**A worked example.** A TIPS with 6 months left (duration about 0.5). Over the next 3 months its reference CPI covers December and January, which together fall about 0.5% on a non-seasonally adjusted basis. The breakeven is 2% a year, so over 3 months it "expects" 0.5%. The difference is -0.5% - 0.5% = -1.0%. Divide by the duration of 0.5 and you get -2.0%, or **-200bp** of carry. A 1% accrual shortfall on a short bond becomes a very large yield number.

**Why it was the wrong yardstick.** The constant-yield assumption says the market will not have priced the seasonal path. But the path is not a secret. The CPI prints that set the next few months of accrual are mostly published, and the seasonal pattern repeats every year. Anyone pricing a 6-month TIPS knows December and January accrual will be weak. If the price already reflects that, then as the bond rolls through those months its yield moves and hands the carry back. Constant-yield carry then measures something that was in the price all along.

**Summary:** constant-yield carry assumes yields stand still, which is the wrong assumption when everyone can see the seasonal path coming.

### 3.3 "Carry does not predict P&L"

**The test.** For every month from October 2015 to November 2026, take the front three TIPS, each paired with a nominal note (393 pairs at the 1-month hold). For each pair, compute two numbers after the fact:

    C = the carry that actually accrued, using the real CPI prints (constant-yield carry with perfect foresight)
    P = the P&L the pair actually made at market prices

If carry drove P&L, pairs with high C should have high P.

**What we found.** The correlation between P and C is about zero: between -0.11 and +0.03 across the 9 combinations of holding period (1, 2, 3 months) and bond (1st, 2nd, 3rd shortest). Correlation runs from -1 to +1; 0 means knowing C tells you nothing about P.

**Why the slope of -1 is the same fact.** RESULTS also reports that "mark-to-market P&L regressed on carry has a slope of -1". Mark-to-market here means the P&L that is not carry:

    M = P - C

The slope of a regression of M on C is

    slope = covariance(M, C) / variance(C)

Replace M with P - C:

    covariance(P - C, C) = covariance(P, C) - variance(C)

so

    slope = covariance(P, C) / variance(C) - 1

If P and C are uncorrelated, covariance(P, C) is zero and the slope is exactly -1. Nothing new has been learned: "slope of M on C is -1" and "P is uncorrelated with C" are one statement written two ways. Presenting them as two pieces of evidence would double count.

**Summary:** carry that actually accrued had no relationship with the P&L the trade made, and the slope of -1 is just that statement rearranged.

### 3.4 Two explanations, and the evidence that separates them

**Explanation A: the market prices the seasonal path.** Short TIPS yields already embed the known accrual. When accrual is going to be weak, the TIPS is priced cheap enough that holding it through the weak months still earns a normal return. The carry is real but is paid for in the price.

**Explanation B: the test has low power.** The carry is not priced, but P&L is so noisy that the test cannot see it.

**What each predicts.** Regress P (total P&L) on C (accrued carry):

    under A: P does not depend on C, so the slope is about 0
    under B: P = C + unrelated noise, so the slope is about 1

Noise widens the uncertainty around the slope but does not move its centre. So the question is whether the estimate is far enough from 1.

**What the data say.** At the 1-month hold the slope is +0.01, and a 95% confidence interval that resamples whole months (because the three pairs in a month move together) runs from -0.22 to +0.22. The 2- and 3-month holds give similar answers (RESULTS section 6, `outputs/seasonal_carry_accuracy.csv`). A slope of 1 is far outside every interval. So the data reject B in its plain form: if the market ignored the seasonal path, we would have seen it.

**What is still open.** The interval cannot rule out partial pricing, where up to about a fifth of the carry survives. And the test shows what the market did not leave on the table, not how it priced the path. A direct test of A would look at prices rather than P&L:

    regress (raw breakeven - seasonally adjusted breakeven) on the projected seasonal carry

If A is right, raw front-end breakevens should sit below their seasonally adjusted level by about the amount of the known seasonal drag, with a slope near 1.

**Summary:** the noise argument does not survive, because an unpriced market would have produced a slope near 1 and the interval excludes it; the open questions are partial pricing and the mechanism.

### 3.5 Why CPI fixing swaps are the right comparison

**What they are.** A CPI fixing swap pays the difference between an agreed number and the actual NSA CPI index for one specific month. The agreed number is the market's price for that month's CPI print.

**Why they fix the problem.** The nowcast's job is to forecast next month's NSA CPI better than the market. The seasonal carry trade tested that only indirectly. It compared the nowcast with a constant-yield yardstick that did not predict P&L, and through bonds whose prices also move with real rates, liquidity and repo. A fixing swap isolates exactly the thing the nowcast forecasts:

    edge = nowcast of NSA CPI for month T - fixing swap price for month T

If the nowcast is right more often than the fixing when this edge is large, that is real, tradable skill. There is no duration, no financing and no seasonal pattern to strip out, because the fixing already prices the seasonal pattern in the same units the nowcast uses.

**What it needs.** Fixing quotes come from Bloomberg or dealer runs, not from free data. `data/manual/cpi_fixings.csv` is a ready template; nothing in it is filled in.

**Summary:** the honest test of a CPI nowcast is against the market's price for the same CPI print, which is what a fixing swap is.

---

## Interview questions an inflation trader might ask about this project

**1. Why does the NSA index matter more than the SA print for a TIPS desk?**
TIPS principal accrues on non-seasonally adjusted CPI-U, with a 3-month lag and daily interpolation. The headline SA m/m print moves the market on the day, but the money in the bond is the NSA index level. That is why the nowcast produces an NSA index level and a distribution around it, not just the SA number.

**2. Your 1-month carry is "locked". What does that mean, and when does it stop being true?**
The reference CPI for any date depends on the CPI from three and two months earlier. From mid-December to mid-January, the reference CPI only uses September, October and November CPI, which are all published. So the 1-month carry is known except for real yield and financing moves. It stops being locked once the horizon needs a CPI print that is not out yet. The 3-month carry to mid-March depends on December and January, so it is a forecast.

**3. How do you handle the October 2025 CPI that was never published?**
Treasury's fallback rule fills a missing CPI using the previous month and the 12-month change: CPI(Oct) = CPI(Sep) × (CPI(Sep) / CPI(Sep a year earlier))^(1/12), which gives 325.604. The code applies the same rule and reproduces every published reference CPI and index ratio, including those that depend on the missing month: 9,419 of 9,419 CUSIP-days from February 2026 to January 2027.

**4. You beat the Cleveland Fed. By how much, and should I believe it?**
Headline RMSE 0.141pp vs 0.157pp over 131 months, and the rounded print is right 40% of the time vs 32%. The Diebold-Mariano p-value is 0.045, but it is fragile: drop the single best month (June 2022) and it becomes 0.08. The edge is concentrated in 2023 to 2026. I would say "at least as good, with better rounded-print accuracy", not "better".

**5. Your headline numbers changed during the project. Why?**
A bug in how ALFRED vintages were read. ALFRED's vintage end date is inclusive and the code treated it as exclusive. In the four years when BLS revised seasonal factors on the January release day itself, the SA history known on the eve of release came back empty, and the January nowcasts ran on broken inputs. Fixing it moved headline RMSE from 0.145 to 0.141. It is now covered by a regression test.

**6. Core only ties an AR(1). Why not drop the bottom-up core model?**
Because the real-time rule effectively has. Each month it picks bottom-up, AR(1) or a 50/50 mix by trailing 36-month error, and it picked AR(1) or the mix in all but one month. The main missing input is used-car prices (Manheim), the largest single source of core error, and that data is not free.

**7. Your desk note has a TIPS pair that is "real-DV01 neutral" but still has CPI exposure. Explain.**
Matching DV01 makes the pair flat to a parallel move in real yields. It does not match the inflation-linked market value of the two legs, because they have different index ratios and prices. The pair is net short $7.6mm of index-linked value, so a +0.1% surprise in the NSA index costs about $8k. If you only want the relative value, hedge that with a CPI fixing swap for the relevant months.

**8. Why did the seasonal carry strategy lose money even with perfect foresight?**
Because carry did not predict P&L. With perfect knowledge of the next CPI print, the 1-month trade earned -0.3bp per pair before costs. The slope of P&L on carry is about zero, and its 95% interval excludes 1, so noise alone does not explain it: if the market ignored the seasonal path, the slope would be 1. The likely reason is that short TIPS yields already price most or all of that path, but I have not tested that directly, and partial pricing is still possible.

**9. How do you know the backtest has no look-ahead?**
Three ways. A perturbation test multiplies every number published after the nowcast date by 10 and checks the nowcast does not move, with a positive control showing it does move when known data change. Model selection and error bands are tested to use only earlier months. And a deliberate look-ahead experiment, feeding today's revised data, made the score worse against first prints, which is what you expect because first prints use the seasonal factors that were live at the time. CI runs the perturbation test on every push.

**10. What would you build next if you joined the desk?**
Compare the NSA nowcast with CPI fixing swaps, since that is the clean test of whether the forecast has tradable value. Then replace FedInvest end-of-day marks with dealer or BVAL prices and rerun the rich/cheap backtest, because the current residuals are the same size as the mark noise. Finally, add used-car auction data, which is the main gap in core.

---

## Answers (Parts 1 and 2)

- 1.1: b, b, c
- 1.2: c, b, b
- 1.3: b, c, b (Q2: 1.001 × 0.997 − 1 ≈ −0.2%)
- 1.4: b, a, b
- 1.5: b, b, b
- 2.1: b, b, b
- 2.2: b, b, a
- 2.3: b, b, b
- 2.4: b, b, a
- 2.5: b, b, b
- 2.6: a, b, b
- 2.7: b, b, b
- 2.8: b, a, b
- 2.9: b, b, b
- 2.10: b, c, b
