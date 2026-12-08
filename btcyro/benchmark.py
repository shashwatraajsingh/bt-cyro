"""One frozen post-monsoon historical replay; no test labels reach training."""
import csv
import hashlib
from dataclasses import dataclass
from pathlib import Path
import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

WEATHER = ("jun_sep_mean_monthly_tmax_c", "jun_sep_mean_monthly_tmin_c",
           "jun_sep_mean_monthly_precip_mm", "jun_sep_mean_monthly_actual_et_mm")
TARGET = "rice_yield_kg_ha"
SEEDS = (31, 67, 107, 151, 193)
FRACTIONS = (0.0, .10, .25, .40)
MODES = ("unweighted", "quality_only", "simulated_provenance", "shuffled_provenance")


@dataclass(frozen=True)
class Row:
    state: str
    district: str
    year: int
    weather: tuple
    yield_kg_ha: float


def load_panel(path):
    rows, keys = [], set()
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"state_code", "district_code", "year", TARGET, *WEATHER}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError(f"Missing columns: {sorted(required - set(reader.fieldnames or ()))}")
        for line, r in enumerate(reader, 2):
            try:
                state, district = r["state_code"].strip(), r["district_code"].strip()
                year, yield_ = int(r["year"]), float(r[TARGET])
                weather = tuple(float(r[w]) if r[w].strip() else np.nan for w in WEATHER)
                key = (state, district, year)
                if (not state or not district or key in keys or not np.isfinite(yield_) or
                    yield_ <= 0 or any(np.isinf(w) for w in weather)):
                    raise ValueError("duplicate key, missing ID, or invalid numerical value")
            except (TypeError, AttributeError, ValueError) as exc:
                raise ValueError(f"CSV line {line}: {exc}") from exc
            keys.add(key)
            rows.append(Row(state, district, year, weather, yield_))
    return sorted(rows, key=lambda r: (r.year, r.state, r.district))


def cut(rows):
    parts = tuple([r for r in rows if lo <= r.year <= hi]
                  for lo, hi in ((1990, 2010), (2011, 2012), (2013, 2015)))
    if sum(map(len, parts)) != len(rows) or not all(parts):
        raise ValueError("Expected rows in 1990–2015 and all three chronological splits.")
    return parts


def design(rows):
    # Only IDs, year, and post-monsoon weather; production and area are excluded.
    return np.array([[*r.weather, r.year, f"{r.state}:{r.district}", r.state]
                     for r in rows], dtype=object)


def target(rows):
    return np.array([r.yield_kg_ha for r in rows])


def make_design():
    return ColumnTransformer([
        ("weather_year", make_pipeline(SimpleImputer(strategy="median", add_indicator=True,
                                                       keep_empty_features=True),
                                       StandardScaler()), list(range(5))),
        ("location", OneHotEncoder(handle_unknown="ignore"), [5, 6]),
    ])


