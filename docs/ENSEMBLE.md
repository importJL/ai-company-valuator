# VALOR — Ensemble (Part B mapping)

This document maps **Part B of the PRD** onto the code, formula by formula, so a reviewer can
check the implementation against the specification without reading the source.

| Part B | Code | File |
|---|---|---|
| B1 Valuation Brief | `ValuationBrief` | `app/schemas/brief.py` |
| B2.1 hard gates | `hard_gate_reason` | `app/ensemble/gating.py` |
| B2.2 applicability `a_m` | `applicability` | `app/ensemble/gating.py` |
| B2.3 equity bridge | `to_equity` | `app/engines/bridge.py` |
| B3 data quality `q_m` | `data_quality` | `app/ensemble/quality.py` |
| B4 reliability `s_m` | `reliability`, `diagnostics_penalties` | `app/ensemble/reliability.py` |
| B5 winsorisation | `winsorize_log` | `app/ensemble/outliers.py` |
| B6 pooling | `linear_pool`, `geometric_pool`, `bma_mixture_quantiles`, `choose_engine` | `app/ensemble/pooling.py` |
| B7 reconciliation | `reconcile` (inside `holistic_valuation`) | `app/ensemble/reconciler.py` |
| B8 confidence & narrative | `confidence`, `build_narrative` | `app/ensemble/confidence.py`, `app/ensemble/narrative.py` |
| B9 calibration | `evaluate` | `app/backtest/metrics.py` |
| B10 end-to-end | `holistic_valuation` | `app/ensemble/reconciler.py` |

---

## Stage 0 — normalisation (B2.3)

```python
def to_equity(brief, bridge):
    if brief.value_basis == "enterprise":
        point = brief.point - bridge.net_debt_p50 - bridge.minority + bridge.non_operating
        q = {k: v - bridge.net_debt_q[k] - bridge.minority + bridge.non_operating for k, v in brief.quantiles.items()}
    elif brief.value_basis == "per_share":
        point, q = brief.point * bridge.diluted_shares, {k: v * bridge.diluted_shares for k, v in brief.quantiles.items()}
    else:
        point, q = brief.point, dict(brief.quantiles)
```

**Implemented, and extended.** The PRD's formula lists net debt, minority interest and
non-operating assets. FR-2.5 adds **preferred** and **contingent liabilities**:

```
EV − net debt − minority interest − preferred + non-operating assets − contingent liabilities
```

Each bridge component is *distributional* (`BridgeComponent.quantiles`), so the bridge is
applied to every quantile rather than to a single point. The per-share conversion happens
last, using the fully diluted share count (FR-2.6: treasury-stock method + convertible and
SAFE conversion modelling).

---

## Stage 1 — applicability gating (B2.1, B2.2)

**Hard gates** exclude a method and always record a reason:

| Gate | Reason text |
|---|---|
| Negative / non-normalised earnings | `hard gate: negative and non-normalised earnings` |
| `g ≥ WACC` | `hard gate: terminal growth is not below the discount rate` |
| Pre-revenue without a forecast | `hard gate: pre-revenue with no forecast — DCF, RIM and multiples are not applicable` |
| Financial firms | `hard gate: financial firm — capital is inventory, FCFF/WACC DCF is not applicable` |
| Distressed | `hard gate: distressed company — going-concern methods are down-weighted` |

**Applicability** is the PRD's formula verbatim:

```python
a_m = LIFECYCLE_PRIOR[stage][family] * sector_adjustment(method, sector) * asset_intensity_adjustment(method, company)
```

`LIFECYCLE_PRIOR` is copied from the PRD (six stages × families). The sector adjustment is a
multiplicative nudge per family (e.g. Technology market methods ×1.1, Financial cost methods
×0.6); asset intensity is derived from `total_assets / revenue`.

---

## Stage 2 — data quality (B3)

```python
return np.prod([f_filing, f_forecast, f_market, f_staleness, f_prov]) ** (1/5)
```

Implemented with the PRD's factor tables: filing quality (1.0 / 0.7 / 0.4), forecast source
(1.0 / 0.85 / 0.55 / 0.2), peer count (<3 → 0.15, <6 → 0.6, else 1.0), staleness
(`1 − days/365`) and provenance verification (1.0 / 0.6).

---

## Stage 3 — reliability and penalties (B4)

```python
s_m = α·ln(a_m) + β·ln(q_m) + γ·ln(h_m) − Σ π_k      # α=1.0, β=0.8, γ=0.6, h=0.7 default
w_m = exp(γ_w·s_m) / Σ exp(γ_w·s_j)                   # γ_w = 1.5
```

Penalty table (B4.2) implemented exactly:

| Diagnostic | Penalty | Threshold |
|---|---|---|
| TV share of EV | 0.35 | > 80 % |
| Implied exit multiple | 0.25 | outside [0.5×, 2×] the peer median |
| Implied `g` | 0.30 | > 1.5 × nominal GDP growth |
| Dispersion (P90/P10) | 0.20 | > 10× |
| Assumption deviation from the sector default | 0.15 | > 2σ |
| Manual overrides on > 2 inputs | 0.20 | — |

`γ_w` is a parameter of `softmax_weights`, so the backtest can tune it (B9).

---

## Stage 4 — outliers (B5)

```python
x = np.log(np.maximum(values, 1e-9))
med = weighted_median(x, w)
mad = weighted_median(np.abs(x - med), w) * 1.4826
return np.exp(np.clip(x, med - k*mad, med + k*mad))      # k = 1.5
```

