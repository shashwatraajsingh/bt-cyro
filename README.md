# BT-CYRO

A local, reproducible agriculture research prototype. It tests whether a simulated source-quality signal helps when historical district rice-yield reports are corrupted in batches, demonstrates integrity checks on published data, and includes a separate water-budget allocation demo. No paid APIs or services are required.

## Run it

Python 3.12 recommended. From the repository root:

```sh
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m btcyro all
```

Open `runs/index.html` in a browser for the report. `runs/bundle.json` has the per-seed and per-year results, integrity verdicts and timings, and allocation detail. The whole demo runs offline after installing dependencies. Run one part with `python -m btcyro benchmark`, `python -m btcyro integrity`, or `python -m btcyro irrigation --budget-mm 120`. Use `--scenario scenario.json` for custom stage assumptions.

## What is implemented

| Part | What runs | Evidence boundary |
| --- | --- | --- |
| District yield | Chronological replay on a bundled, licensed 1990–2015 historical panel; persistence baseline; four fixed-estimator arms and five paired seeds. | Historical data are real; induced corruption and provenance signals are simulated. Not a live or pre-season forecast. |
| Integrity | Ed25519 signatures over scoped, versioned manifests; SHA-256 payload checks; freshness and an independently obtained signed history snapshot. Synthetic cases and a CLI for actual files. | Integrity protects what was recorded, not underlying truth. A local file is not a decentralized ledger. |
| Resource allocation | Discrete optimization under a fixed water budget and stage caps; a capped equal split as comparator. | Illustrative utility only, not a measured crop response, AquaCrop run, or recommendation to irrigate. |

The integrity and allocation components are independent of the historical yield results. The prototype intentionally does not infer field-level irrigation schedules from district-level yield predictions.

## First full run

2013–2015 test set, 1,524 rows. Mean MAE in kg/ha, rounded. The rows at nonzero fractions use synthetically altered **training** labels; test labels are unchanged.

| Requested corruption | Persistence, same input | Ridge, unweighted | Quality only | Simulated provenance | Shuffled provenance |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0% | 512.9 | 527.0 | 527.3 | 527.2 | 528.5 |
| 10% | 538.0 | 542.8 | 543.2 | 531.2 | 545.3 |
| 25% | 605.9 | 539.2 | 539.6 | 521.5 | 542.1 |
| 40% | 648.2 | 543.5 | 544.1 | 519.2 | 545.9 |

The clean persistence baseline was better than the clean Ridge arms. At 25% requested corruption, simulated provenance reduced mean MAE by **18.0 kg/ha** vs quality-only (paired seed range −34.9 to +8.0 kg/ha). The classifier alert was **designed to carry information** about simulated corruption, so this shows a possible effect under the specified assumptions, not actual source trust, agronomic impact, a statistically established improvement, or a novelty claim. At least one seed was worse at every severity. Larger controlled contamination can make mean results non-monotonic because these are signed, clustered perturbations chosen from a small seed set.

## File integrity walkthrough

Use a local folder for generated keys, manifests, and checkpoint snapshots. The following commands are for POSIX shells:

```sh
mkdir -p audit-local
python -m btcyro.audit keygen audit-local/signing.key audit-local/verify.pub
python -m btcyro.audit publish data/rice.csv audit-local/signing.key \
  audit-local/panel-v1.json audit-local/history-v1.json --dataset rice-districts
python -m btcyro.audit verify data/rice.csv audit-local/verify.pub audit-local/panel-v1.json \
  --dataset rice-districts --trusted-checkpoint audit-local/history-v1.json
```

For version 2, supply a new payload and output paths, adding `--previous-history audit-local/history-v1.json`. In a real deployment, the verifying party must pin the public key and get the current checkpoint or minimum version from a **separate trusted channel**, not the same untrusted file server. Without that, a stale payload with a stale checkpoint can appear current. The CLI assumes a local single publisher and a trusted clock; it does not manage key rotation or protect an operator's host.

## Project map

- `btcyro/benchmark.py`: input validation, simulation, features, fitting, measurements.
- `btcyro/integrity.py` and `btcyro/audit.py`: trust model, controlled cases, actual-file CLI.
- `btcyro/irrigation.py`: budget solver; see [example scenario](examples/irrigation.json).
- `btcyro/report.py`: static, offline HTML walkthrough.
- [Protocol and limitations](PROTOCOL.md), [data identification and attribution](data/SOURCE.txt), and `tests/`.

Dataset: Mohapatra (2023), [Mendeley Data v1](https://doi.org/10.17632/ywp3y5j9vv.1), CC BY 4.0. The extract selects and renames columns, computes seasonal means from monthly weather, retains positive rice-area/yield rows, and sorts them. The original workbook and any private research material are not included.
