# Workload-aware adaptive optimization of temporal interval queries

## What is included

The measured operation matches a sorted set of requested dates to stored intervals by resource and daily clock window. The original evaluations use synthetic reservations. The independent revision also uses two public calendars and constructed probes, described below. Reanalysis is offline. Only the optional acquisition script contacts the two official data APIs. The private application and its records are absent. The original six-method measurements were used for design motivation only. No outcome from the earlier paper enters these split directories or the model. The model is frozen across tests and never reads database plans or test times when selecting an action.

- `design.md` records the main design. `diagnostic_design.md` explains the secondary classification-loss and refresh comparisons. `workload.py` defines the generator, resolver, query templates and exact output recovery. `cluster.py` starts and tears down a new authenticated local database. `experiment.py` contains the six-control boundary and isolation routines inherited from the earlier study. `collect.py` is the entry point for this study. All seven controls and the live policy are checked against the independent scan in the new measured trials.
- `selector.py` builds duration-adjusted features and trains the direct cost trees. `locked.json` contains the full tree, ablations and constant control. The root `costs` are mean log slowdowns. Training and policy creation do not require a database. `verify.py` tests the gap identity, reconstructs features from request and catalog data, checks grouped splits, medians, model identity and trace agreement. `analyse.py` and `plots.py` rebuild numerical exhibits and figures. `crossref.json` stores selected bibliographic fields from Crossref. `references.json` also includes database documentation.
- `train`, `matched`, `scale`, `shift` and `transfer` each contain the table summaries, all raw timings, per-block features and time medians, settings, a boundary check and a completion record. The transfer set reuses the matched inputs on a second PostgreSQL build. Do not pool it as new independent seeds.

For a minimal example, run `python choose.py` after installing the dependencies. It uses the request-only tree and prints the chosen query template for two twelve-date batches. The example does not execute SQL. `choose` normalizes a caller's date list first. Timed experiments use dates already sorted and distinct, as provided by the service's expansion step.

## Recompute without a database

Use unoptimized Python 3.12.5 with NumPy and Matplotlib in the supplied versions. These commands run from this folder. Use fresh paths, since training refuses to replace a frozen model.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe selector.py train rebuilt.json
.\.venv\Scripts\python.exe verify.py . recomputed_checks.json
.\.venv\Scripts\python.exe analyse.py . recomputed
.\.venv\Scripts\python.exe plots.py recomputed
```

`rebuilt.json` should agree numerically with `locked.json` for the supplied training table. The supplied lock records a byte hash, so preserve line endings and precision if files move between systems. Use the supplied lock for verification. The analysis reports live dispatch separately from matched replay. Elapsed times in raw records and method columns are nanoseconds. Derived files use units in column names. A repeated execution on a new machine will produce new times.

## Re-run generation and measurement

Run as an unprivileged local Windows user. The reference first build used the packaged PostgreSQL 16.2 binary in the pgserver wheel. The second used the PostgreSQL 17.12 binaries in `@embedded-postgres/windows-x64` version `17.12.0-beta.19` in a separate folder. Alternatively, point the process-level `BENCH_PGBIN` variable at a compatible directory containing postgres, initdb and pg_ctl. `BENCH_TMP` can name a local scratch directory. No production DSN is used. Run serially and do not direct the output at the supplied raw data.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py collect.py train replay\train
& $py selector.py replay\train replay\locked.json
& $py collect.py matched replay\matched replay\locked.json
& $py collect.py scale replay\scale replay\locked.json
& $py collect.py shift replay\shift replay\locked.json
# Point BENCH_PGBIN at the second local PostgreSQL build before this call.
& $py collect.py transfer replay\transfer replay\locked.json
& $py verify.py replay replay\checks.json
& $py analyse.py replay replay\analysis
& $py plots.py replay\analysis
```

`raw.csv` records three timed calls per method and block. The warm-up is checked but excluded. The SQL count excludes the two synopsis queries. `blocks.csv` stores offsets from 1 January 2024, requested room numbers, period label, 17 pre-execution features, observed candidate row counts, final set size, a short checksum and timings. Each selected window is either the morning default or 11:30 to 14:30. `span_rows` and `union_rows` are diagnostics only. They never enter `features`. The feature named `union` is an estimate, not a row count observed for the request. `catalog.json` contains the precomputed truncated means, global active row count, duration mean, per-room posting counts and elapsed refresh time. SQL values come from generated data.

## Reading the outputs

- `analysis/results.csv` reports fixed/live ratios, 95% percentile intervals resampled over whole seeds, win counts, totals, dispatch costs and estimated refresh break-even counts. `actions.csv` gives each fixed implementation, the independently timed adaptive path and the retrospective minimum. `per_seed.csv` supports independent interval calculations. `subgroups.csv` separates projection, index, pattern, profile and size. `amortization.csv` uses measured mean refresh cost and hypothetical reuse counts.
- `analysis/ablation.csv` replays all policies on the same seven method medians. This holds timing noise fixed across choices and excludes dispatch. `decisions.csv` contains every selection and measured reference minimum. `zero_one.json` is the auxiliary classification-loss tree. Selection from the same measured minima is optimistic. A live call can occasionally beat a separately measured minimum.
- Regeneration does not require the private application. One historical parity record `source_parity.json` describes only the six earlier methods on the prior narrow schema. It is supplementary provenance. The seventh control and the adaptive dispatcher are checked on the new synthetic study, with no claim of production equivalence or production speedup.

## Live follow-up and exhibits

