# Workload-Aware Adaptive Optimization of Temporal Interval Queries

Replication package accompanying the manuscript **"Workload-Aware Adaptive Optimization of Temporal Interval Queries"** by Rongsheng Zhou.

## Repository Contents

All benchmark code, frozen decision policies, recorded PostgreSQL 16.2 / 17.12 timings (104,448 timed calls), offline verification and plotting scripts, and public municipal calendar acquisition instructions are located in [`replication/`](replication/).

See [`replication/README.md`](replication/README.md) for:
- Exact offline recomputation commands (no database required)
- Full synthetic benchmark re-execution commands on PostgreSQL 16.2 / 17.12
- Public calendar data acquisition instructions (City of Winnipeg Pool Facility Usage `j4s8-s9ap` and Chicago Park District Outdoor Event Permits `pk66-w54g`) and license attributions
- Mapping from each manuscript table and figure to its corresponding output file

## Privacy and Data Scope

This repository contains synthetic generators, frozen policies, aggregate timings, and analysis scripts only. It excludes individual municipal source rows (reproducible via the official public portals) and contains no private application source code or operational records.

## License

Code and scripts are released under the [MIT License](LICENSE). Public municipal data sources remain subject to their respective open-data licenses.
