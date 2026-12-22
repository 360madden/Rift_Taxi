# Braking and timing experiments on Guardian Bridge

December 22, 2026 · LEGION · Offline simulation only

The [dynamics lab](WATCH_DYNAMICS.md) followed the full historical
Sanctum Watch → Guardian Bridge → Tavril Plaza east course. It used
held W, A and D on the local build 1179 geometry. No live game session
or key injection was involved. Keep the course, timing files, generated
reports and raw runs outside Git.

The default cargo-and-cart trip (seed 1179) took 32.54 simulated seconds.
It held W for 91.76% of the trip, including 1.80 seconds of running
turns, made 29 steering presses and yielded for 2.00 seconds. It crossed
the ramp, crown and landing in order, braked and settled with 0.0349 XZ
and 0.0599 Y error. The earlier settings ended 0.2392 XZ units away.
There were no contacts or final correction taps. Ignoring traffic with
the same steering ended in a collision and a no-progress stop.

## Two reserved evaluations

The comparison is between [the December 20 settings](../samples/watch_dynamics_v1.policy.json)
(v1) and the fifth revision of the offline steering policy (v5).
Both run on the same code, including the updated traffic logic. The
fixed predictor and a separate control with traffic response disabled
are also in each report. Series 18 uses random capture intervals.
Series 19 uses a [recorded schedule](#what-the-capture-schedule-means).
The two series have different seeds. Compare policies within a series.

| Test | 18 v1 | 18 v5 | 19 v1 | 19 v5 | Gained / lost across series |
|---|---:|---:|---:|---:|---:|
| Ordinary trips (1,024 each) | 1,023 | 1,024 | 1,024 | 1,024 | 1 / 0 |
| Two crossing carts (128) | 128 | 128 | 128 | 128 | 0 / 0 |
| Expected stops (192) | 192 | 192 | 192 | 192 | 0 / 0 |
| Severe delays and loss (1,024) | 804 | 812 | 746 | 752 | 18 / 4 |
| Fast start, long coast (1,024) | 1,010 | 1,024 | 1,006 | 1,023 | 32 / 1 |

- All 2,304 ordinary and two-cart trips reached the goal with the
  prescribed recovery and no contact. Disabling traffic response on
  the same inputs produced 1,759 trips with contact and 545 confirmed
  arrivals. The schedules deliberately intersect the route. The counts
  do not estimate real traffic frequency.
- First-stop arrivals rose from 1,606 to 1,661 of 2,048 ordinary trips.
  Total corrective attempts fell from 584 to 480, including the earlier
  missed trip. Across the 2,047 shared arrivals the totals were 580
  and 477. The average v5 trip took 31.59 seconds.
- All 384 fault checks reached the required stopped condition. These
  include 128 intentional contacts with a wall hidden from the sensor.
  There were no other contacts with recovery enabled in these two v5
  evaluations, including the diagnostic cases.
- Stress and long-coast cases do not affect the required pass gate.
  Stress passed 1,564 of 2,048. Of 484 failures, 478 stopped for an
  expired position, five missed the goal and one ran out of correction
  time. The four lost seeds were 18400636, 18400824, 19400034 and
  19401046. One of 2,048 long-coast cases failed. On seed 19700454 the
  last 60 ms request lasted 120 ms. The seven-second limit stopped the
  controller 0.7066 horizontal units from the goal. The earlier settings
  passed that case.

The v5 policy ID is
`e17db27447fbfe5c6df025af145b1bd900358acb482267b391e598539b8e4ecd`.
The ID identifies settings. Retain the code version, course digest and
timing schedule with each experiment.

## Extending the test to six series

The same v5 settings then ran against four more seed blocks. Even
numbers use random intervals and odd numbers use the saved schedule.
The table below includes both original evaluations. This is the broadest
comparison of the installed driver with v1. Each row is a different
set of seeds. Search, confirmation and earlier development runs are
excluded.

| Series | Ordinary v1 → v5 | v5 first stops | Attempts v1 → v5 | v5 stress | v5 long coast |
|---|---:|---:|---:|---:|---:|
| 18 | 1,023 → 1,024 | 834 | 292 → 235 | 812 | 1,024 |
| 19 | 1,024 → 1,024 | 827 | 292 → 245 | 752 | 1,023 |
| 28 | 1,024 → 1,024 | 850 | 288 → 237 | 800 | 1,023 |
| 29 | 1,023 → 1,024 | 858 | 244 → 204 | 778 | 1,022 |
| 30 | 1,024 → 1,024 | 839 | 293 → 241 | 802 | 1,021 |
| 31 | 1,024 → 1,023 | 847 | 270 → 235 | 776 | 1,021 |
| Total | 6,142 → 6,143 | 5,055 | 1,679 → 1,397 | 4,720 | 6,134 |

**6,911 of 6,912** ordinary and two-cart checks passed with v5. All
768 paired-cart cases completed the handoff. Disabling traffic response
produced 5,286 trips with contact and 1,625 confirmed arrivals. With
recovery on, there were zero contacts in either movement group. All
1,152 fault checks ended as expected, including 384 deliberately unseen
wall contacts. The stress and long-coast groups also had zero contacts.

First-stop arrivals increased from 4,888 to 5,055 in 6,144 ordinary
trips. Attempts count all final corrections, including the missed trips.
Total corrections fell 16.8%. Seeds 18300021 and 29301042 were gained.
Seed 31300380 was lost. Series 31 therefore returned 1 even though it
had no contact on any ordinary trip.

**Why the driver withheld arrival on 31300380.** Four W requests of
120, 80, 60 and 60 ms lasted 60, 40, 40 and 20 ms. The model came to
rest 0.2781 units from the goal. The last seven position readings
straddled the 0.28-unit measured threshold. The driver asked for one
more reading at 32.88 seconds. At 32.98 seconds it received a position
captured 60 ms earlier, 0.2817 units from the goal. It had no attempts
left. A scorer that could see only the true endpoint would have missed
this failure.

Severe-delay successes rose from 4,683 to 4,720 (52 gained, 15 lost).
There were 1,404 stale-position stops, twelve arrival misses, four
correction timeouts and four missing recovery sequences. Long-coast
successes rose from 6,045 to 6,134 (94 gained, five lost). The remaining
cases were eight correction timeouts and two arrival misses.

In a separate local experiment we tested one-tick changes to the
third and fourth corrections. Earlier training and development cases
used series 16, 17, 21, 22 and 24–27. For the four extended series we
replayed every trip that reached a third correction, retaining identical
outcomes for earlier stops. The adjustment gained two severe-delay cases
and lost one, with no additional ordinary, convoy or long-coast successes.
It was left out of the shipped policy.

## Search and independent confirmation

Series 20 started from v5 on the random clock. It evaluated 34 policies
in 4,128 training trials and screened five finalists in 3,840 development
trials. The selected settings passed all 1,024 ordinary trips, 128
two-cart checks and 192 expected stops. They reduced steering presses
from 25.09 to 23.50 per ordinary trip but increased corrective attempts
from 218 to 236. First-stop arrivals fell from 863 to 838. Stress gained
seven cases and lost four (799 → 802). Long coasts improved from 498
to 500 passes.

The [confirmation command](../scripts/watch_confirmation.py) held both
policies fixed and repeated the *same* fresh series 23 under two
capture schedules. The paired runs reuse all scene and motion draws,
so these are two views of 1,024 ordinary seeds. The schedule can change
both the number and timing of packets.

| Series 23 | Random v5 | Random search | Recorded v5 | Recorded search |
|---|---:|---:|---:|---:|
| Ordinary trips | 1,024 | 1,023 | 1,024 | 1,024 |
| No correction needed | 849 | 838 | 842 | 829 |
| Two carts | 128 | 128 | 128 | 128 |
| Expected stops | 192 | 192 | 192 | 192 |
| Severe delays and loss | 821 | 819 | 772 | 774 |
| Fast start, long coast | 498 | 500 | 500 | 500 |

The search winner lost seed **23300550** on the random clock. Four
requests of 100, 80, 40 and 40 ms lasted 60, 60, 20 and 20 ms. The last
two each moved 0.021 units. The trip stopped 0.3091 XZ units from the
goal. The incumbent passed with one correction and 0.1702 XZ error.
Both passed that seed on the recorded clock. The candidate remains in
the private search folder. It was never installed.

For v5, switching clocks gained 92 severe-delay cases and lost 141.
The number of expired-position stops increased from 201 to 247.
This illustrates how timing can change individual results even when
every ordinary test of a policy passes.

### Earlier scenarios

A separate regression run replayed archived series 4–15, including
both schedules for series 9, with v4 and v5. These are reused cases
and include examples that informed the work.

| Group | Cases | v4 passed | v5 passed | Gained / lost |
|---|---:|---:|---:|---:|
| Ordinary | 13,312 | 13,310 | 13,311 | 2 / 1 |
| Two carts | 1,024 | 1,024 | 1,023 | 0 / 1 |
| Severe delays and loss | 13,312 | 10,388 | 10,402 | 23 / 9 |
| Fast start, long coast | 9,644 | 9,634 | 9,633 | 0 / 1 |

No v5 contacts occurred on those movement splits. The two required
misses were both final approaches. On seed 14300281 two 40 ms requests
each lasted 80 ms and crossed the target. On 15801020 the driver
cleared both carts, but three of four requests lasted only 20 ms.
The measured position never qualified for arrival.

## What changed at the end of the trip

A request for 40 ms of W can produce 20 or 100 ms of applied input
when the two edges have different delays. The driver
has to decide using the request and later positions. Applied keys and
the simulated velocity appear only in the replay and the scorer.

1. [BrakeHistory](../rift_taxi/watch_braking.py) follows delivered positions
   during a launch and up to three stops. It measures launch distance
   along the observed path, estimates residual travel after release and
   allows a different unknown delay for each stop. A new launch cannot
   finish an interrupted braking measurement.
2. Fit a range of plausible linear ramps from 10 to 400 ms. Blend half
   the measured change into the final brake point, limited to one cruise
   tick later or two ticks earlier. When there is too little evidence,
   retain the nominal predictor.
3. From rest, score W lengths of 1–14 ticks including the coast. The
   weighted squared error costs 50% more for an overshoot. Reweight
   plausible responses after a measured tap, allowing for both shorter
   and longer actual holds. These weights are heuristics.
4. Only extend a planned one- or two-tick tap after two settled tap
   measurements, and keep a repeat that could already reach the circle.
   A request of 60 ms or more already spans the nominal acceleration
   ramp. A shorter-than-expected displacement can be key jitter alone.
5. Check the share of fitted responses landing within 0.26 units, with
   margin for measurement error. Near the boundary, shorten the tap by
   one tick if at least half of the fit weight supports it. A first tap
   can grow one tick if the best fit predicts a shortfall, support for
   the original is below two thirds and at least 80% supports the longer
   hold. The adjustment respects the existing overshoot limit.
6. Sometimes a minimum tap crosses the target and lands equally far
   outside the other edge. When measured and predicted travel agree,
   the driver can spend one 20 ms tap at a 60° offset before a direct
   approach. Both legs must pass floor and visible obstacle checks.
   It needs two attempts and more than half the time budget left.

A stopped estimate that straddles the 0.28-unit horizontal boundary gets
one more distinct capture. A reading inside the circle after turning
starts another rest check. Four corrective attempts and seven seconds
of correction commands remain the limits. The independent scorer still
requires no contact, all three deck sections, no queued or applied keys,
300 ms at rest and at most 0.30 units of horizontal and vertical error.
A capture older than 300 ms still ends the drive.

### Inspect a failure and its recovery

Open a local replay and choose either comparison card to jump to the
braking point. Click a tap to inspect its request, actual hold and
coast. The third view disables traffic response with the same steering.
Distances are horizontal source units after the model came to rest.

| Matrix case | Earlier settings | What the replay shows | Earlier XZ | Current XZ |
|---|---|---|---:|---:|
| 4300843 | [v1](../samples/watch_dynamics_v1.policy.json) | Two short taps replace four attempts | 0.3482 | 0.2749 |
| 5400794 | v1 | A shorter first correction avoids the time limit | 0.6619 | 0.1416 |
| 6700084 | [v2](../samples/watch_dynamics_v2.policy.json) | A minimum tap travels 0.57 units. The second goes at an angle | 0.2858 | 0.1032 |
| 8300061 | v2 | Two requests last 120 ms each. A third moves 0.113 units | 0.3047 | 0.2259 |
| 10300900 | [v3](../samples/watch_dynamics_v3.policy.json) | A 40 ms third request ends the approach without a fourth attempt | 0.5571 | 0.2335 |
| 14300834 | [v4](../samples/watch_dynamics_v4.policy.json) | Three taps close a slow-start gap on the saved clock | 0.2969 | 0.2781 |
| 14301077 | v4 | A 20 ms tap replaces three overshoots on the saved clock | 0.3355 | 0.2247 |

Case 6700084 is important because 0.2858 meets the truth tolerance alone.
The driver could not confirm the tighter measured position. All seven
cases informed development. They are regression examples.

## Two crossing carts

In `convoy`, the second cart crosses in the opposite direction, 2.2 units
nearer and 1.5 seconds later. The wait for cart B can end only after two
clear readings. On that decision the driver scans the entire view for
other threats. When F still blocks the path, the wait transfers to F
without restarting W. The check requires that sequence as well as arrival.

A separate development comparison held the steering settings constant
and changed only this decision. In 128 series 1 crossings on each of two
clocks, both versions arrived without contact. The earlier logic requested
W during all 256 handoffs for 20–200 ms, median 80 ms. The revised logic
did so zero times. The same crossings with traffic response disabled
had contact on 234 trips. These clocks share seed IDs. The saved steering
files all run with the revised traffic logic in this release.

## What the capture schedule means

The optional schedule preserves 345 successive gaps **within** eleven
historical single-W holds. It concatenates those sequences, starts at a
seeded phase and cycles them. It discards the pauses between holds. A
short burst near a hold boundary can recur elsewhere in a trip. Rounding
cumulative time up to the next simulation tick keeps timing error under
20 ms. The schedule supplies no coordinates, key states or future
observations to the driver.

On the same series 9 draws with v2, both clocks passed 1,024 ordinary
trips, 128 crossings and 192 fault checks. Stress passes changed from
813 to 773 as the stale-reading count rose from 204 to 247. This comparison
isolates the clock setting. The logs do not determine game consumption
of a key, network delay, delivery time, yaw accuracy or brake response.
See [historical evidence and limits](WATCH_DYNAMICS.md#historical-evidence-and-limits).

## Reproduce locally

Start with the [pinned course](WATCH_SIMULATOR.md#run). Use fresh output
directories. Keep the local course, cadence, replays and reports private.
The following PowerShell commands use the lab in the current checkout.

```powershell
$course = "artifacts/watch.json"
$prior = "samples/watch_dynamics_v1.policy.json"
$clock = "artifacts/bridge-cadence.json"
python -B -m rift_taxi.watch_lab observe C:/work/RiftWorld/artifacts/legion-watch-bridge-run-20261123 --save-cadence $clock
python -B -m rift_taxi.watch_lab drive $course --scene combined --against $prior --out artifacts/feedback
python -B -m rift_taxi.watch_lab drive $course --scene convoy --cadence $clock --against $prior --out artifacts/carts
python -B -m rift_taxi.watch_lab drive $course --case 10300900 --against samples/watch_dynamics_v3.policy.json --out artifacts/shortened
python -B -m rift_taxi.watch_lab verify $course artifacts/shortened/journey.json
python -B -m rift_taxi.watch_lab drive $course --case 14300834 --cadence $clock --against samples/watch_dynamics_v4.policy.json --out artifacts/taps
```

Skip the export if the saved clock is available. The default journey
and series 18 and 20 do not require these logs. All tests in the repository
use fictional fixtures for this feature.

```powershell
$common = @("--workers", 5, "--repeats", 128, "--faults", 64, "--convoy", 128, "--stress", 128)
python -B -m rift_taxi.watch_lab benchmark $course @common --series 18 --against $prior --coast 1024 --out artifacts/test18
python -B -m rift_taxi.watch_lab benchmark $course @common --series 19 --against $prior --coast 1024 --cadence $clock --out artifacts/test19
python -B -m rift_taxi.watch_lab optimize $course @common --series 20 --candidates 32 --training 48 --validation 64 --coast 500 --out artifacts/search20
python -B -m rift_taxi.watch_lab replay-case $course artifacts/test18 18300021 --out artifacts/selected-case
python -B -m rift_taxi.watch_lab verify-batch $course artifacts/test18 --workers 4
python -B -m rift_taxi.watch_lab verify-batch $course artifacts/test19 --workers 4
python -B -m rift_taxi.watch_lab verify-batch $course artifacts/search20 --workers 4
```

The [batch guide](WATCH_DYNAMICS.md#automated-experiments) explains the
matrices, control runs and outputs. A reproduced experiment can have
failed checks. Inspect both `reproduced` and `passed`. An optimization
always starts its reproduction from the saved incumbent. Neither search
nor verification changes the default settings.

### Repeat the four extra evaluations

Reuse the variables above. The last benchmark is expected to report
one missed trip. Its verification must still succeed.

```powershell
foreach ($series in 28,29,30,31) {
    $schedule = @()
    if ($series % 2) { $schedule = @("--cadence", $clock) }
    $out = "artifacts/test$series"
    python -B -m rift_taxi.watch_lab benchmark $course @common @schedule --series $series --against $prior --coast 1024 --out $out
    if ($LASTEXITCODE -gt 1) { throw "Benchmark refused on series $series" }
    python -B -m rift_taxi.watch_lab verify-batch $course $out --workers 4
    if ($LASTEXITCODE) { throw "Verification failed on series $series" }
}
python -B -m rift_taxi.watch_lab replay-case $course artifacts/test31 31300380 --out artifacts/boundary
```

### Test the search winner on both clocks

From the checkout, supply the original optimize folder, a different
unused series and the saved capture schedule. The script reads the
frozen policy files and the original test sizes. It never trains on
the confirmation cases. A saved folder is a source of settings.
Use `verify-batch` to validate the original search as shown above.

```powershell
python -B -m scripts.watch_confirmation $course artifacts/search20 --cadence $clock --series 23 --out artifacts/confirm23 --workers 5 --verify
python -B -m rift_taxi.watch_lab replay-case $course artifacts/confirm23/random 23300550 --out artifacts/missed
python -B -m rift_taxi.watch_lab replay-case $course artifacts/confirm23/recorded 23300550 --out artifacts/recovered
```

The first command intentionally returns **1** for this recorded
experiment. Both benchmarks and their audits still finish. Exit 0
means both schedules passed their required checks. Exit 2 means the
experiment was refused or could not be verified. The optional `--verify`
repeats both new experiments and compares every generated CSV and JSON.
Open `index.html` for the comparison or `confirmation.json` for seed
changes. Each subdirectory has a normal benchmark, including separate
traffic controls. With an installed wheel, pass the repository script
as a file to that installation's Python instead of using `-m scripts.watch_confirmation`.