**Shrink, never delete.** The winsorisation report is attached to the ensemble diagnostics so
the audit trail shows which methods were pulled in and by how much.

---

## Stage 5 — pooling (B6)

| Engine | Function | Notes |
|---|---|---|
| 1 · linear opinion pool | `linear_pool` | quantile-by-quantile average; preserves the football-field geometry; understates tails |
| 2 · log-space geometric pool | `geometric_pool` | `V = Π V_m^{w_m}`; used for multiple-based briefs where an arithmetic mean is biased upward |
| 3 · Bayesian Model Averaging | `bma_weights` + `bma_mixture_quantiles` | posterior weights `∝ π_m·L_m`; the interval is the **mixture of lognormals** fitted to each brief's quantiles — this is what makes disagreement widen the interval |
| 4 · stacking | `choose_engine` → `stacking` | requires ≥ 200 labelled outcomes; the feature builder is `build_meta_features` (per-method log value, dispersion, quality vector, sector one-hot, log revenue, lifecycle, TV share, leverage). **If no validated meta-learner is available the engine falls back to BMA and says so in the diagnostics** (B12 principle 5). |

**Engine selection** is the PRD's `choose_engine` verbatim:

```python
if n_labeled >= 200 and cv_score_ok:      return "stacking"
if dispersion > 0.5 and len(briefs) >= 4:  return "bma"
if all(b.family == "market" for b in briefs): return "geometric"
return "linear_pool"
```

---

## Stage 6 — reconciliation (B7)

```python
point = agg["weighted_median"]          # robust to one method blowing up
p10, p50, p90 = bma_quantiles(...)      # the mixture, not the point
```

The four aggregates are reported alongside: weighted mean, weighted median, geometric mean
and — only when every method is multiple-based — the harmonic mean (the theoretically correct
aggregator for P/E).

---

## Stage 7 — confidence and disagreement (B8)

```python
score = (clip(1 - D/ln 3)^0.4 · clip(N_eff/4)^0.2 · C_data^0.2 · C_cons^0.2)
```

| Factor | Implementation |
|---|---|
| `D` | weighted standard deviation of the log values around the consensus point |
| `N_eff` | Hill number `1/Σw²` |
| `C_data` | weighted mean of the data-quality scores |
| `C_cons` | consensus of the P25–P75 intervals |

> **Deviation, documented.** The PRD defines `C_cons` as *"consensus: overlap of P25–P75
> intervals"*. A strict intersection-over-union collapses to zero as soon as one method
> disagrees — and the PRD's own worked example (§B11) contains exactly that case: the cost
> approach at 1.05B against a DCF at 1.78B, with a reported confidence of **0.71**. The
> implementation therefore measures the consensus as the **weighted share of methods whose
> P25–P75 interval contains the consensus point**, and still reports the raw
> intersection-over-union as the diagnostic `C_iou`.

Bands: ≥0.75 High · 0.55–0.74 Moderate · 0.35–0.54 Low · <0.35 Indicative only.

---

## Stage 8 — narrative (B8)

Deterministic, built from the top-3 weighted methods and their pairwise log-differences:

> *"Consensus centres on $1.68B equity value. DCF (weight 0.41) exceeds trading comps (0.28)
> by 38%, driven by terminal growth of 3.1% vs peer-implied 1.8%."*

The same generator adds the leading family, the confidence band and the list of excluded
methods, so a reader always sees that something was left out and why.

---

## Stage 9 — calibration (B9)

`app/backtest/metrics.py` computes MAPE, pinball loss at 10 % and 90 %, `coverage_80`,
`sharpness` and `skill_vs_best_single = 1 − MAPE_ensemble / min(MAPE_single)`.

**Acceptance gate (AC-3):** the ensemble is accepted only when `skill_vs_best_single ≥ 0.15`
**and** `0.75 ≤ coverage_80 ≤ 0.85`. Otherwise the notes tell the reader that the engine
falls back to the transparent linear pool (B12 principle 5). Isotonic recalibration of the
intervals is the P4 follow-up.

---

## Part B worked example (B11) as a fixture

The §B11 table — DCF 1.42/1.78/2.21B at weight 0.34, RIM 1.51/1.72/1.95B at 0.18, comps
1.20/1.55/1.90B at 0.27, precedents 1.65/1.92/2.30B at 0.11, replacement cost
0.90/1.05/1.20B at 0.10, DDM and VC excluded — is the reference for the ensemble's
behaviour. The live demo reproduces its *shape*: a Moderate confidence band (~0.70), a
consensus band wider than any single method's range, and two visible exclusions with their
reasons.

---

## Design principles (B12) and where they live

| Principle | Where it is enforced | Test |
|---|---|---|
| 1 · No silent exclusions | `apply_gates` collects reasons; the UI table lists them | `test_reconciler_reports_exclusions_with_reasons` |
| 2 · Shrink, don't delete | `winsorize_log` | `test_winsorization_shrinks_but_keeps_every_method` |
| 3 · Disagreement is uncertainty | `bma_mixture_quantiles` | `test_bma_mixture_widens_when_methods_disagree` |
| 4 · Point ≠ interval machinery | weighted median for the point, mixture for the range | `test_reconciler_*` |
| 5 · Calibration over elegance | the backtest gate and the stacking fallback | `test_backtest_reports_the_b9_metrics` |
| 6 · Determinism | seeded RNG, pinned versions, hash-stamped datasets | `test_valuation_is_reproducible_for_the_same_inputs`, `test_reconciler_is_deterministic` |