def corrupt(train, fraction, seed):
    """Synthetic reporting batches: state × 2-year block. Not real source IDs."""
    rng = np.random.default_rng(seed)
    groups = {}
    for i, row in enumerate(train):
        groups.setdefault((row.state, row.year // 2), []).append(i)
    order = sorted(groups)
    # Common order, factors and suspicion uniforms across fractions (paired severity).
    selected, directions = rng.permutation(len(order)), rng.choice([-1, 1], len(order))
    chosen = set()
    size = 0
    for j in selected:
        if size >= fraction * len(train):
            break
        chosen.add(j)
        size += len(groups[order[j]])
    y = target(train)
    touched = np.zeros(len(train), dtype=bool)
    suspicion = rng.random(len(order))
    flags = np.zeros(len(train), dtype=bool)
    strength = rng.uniform(.25, .55, len(order))
    for j, group in enumerate(order):
        idx = groups[group]
        if j in chosen:
            y[idx] *= 1 + directions[j] * strength[j]
            touched[idx] = True
        # Imperfect external alert simulated with a known relationship to truth.
        flags[idx] = suspicion[j] < (.75 if j in chosen else .15)
    return y, touched, flags, len(chosen)


def weights(train, flagged, seed):
    quality = np.array([1.0 if all(np.isfinite(r.weather)) else .5 for r in train])
    factor = np.where(flagged, .25, 1.0)
    # Shuffle provenance within structural quality strata, preserving the weight distribution.
    shuffled = factor.copy()
    rng = np.random.default_rng(seed + 5000)
    for q in np.unique(quality):
        idx = np.flatnonzero(quality == q)
        shuffled[idx] = rng.permutation(factor[idx])
    return dict(zip(MODES, (np.ones_like(quality), quality, quality * factor, quality * shuffled)))


def stats(y, prediction):
    error = prediction - y
    return {"n": len(y), "mae_kg_ha": float(np.abs(error).mean()),
            "rmse_kg_ha": float(np.sqrt(np.square(error).mean())),
            "bias_kg_ha": float(error.mean())}


def score(rows, predictions):
    y = target(rows)
    years = np.array([r.year for r in rows])
    return {**stats(y, predictions),
            "by_year": {str(year): stats(y[years == year], predictions[years == year])
                        for year in sorted(set(years))}}


def persistence(train, evaluation, labels=None):
    labels = target(train) if labels is None else labels
    recent, grouped = {}, {}
    for r, label in zip(train, labels, strict=True):
        recent[(r.state, r.district)] = label
        grouped.setdefault(r.state, []).append(label)
    states = {state: float(np.median(values)) for state, values in grouped.items()}
    overall = float(np.median(labels))
    p = np.array([recent.get((r.state, r.district), states.get(r.state, overall))
                  for r in evaluation])
    return {**score(evaluation, p),
            "district_history_n": sum((r.state, r.district) in recent for r in evaluation)}


def run(path, fractions=FRACTIONS, seeds=SEEDS):
    if not fractions or any(not 0 <= f <= 1 for f in fractions) or not seeds:
        raise ValueError("Fractions must be in [0, 1] and at least one seed is required.")
    train, validation, test = cut(load_panel(path))
    pre = make_design()
    xt = pre.fit_transform(design(train))
    xv, xe = pre.transform(design(validation)), pre.transform(design(test))
    cases, summary = [], []
    for f in fractions:
        group = []
        for seed in seeds:
            y, touched, flags, batches = corrupt(train, f, seed)
            models = {}
            for mode, w in weights(train, flags, seed).items():
                # Normalize weight mass so fixed regularization is comparable.
                model = Ridge(alpha=20.0, solver="lsqr").fit(xt, y, sample_weight=w / w.mean())
                models[mode] = {"validation": score(validation, model.predict(xv)),
                                "test": score(test, model.predict(xe)),
                                "training_nonzero_weight_n": int((w > 0).sum())}
            case = {"seed": seed, "requested_fraction": f, "actual_fraction": float(touched.mean()),
                    "affected_batches": batches, "simulated_flagged_rows": int(flags.sum()),
                    "true_flagged_rows": int((touched & flags).sum()), "models": models,
                    "same_input_persistence_test": persistence(train, test, y)}
            cases.append(case)
            group.append(case)
        row = {"requested_fraction": f,
               "mean_actual_fraction": float(np.mean([c["actual_fraction"] for c in group])),
               "mean_test_mae_kg_ha": {}, "paired_provenance_minus_quality_kg_ha": {},
               "same_input_persistence_mean_test_mae_kg_ha": float(np.mean(
                   [c["same_input_persistence_test"]["mae_kg_ha"] for c in group]))}
        for mode in MODES:
            row["mean_test_mae_kg_ha"][mode] = float(np.mean(
                [c["models"][mode]["test"]["mae_kg_ha"] for c in group]))
        differences = [c["models"]["simulated_provenance"]["test"]["mae_kg_ha"] -
                       c["models"]["quality_only"]["test"]["mae_kg_ha"] for c in group]
        row["paired_provenance_minus_quality_kg_ha"] = {
            "mean": float(np.mean(differences)), "min": min(differences), "max": max(differences)}
        summary.append(row)
    return {"kind": "historical post-monsoon hindcast; corruption and alerts simulated",
            "data_sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
            "split": dict(zip(("train", "validation", "test"), map(len, (train, validation, test)))),
            "baseline": {"validation": persistence(train, validation), "test": persistence(train, test)},
            "summary": summary, "cases": cases}
