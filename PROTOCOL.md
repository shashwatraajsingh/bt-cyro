# Research protocol and limits

## 1. District yield and simulated source provenance

```text
Versioned historical extract -> Validate district-year keys and units -> Chronological split
  Train (1990–2010) -> Fit imputation/scaling + simulate batch label errors
                    -> Fixed Ridge with 4 weighting arms + same-input persistence
  Validation (2011–2012) -> Report only, no tuning in this implementation
  Test (2013–2015) -> Unchanged features/labels -> Paired errors, retained coverage, year slices
```

- Target is reported rice yield in kg/ha, not yield recomputed from area and production. Raw extract values are the observational comparator, not presumed ground truth. Identifiers use the source state and district codes. Weather uses observed June–September seasonal means and a year feature. Crop area and production are excluded from the model because those same-year fields reveal the target.
- Design parameters are fixed in code, not selected from the 2013–2015 output. Training is frozen before 2011; no updating with 2011–2014 yield. The preprocessor fits on training only, with training median imputation and flags for missing weather; unseen categories are ignored. The fixed Ridge has alpha 20 and four identical feature/label inputs per paired seed, with differences only in weights. A separate last-known district baseline uses the same input labels (state median and pooled median as fallbacks).
- A synthetic reporting batch is a state × two-calendar-year bucket. Entire batches receive a shared multiplier with uniformly sampled magnitude 25–55% and random direction. Full batches can overshoot a requested fraction; report the actual fraction. Flag probability is 0.75 for selected batches and 0.15 otherwise. These are **not real calibrated probabilities**. A future validation should use reporting metadata independent of observed target error and test weaker flags, uncorrelated flags, geographically alternative groupings, and more seeds. Do not infer actual government source identities from state names.
- Missing-weather rows get half weight in quality variants. Simulated flagged rows receive a further 0.25 multiplier; the shuffled control preserves the weight distribution within weather-quality strata. Total weight is normalized before fitting, so regularization scale is comparable. All weights remain positive, so these regressors retain all training rows; compare against targeted exclusion separately once field provenance exists.
- Report n, MAE, RMSE, signed bias, and per-year metrics. The paired comparison is provenance minus quality MAE on the same seeds. Seed min/max is descriptive, not a confidence interval. No task data were omitted just because prediction was poor.
- The dataset is an unbalanced historical release, not an as-of archival feed. The 2014 Andhra Pradesh/Telangana boundary change falls inside the holdout. No crosswalk is silently inferred; state/district keys remain as recorded. Check district coverage and rerun without boundary-affected districts before making regional claims. The seasonal extract cannot resolve weather reporting delays at 3/7/14 days. A timing experiment requires dated historical snapshots and explicit issue dates, or separate clearly labeled simulated-lag windows.

## 2. Data integrity and temporal trust

```text
File bytes -> SHA-256 -> Scoped manifest with version, time and predecessor -> Ed25519 signature
                                                                      |
Verifier <- independently fetched/pinned key and current checkpoint <- separate trust path
Verifier -> validate signature + bytes + freshness + ordered versions -> accept or reject
```

A verifier holding only a correct public key can catch edits to a signed payload. It cannot reject a previously valid release just because it is old by version, or detect someone submitting false readings before signing. The freshness/version arm has a separately known minimum version. The history arm validates the chain of manifests and compares with a trusted current head; it can distinguish a same-version fork if the verifier already knows the independent head. In this repository the chain snapshots are files and independent distribution is a deployment requirement, not an infrastructure claim or consensus protocol.

The controlled demo holds a predictor/fallback fixed on three synthetic rows and tests clean, changed after signing, valid older release, and wrong before signing. It reports suspicious-case detection, clean false rejection, accepted-row coverage, trial median time, and downstream MAE against synthetic truth. On rejection it explicitly falls back to a known earlier snapshot. It is possible to reject corrupted data yet have worse fallback error than with a newer clean source; keep acceptance and prediction metrics separate.

## 3. Resource allocation

The toy score for a stage is `importance × (1 − (unmet_demand / demand)^2)`. Effective rain offsets demand. The solver uses dynamic programming over total used water and chooses stage allocations in equal-size steps subject to total budget, stage limits, and useful demand. The equal comparison distributes the same available steps in round-robin order under the same caps. The model omits soil storage, rainfall uncertainty, conveyance loss, and longitudinal crop dynamics.

Validate the decision-support scope before field use. [FAO AquaCrop](https://www.fao.org/aquacrop/overview/en) is a process-based candidate for an independent follow-on scenario, not something executed in this prototype. A calibrated evaluation would need locality-specific soil, weather, management assumptions, and field observations or an explicitly model-only comparison.