The exploratory protocol in `live_controls.md` was added after inspecting the replay analysis. It retains only the existing fitted models. Run it under PostgreSQL 16.2 on the first build and keep it separate from the primary trials. The four measured policies include the full selection path. Only the Full policy uses cached summaries. `control_analysis.py` computes the paired ratios on the new seeds and the absolute-error fraction of the primary row estimates. `equations.py` typesets the four definitions used in the English draft.

```powershell
# Recompute the follow-up and equation images from the supplied inputs.
.\.venv\Scripts\python.exe control_analysis.py . recomputed
.\.venv\Scripts\python.exe equations.py recomputed
# Optional fresh run, after restoring the 16.2 binary location.
.\.venv\Scripts\python.exe live_controls.py replay\locked.json replay\controls
.\.venv\Scripts\python.exe control_analysis.py replay replay\analysis
```

| Exhibit in English manuscript | Evidence |
|---|---|
| Tables 1 and 2 | Query definitions, design record, per-partition settings and completion files |
| Tables 3 and 4, Figure 2 | `analysis/actions.csv` and `analysis/results.csv` |
| Table 5 | `analysis/ablation.csv` |
| Table 6 | `analysis/controls_table.csv` and `controls/calls.csv` |
| Table 7 and Figure 3 | `analysis/results.csv` and `analysis/amortization.csv` |
| Figure 1, Equations 1–4 | `plots.py`, `equations.py`, and the enumeration in `verify.py` |

All inputs to the original synthetic experiments are generated. Request dates are sorted and unique. The statistics treat resource membership counts as an approximation to a union. Calendar boundaries matter if the first request is fewer days from the beginning of the horizon than the maximum interval length minus one. An empty calendar requires a fallback action because the empirical duration distribution is undefined. The reader must supply an explicit policy for concurrent writes and stable witness ordering if applying this prototype to a service.

## Revision study on two public calendars

Both additional models train solely on the original `train/blocks.csv`. The 64-tree controls are a regression forest for log slowdown and a multi-output regression forest for pairwise votes. The original tree file is immutable and its SHA-256 digest is checked on use. `learners.json` contains exported arrays. No external optimizer performance is imputed. Run the commands below from the extracted replication directory to reproduce the additional analyses without any network calls. The additional build of `recomputed_forests.json` is optional and checks the fit using scikit-learn 1.9.1. Model binaries are never unpickled.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py learned_controls.py . recomputed_forests.json
& $py external_analysis.py . recomputed
& $py sensitivity.py recomputed recomputed
```

The output `learning_replay.csv` supplies Table 8. `calendar_results.csv`, `calendar_policy.csv` and `calendar_subsets.csv` supply Tables 9 and 10 and Figure 4. `calendar_medians.csv` has one row per paired block. `calendar_stats.csv` describes the selected requests. `mix.csv` and `curve.csv` supply the post hoc mixture and leave-one-pair-out calculations and Figure 5. `span_over_live` divides the geometric mean time of Span by the live method time. Positive savings favor the policy. `live_over_min` divides actual time by the per-block minimum, whereas `replay_over_min` only charges the cost of the chosen SQL strategy. The mixed-width point estimates assume equal numbers of both synthetic projections. The mixture curves hold the two nonmonthly patterns equally likely conditional on being nonmonthly.

The raw timing files in `ext16` and `ext17` have three rounds for seven fixed methods and five live decision policies. Physical query and result checks run every time. `cases.csv` uses abstract group numbers and contains block features and actions, with no original resource names, dates or applicants. `metadata.json` records source definitions, normalized data hashes, exclusion counts and the PostgreSQL build. The four versions of the calendar comparison are paired within a source, not four independent source calendars. The supplied figures use all 24 resource pairs in each city. Bootstrap intervals resample whole pairs. These are benchmark sensitivity intervals.

### Sources and attribution

- City of Winnipeg, Pool Facility Usage, https://data.winnipeg.ca/d/j4s8-s9ap . Contains information licensed under the Open Government Licence – Winnipeg. The study extracted facility and item keys, dates, clock windows and status, excluding two cancellations. No claim of actual attendance is made.
- Chicago Park District, Chicago Park District - Outdoor Event Permits, https://data.cityofchicago.org/d/pk66-w54g . Source data provided through the Chicago Data Portal. Approved start dates from 2016 through 2025, end dates and park numbers were used. No applicant fields were requested. Daily resolution and full-day occupancy are a study transformation. Multiple entries for a park and date were kept separate. No endorsement by either city is implied.

Source extracts accessed 26 December 2026. The source portals control their own data and terms. This archive contains measurements and scripts only, with no redistribution of municipal source rows. The following optional acquisition step calls the public Socrata data APIs. It writes normalized local inputs and metadata to a new folder. Data portals may change. Compare hashes to the stored snapshot before drawing comparisons. The host script enforces a match. Data acquisition is not required to reproduce the statistical analysis.

```powershell
$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path
& $py public_data.py ..\calendar_inputs
.\second_host.ps1 -Python $py -PublicData ..\calendar_inputs -Output ..\other16 -Major 16
# For 17, also supply -PgBin with the installed local directory containing pg_ctl, initdb and postgres.
```

For a direct rerun on an updated source snapshot, use `external.py . INPUTS NEW_OUTPUT 16` after setting the local binary directory as appropriate. A changed snapshot constitutes a different experiment. Only the synthetic stage can be retrained and evaluated entirely from generated tables. A second physical host was unavailable for the reported results. `second_host.ps1` is a portable entry point, not evidence of a separate machine. It never transmits results.
