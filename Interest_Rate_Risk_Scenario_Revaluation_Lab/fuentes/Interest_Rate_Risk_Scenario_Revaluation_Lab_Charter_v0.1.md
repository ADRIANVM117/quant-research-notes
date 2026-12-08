# Interest Rate Risk & Scenario Revaluation Lab

**Research charter — v0.1 | 7 December 2026**

**Status:** Scope defined / not yet implemented. **Nature:** independent educational and empirical quantitative research. **Currency:** USD. **Focus:** nominal US Treasury zero-coupon curve as a model input, fixed-coupon synthetic USD bonds; not a live dealing-desk pricer.

## 1. Why this project exists

My scenario-based portfolio construction engine already supports portfolio analyses based on joint return scenarios, probability updates (Entropy Pooling), constraints, risk budgets and CVaR. Those outputs quantify portfolio risk but need not identify the economic exposures that produce it. This lab researches how changes in the *term structure of interest rates* translate into the prices and scenario P&L of fixed-income instruments, whether scalar DV01 masks tenor concentrations, and how much error first-order sensitivities introduce relative to complete repricing. It is an **independent prototype** and a **possible future risk-diagnostics component** for my Quant Desk, not an existing deployed integration.

## 2. Core research question

**How well do aggregate DV01 and key-rate DV01 explain the model-implied P&L of a fixed-income portfolio under observed and stylized non-parallel yield-curve changes, relative to full model repricing?**

Subquestions:
1. When is linear DV01 an adequate approximation?
2. What additional tenor-risk information does key-rate DV01 reveal?
3. How do approximation errors depend on shock magnitude, curve shape and instrument maturity?
4. Does a second-order convexity correction materially reduce those errors?

**Testable expectation, not a claimed result:** under non-parallel shocks, key-rate DV01 is often a more informative first-order approximation than a single parallel-curve DV01; under sufficiently large shocks, full repricing will reveal curvature effects even for a well-specified key-rate sensitivity model. Examine counterexamples and failure cases.

## 3. V1 frozen scope

- **Real market input:** historical US nominal Treasury zero-coupon yield-curve estimates from the Federal Reserve's nominal yield curve project; record retrieval time, source version/vintage, units, availability and methodological disclaimers. Start from 2018-01-02 and freeze the latest fully available cut-off when downloading. Data are **fitted research estimates**, not executable market quotes or an OIS discount curve.
- **Portfolio:** three **synthetic**, non-callable, fixed-coupon, bullet bonds of 2, 5 and 10 years. Initially use annual coupons, a fixed coupon rate of 5% and identical conventions, with fixed cash-flow dates for the one-date scenario exercise; explicitly document synthetic assumptions. Equalize **initial market values** (e.g., USD 100,000 allocated per bond), not face amounts.
- **Valuation conventions:** freeze coupon frequency, day count, cash-flow dates, compounding convention, yield interpretation, interpolation of rates or log-discount factors, dirty/clean price handling and any accrued-interest assumptions. Do not silently apply annual spot-rate discounting if the source uses a different yield convention. Where data lack these details, choose a consistent **explicitly synthetic** convention.
- **Shocks:** (a) parallel +/- 1, 10, 25, 50 and 100 bp; (b) controlled steepening, flattening and hump scenarios; (c) *historically observed changes in the fitted yield curve* at a predeclared horizon (start with 1-day). Freeze the instrument cash flows and valuation date when doing *instantaneous shock comparisons*, to isolate curve effects. Distinguish this from true between-date valuation with carry and roll-down.
- **Methods:** full discount-factor-based repricing (benchmark within the model); scalar parallel zero-curve DV01 with explicitly specified scalar shock proxy; node/bucket key-rate DV01 with a documented and reproducible bump/interpolation definition; parallel second-order convexity as a diagnostic, not a universal remedy for multi-node curvature.
- **Outputs:** dollar P&L and percent of starting portfolio value, signed sensitivities and their bp conventions, errors vs full revaluation by shock type/magnitude/date, tenor contributions and validation results.

## 4. V1 explicitly out of scope

- Pricing actual identified Treasury CUSIPs with bid/ask, liquidity, settlement conventions or issue-specific market price reconciliation.
- Bootstrapping a tradable OIS or swap curve, calibrating Hull-White, swaptions or credit derivatives.
- Trading signals, alpha predictions, portfolio optimization or portfolio weights changed in response to shocks.
- Automated execution, live IBKR integration, replication of TLT/IEF/SHY ETF NAVs from a synthetic bond model.
- Entropy Pooling views on interest rates in V1. This is a future extension **only after** risk-factor-to-asset scenario mappings are validated.

## 5. Three notebooks and verification gates

### 01 — Bond Pricing & Yield Curves
- Inspect input curve coverage, units, tenors, missing sessions and version information.
- Specify instruments, cash flows and discount factors; implement price from one as-of curve.
- Validate zero-coupon bond vs discount factor, monotonicity of positive fixed-payment bond values vs an upward parallel rate shock, dates/units and clean/dirty consistency under conventions.
- **Gate 01:** price and cash-flow checks pass; every assumption documented; no unexplained missing or invalid curve entries for the selected test dates.

