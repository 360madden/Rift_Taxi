# Autonomous four-hour development roadmap
Owner: Joey. Established 2027-01-02, 22:10 PHT. Window ends 2027-01-03, 02:10 PHT; reusable as a rolling four-hour work queue, not a stopping condition.
Baseline: research/journey-automation-reporting at 435213a; PR 35 delay resilience locally passed, pushed as 6e0dc0b, hosted qualification pending at authoring.

## Execution policy
Use LEGION Workbridge when Codex is unavailable. Verify host, repository, current handoff, branches, CI and pending jobs before editing. Preserve existing work, use isolated worktrees, and never blindly merge the research branch into main. Run independent terminal jobs and hosted CI concurrently where useful; do not claim independent AI agents unless actually available. Continue through milestones and switch workstreams when blocked. Fix root causes, test, commit, push, verify and document. No status-only turns when execution is possible. Timestamp actual results. Offline by default; synthetic evidence never establishes live qualification. This plan does not schedule unattended execution.

## Hour 1: comprehensive benchmarks (22:10–23:10)
- 00–05: recover repository state, pending jobs and CI.
- 05–10: finish delay resilience PR after checks.
- 10–15: inspect controller, projection, steering and arrival boundaries.
- 15–25: reuse or add fixtures: straight, gentle/S curves, right-angle/hairpin/zigzag, dense/sparse waypoints, mandatory passage, hard stop, offset start, varied heading, parallel and intersecting segments.
- 25–35: measure final error, route efficiency, forward duty, unnecessary steering reversals, heading stability, cross-track error, progress and terminal settling; distinguish legitimate curvature.
- 35–45: deterministic sweeps of 0–400 ms latency, 1–4 unit lookahead, speed, yaw limits, predictive modes and start offsets.
- 45–55: regression gates, preserve inventory and constraint checks.
- 55–60: commit, push and launch CI.
Acceptance: representative fixtures, reproducible metrics, regression gates, existing coverage preserved, verified checkpoint.

## Hour 2: movement intelligence (23:10–00:10)
- 00–10: investigate adaptive lookahead based on speed, latency, curvature, destination distance and corridor.
- 10–20: implement opt-in candidate, preserve defaults.
- 20–30: destination-oriented projection; ordinary guidance points flexible/skippable when progression and corridor remain valid; mandatory passages and hard stops never bypassed.
- 30–40: evaluate deadband, hysteresis, steering rate limits, curvature anticipation, speed control, predictive pose and correction duration independently.
- 40–50: terminal approach, controlled deceleration, release and observed settling; no single-sample arrival.
- 50–55: compare candidates across fixtures; reject unsafe corner cutting and regressions.
- 55–60: commit and publish qualified experimental changes.
Acceptance: measured steering and arrival improvements, preserved constraints and defaults, reproducible comparison.

## Hour 3: reliability (00:10–01:10)
- 00–10: position freshness, repeated/out-of-order timestamps, missing samples, invalid coordinates and jumps.
- 10–20: heading wraparound, stationary estimation, noise and disagreement.
- 20–30: verify release on arrival, cancel, timeout and fault using existing infrastructure.
- 30–40: fault injection for stale/missing data, delay, stalls, displacement, excessive cross-track, overshoot, unavailable reader, unsupported constraints.
- 40–50: bounded recovery with reason, progress requirement, deadline and explicit outcome; no endless loops.
- 50–55: combined regression.
- 55–60: commit and submit.
Acceptance: freshness, heading and release tests; bounded recovery; combined tests pass.

## Hour 4: qualification and delivery (01:10–02:10)
- 00–10: integrated benchmark against baseline.
- 10–20: root-cause remaining regressions.
- 20–30: profile and optimize verified bottlenecks.
- 30–35: review complexity, duplication, validation and AI-readable comments.
- 35–40: inspect required hosted CI environments.
- 40–50: CLI reproducibility and machine-readable evidence (revision, route, configuration, metrics, status, reason).
- 50–55: integrate and push only qualified changes.
- 55–60: durable handoff with commits, PRs, results, limitations, reproduction commands and next tasks.
Acceptance: reproducible checkpoint, verified CI, documented limitations and handoff.

## Benchmark targets (proposed, not qualified)
Reference 400 ms synthetic latency: duration 16.6s -> <=11s; steering direction runs 9 -> <=5; forward duty 68.7% -> >=80%; final error <=0.30 units (baseline 0.15). Do not trade route constraints or unacceptable cross-track deviation for speed. Prior sweep: 3-unit lookahead reduced 400 ms duration to 9.4s and runs to 4 but increased low-latency cross-track; 4 units failed arrival in three tested conditions. Keep experimental defaults unchanged until broader qualification.

## Parallel workstreams
Controller implementation; benchmarking; fault injection; repository/CI; review/performance; documentation. Logical responsibilities, not a claim of six spawned agents. Advance independent work while CI runs. If all milestones finish early, continue highest-value unresolved navigation/reliability work. Stop only for actual resource exhaustion or indispensable dependency; document evidence and alternatives.
