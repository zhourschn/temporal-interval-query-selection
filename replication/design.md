# Design record, version E

This is a local design record written before collecting the new outcomes. It is not an external preregistration. Earlier measurements motivated the choice of features and the Guard control. They do not enter training or evaluation. All new bookings are synthetic. No production service is contacted.

## Inputs and split

One whole table per seed. Every table has a date-pair B-tree and a partial room GIN. Cross the optional date GiST, eight request shapes, and a 0 or 1024 byte additional projection. Each block has one warm-up and three timed rounds in independently shuffled order, with a fixed read-only snapshot for an index arm. Capture candidate counts, number of statements, all date and ID matches and their checksums. Disagreement with the independent scan aborts the run.

- Fit on 16 PostgreSQL 16.2 tables (21100–21115) crossing 4,000 and 20,000 rows with ordinary and stress profiles. Lock the model before any held-out timing. No retuning on test results.
- Use 12 fresh seeds per test family, starting at 22100 for matched, 23100 for scale (50,000 rows), 24100 for shift (20,000 rows with clustered dates, different popularity and irregular gaps). Repeat matched seeds on a separate PostgreSQL major version on the same host for engine transfer, if available. Treat this last group as paired with matched, never as independent seeds.
- The application policy can use dates, room IDs and index/projection configuration plus cached active counts, per-room posting counts and a duration distribution. No request-time SQL probe. No result cardinality, elapsed time, EXPLAIN output, family, shape ID or seed in the inputs.

## Outcomes

The primary comparison uses a real adaptive call timed including dispatch, against the best single action chosen on training by mean log time. Report per family, equal block weights, geometric mean of paired ratios, bootstrap whole seeds 10,000 times, and show p95 slowdown versus the retrospective per-request minimum. Also report total elapsed cost and a retrospective best fixed policy. The seven actions include all six earlier methods plus Guard. Secondary replay uses the same measured method medians for all ablations, excluding dispatch so differences in choices can be isolated. Include a trained density stump, request-only, no index, no projected width, no geometry, full policy and fixed policy. Report how often a feature family is actually used. Estimate summary refresh and decision costs separately. Do not infer a deployment gain, a new physical index, online learning or write safety.

Depth is 4, minimum leaf size 20, and a split must reduce mean log cost at its node by more than 0.002. Search sorted training thresholds exactly. The density comparator is restricted to depth one. Resolve equal choices by the declared method and feature order. The geometric estimate of possible start-day coverage uses a 730-day horizon, a common duration histogram and capped summed room frequencies. Stress and shift are sensitivity tests, not descriptions of real traffic.