### 02 — DV01, Convexity & Key Rate Risk
- Compute and compare YTM modified-duration DV01 and *zero-curve* parallel DV01 without assuming they are identical.
- Compare central finite differences at 0.5, 1, 2 bp; define sign and reporting consistently.
- Build and document node-specific key-rate bumps; test bucket aggregation for the chosen interpolation and bump basis.
- **Gate 02:** FD sensitivities stabilize under shrinking bumps to a documented tolerance (initial engineering target: <1% discrepancy across a sensible bump-size range); bucket/parallel reconciliation explained, not forced if bump bases differ.

### 03 — Curve Shocks & Portfolio Revaluation
- Equal-market-value portfolio (2, 5, 10-year synthetic bonds).
- Evaluate aggregate DV01, key-rate DV01 and full repricing; add convexity where informative.
- Test stylized shocks and historical **curve-difference scenarios** without look-ahead. Define an unambiguous scalar shock mapping for aggregate DV01; do not pretend one scalar describes every non-parallel movement.
- Quantify absolute error, relative error (only where full-repricing P&L is not near zero), sign errors, error distribution, tenor contributions and case studies.
- **Gate 03:** reproducible run, auditable tables and figures, at least one clear example illustrating when a first-order method is adequate and at least one where it is not (if data support it); state limitations rather than manufacturing outcomes.

## 6. Mathematical definitions (to be frozen in notebook 01)

At a valuation date, with cash flows CF_i at maturities tau_i and discount curve D(tau):

`P = sum_i CF_i * D(tau_i)`.

Define signed sensitivity per 1 bp of an *upward* shift to the specified zero-curve bump:

`S_1bp = [P(curve + 1bp) - P(curve - 1bp)] / 2`.

For fixed positive coupons this is typically negative. Report magnitude `DV01_loss = -S_1bp` separately to avoid sign ambiguity. For a parallel move of `k` basis points, `Delta P_linear = k * S_1bp`.

For a node-dependent shock vector Delta_z in basis points and signed bucket sensitivities s_j in USD/bp:

`Delta P_bucket = sum_j s_j * Delta_z_j`.

Reference within the model: `Delta P_full = P(curve + shock) - P(curve)` holding cash flows/date fixed. Use `error = Delta P_approx - Delta P_full` consistently. Do not call this model-implied instantaneous scenario change an *observed realized trading P&L*.

## 7. Quality and scientific integrity

- Source data and transformed curves are immutable or versioned; preserve as-of dates, tenor definitions and units.
- Set conventions **before** running the final scenario comparison; any adjustments should be documented.
- Keep time order when choosing historical shocks; compute risk at date t only from information available at t, avoid using future yields to construct exposures.
- Conduct controlled sensitivity tests for bump size, shock magnitude and interpolation.
- Where denominator P&L approaches zero, do not report misleading percent errors; use absolute errors in USD or bp-of-NAV.
- Clarify that market data are historical **fitted Treasury yields**, whereas instruments and resulting scenario bond P&Ls are **synthetic/model-implied**.
- Look for cases in which the hypothesis fails, not just confirming examples.

## 8. Desk relevance, boundaries, and interview positioning

**Current engine:** joint return scenarios, Entropy Pooling, CVaR and portfolio diagnostics. **New research:** rate curves -> explicit cash-flow pricing -> DV01/KRD/convexity -> scenario price changes -> tenor-risk attribution. This is not yet a trading module. A later integration could expose an interest-rate-risk diagnostics interface, but it must be designed according to the instruments actually held. A bond ETF cannot be valued as a single synthetic bond: underlying holdings, duration exposures, credit/liquidity and ETF pricing effects matter.

**Interview explanation (only after completing work):** I identified the lack of explicit term-structure risk attribution in my independent portfolio research, so I built a fixed-income pricing and risk lab using historical Treasury curves and synthetic bonds. I tested how rate shocks translate into portfolio values, whether aggregate DV01 hides maturity concentrations, and when key-rate sensitivities fail compared with full repricing. This is research-grade work, not professional swap pricing or live desk risk infrastructure.

## 9. Exit conditions / deliverables

- Three Spanish-explanatory, end-to-end reproducible notebooks with independent Python functions where reuse is justified.
- Frozen data snapshot with provenance and input validation reports.
- Results table comparing linear DV01, bucketed DV01, convexity supplement and full revaluation by scenario.
- Risk-by-maturity visualization and approximation-error diagnostics.
- README containing question, methodology, evidence, failure modes, assumptions and practical relevance; optional public portfolio write-up only after review.
- No claims of economic superiority, alpha or deployment without corresponding evidence.

## 10. References

- Federal Reserve Nominal Yield Curve: https://www.federalreserve.gov/data/nominal-yield-curve.htm
- OpenGamma Strata risk-measure definitions: https://strata.opengamma.io/apidocs/com/opengamma/strata/measure/Measures.html

**Next action:** Notebook 01, session 00: freeze pricing conventions, curve source/schema and portfolio contract, then implement and test the single-bond cash-flow identity before progressing to three bonds.
