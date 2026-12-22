# Drive the Watch course with delayed feedback

The Watch dynamics lab rehearses the continuous temple → Guardian Bridge →
Tavril Plaza east journey on the [same private RiftWorld course](WATCH_SIMULATOR.md).
It adds inertia, delayed position reports, traffic and reproducible steering
experiments. Run it without a game client or an AI service. Every key is an
in-memory command. The lab never reads a character, sends a physical key,
changes the installed policy or authorizes live navigation.

See [Braking and timing experiments](WATCH_FEEDBACK.md) for the current
results, the previous steering settings and exact reproduction commands.

## Quick start

Use Python 3.11 or newer. Tk is optional for the command line. The existing
`watch.json` works unchanged. If necessary, build it once from the pinned
exports using the [course instructions](WATCH_SIMULATOR.md#run). Keep that
file, the generated reports and the replays in private storage. The HTML
contains a copy of local geometry. Use a new output directory every time.

```powershell
python -B -m rift_taxi.app lab artifacts/watch.json
python -B -m rift_taxi.watch_lab drive artifacts/watch.json --out artifacts/traffic
python -B -m rift_taxi.watch_lab verify artifacts/watch.json artifacts/traffic/journey.json
python -B -m rift_taxi.watch_lab optimize artifacts/watch.json --out artifacts/search
python -B -m rift_taxi.watch_lab replay-case artifacts/watch.json artifacts/search 300003 --out artifacts/one-seed
python -B -m rift_taxi.watch_lab verify-batch artifacts/watch.json artifacts/search
```

The wheel provides `rift-taxi-app lab` and `rift-taxi-lab`. The original
Watch panel links to the dynamics panel. Pick a preset, change any of its
fields, then choose **Run and open replay**. **Benchmark** and **Optimize
and test** use fixed matrices independent of the single-trip fields.
They save the results beside the course. **Load policy** explicitly selects
a saved `policy.json` for this panel. **Reset steering** restores the
built-in steering settings. **Compare with earlier steering** adds the
December 20 policy to trips and benchmarks. A custom policy is compared
with the current built-in one. Optimization compares against its starting
policy. **Series** changes the entire batch's seed block.

| Desktop batch | Ordinary trips | Two-cart checks | Expected stops | Stress | Long coast |
|---|---:|---:|---:|---:|---:|
| Quick | 64 | 16 | 12 | 64 | 32 |
| Full | 1,024 | 128 | 192 | 1,024 | 500 |

Counts are per policy before the additional recovery-off controls. The
search adds 8 or 32 proposals, plus the incumbent and default settings.
Enter a saved evaluation seed in **Random seed** and choose **Replay batch
seed** to recover the steering, timing and comparison from a batch folder.
**Verify batch** repeats the complete study independently of the current
controls. It can take as long as the original run.

### Read the replay

Open `replay.html` locally. Choose **Bypass A** and play to see the load,
then **Yield B** to see the moving cart. Enable **Close view** and
**2 s window** to inspect a key release, continued motion and late position
readings. Scrub the timeline, click an event or graph, or use the arrow
keys outside controls to step 20 ms at a time. Space toggles playback.
The selector compares runs with the same geometry, key timing, sensor
timing and traffic. The control ignores traffic reports while retaining
collisions and the progress watchdog. With a distinct comparison policy,
the two cards jump to each driver's first brake or stop. **Final approach**
shows how long W was requested and applied, predicted displacement and
actual travel after coasting. The range describes the plausible ramps
at the requested duration. Key jitter can move the result outside it.

**Inspect peak read age** jumps to the oldest position used for a decision.
The two-second chart links each capture to its delivery. A cross marks a
lost packet. The highlighted line identifies the reading used at the
cursor. An arrival out of order can be discarded. Age includes time
spent using the reading after delivery.

The mint circle is the simulated body. The purple ring is the last
delivered position. The gold cross is the driver's estimate at command
application. Motion and visibility may disagree for multiple ticks.
The overview shows the path traveled, current active bypass and static
plan. All distances are source units in XZ, with Y up.

`journey.json`, `control.json` and optional `comparison.json` contain both command streams, captures,
arrival ticks, observations, velocities, support bodies, simulated
traffic, contacts and control events. The initial frame precedes motion.
A decision at tick t produces the frame at t+1. The last release frame
has zero duration. `audit.json` records checks and canonical digests.
`verify` rechecks the clock, key history, support, observations, ordered
deck crossings and endpoint, then reproduces the whole episode on the
same course. It can confirm a blocked outcome. It does not authenticate
a file or validate a live collision model.

### Change the environment

```powershell
python -B -m rift_taxi.watch_lab drive artifacts/watch.json --profile bridge --scene shift --seed 913 --out artifacts/load
python -B -m rift_taxi.watch_lab drive artifacts/watch.json --speed 6.5 --turn 170 --accel-ms 90 --brake-ms 130 --spin-ms 60 --key-ms 60 --key-jitter-ms 40 --read-ms 80 --read-jitter-ms 60 --sample-ms 80 --sample-jitter-ms 20 --loss-pct 1 --spike-pct 2 --noise .005 --offset -25 --out artifacts/noisy
```

| Preset | Speed / turn rate | Start / brake / turn ramp | Key delay | Read delay | Capture interval |
|---|---|---|---|---|---|
| `standard` | 6.10 / 180°/s | 60 / 60 / 40 ms | 40 ± 20 ms | 60 ± 40 ms | 60 ms |
| `bridge` | 6.09 / 180°/s | 20 / 20 / 20 ms | 0 ± 20 ms | 20 ± 20 ms | 80 ± 20 ms |
| `bursty` | 6.55 / 170°/s | 130 / 160 / 90 ms | 100 ± 60 ms | 100 ± 80 ms | 80 ± 20 ms |

The bursty preset adds 2% loss and 4% spike probability. A key delay
spike adds 60 ms when latency refreshes. A read spike adds 120 ms.
Timing inputs use 20 ms steps. Sample jitter must be smaller than the
interval. Negative jittered delays clamp to zero. Actual key delays can
exceed the setting because edges stay ordered. Synthetic position noise
is applied independently to X and Z. The yaw noise bound in degrees is
30 times that setting.

| Scene | What the lab checks |
|---|---|
| `clear` | Static route, including the conservative core bypass |
| `cargo`, `double` | Plan around one or two introduced crates and rejoin |
| `crossing` | Hold for a crossing cart and resume |
| `convoy` | Stay stopped as the first crossing cart clears and another arrives |
| `combined` | Bypass cargo A, rejoin, then yield to cart B |
| `temporary`, `surprise` | Wait for a closure, including a late reveal within four units |
| `shift` | Revoke a planned detour when the stationary load starts moving |
| `sealed` | Refuse an impassable closure after a four-second wait |
| `blackout` | Latch STOP when the last capture ages past 300 ms |
| `blind` | Intentionally contact an unreported wall, then stop for no progress |

## How the loop works

[Motion and transport](../rift_taxi/watch_dynamics.py) use a 50 Hz clock
and two 10 ms motion steps. W requests a horizontal velocity vector.
A and D accelerate yaw toward opposite signed rates. Finite vector
acceleration preserves momentum in a turn. W-up brakes along the previous
motion vector. Each substep checks the sampled floor, footprint and body
against the same terrain, triangle and core geometry as the original
model. A known core allows a wider approach only when both new chords
pass the support checks. Actor contact stops translation at the last
accepted position. A geometry refusal retains the previous supported
pose.

Separate seeded random sequences control command delay, capture cadence,
packet delivery and actor placement. Key lag persists between refreshes
with a 25% chance of refresh per tick. Transitions stay in order at least
one tick apart. Sensors capture timestamped snapshots. Late packets cannot
rewind the pose or renew a stale capture. Emergency STOP immediately
cancels queued input, latches release and lets remaining motion coast.

The [driver](../rift_taxi/watch_driver.py) sees the static route, local
geometry, its own requests and delivered snapshots. The simulation keeps
true speed, velocity, key application and future traffic private. The
driver fits cruise speed on straight intervals and compares measured
yaw changes with a history of nominal turns at ten possible lags. It
predicts where a new command will take effect and where braking will end.

[Traffic](../rift_taxi/watch_traffic.py) consists of scheduled boxes
on the bridge, independent of driver actions. The proximity sensor
normally reaches 13.5 units. It reports present bounds without expiry
or velocity. A stationary obstruction can trigger a search on both sides,
with support and clearance checks through the exit. The built-in driver
rechecks clearance during the detour. If a delayed turn threatens the
margin, it releases W and continues steering. It needs a safe forecast
and a safe heading measured after the estimated release to resume.
Each realignment is limited to two seconds.

A moving obstruction or a blocked bypass triggers a wait of up to four
seconds. Two fresh snapshots must show absence or increasing clearance
before restart. Lost packets cannot count as clearance. The trip allows
three bypasses and six waits.

In `convoy` a second cart enters the nearer lane 1.5 seconds after the
first, crossing in the opposite direction. After two clear readings for
one object, the driver checks the whole snapshot before restarting W.
The scenario requires a same-tick transfer from the first wait to the
second. A brief unneeded restart fails the check even after a clean arrival.

The driver requires sustained stopped readings before final acceptance.
It can make four short W corrections from rest. It stops issuing
correction commands after seven seconds, allowing a final stationary
check to finish. The [braking model](../rift_taxi/watch_braking.py) fits
plausible acceleration and coasting curves to the delivered path. The
driver uses measured stops during yields to adjust its braking threshold.
If a stopped position flickers across the arrival boundary, the driver
requests one more distinct capture on either side. A position already
inside the circle after turning gets a new rest check before any tap.
The [feedback study](WATCH_FEEDBACK.md) explains how retries and one
geometry-checked angled tap can resolve repeated misses.

Without a fitted curve the earlier driver updates a bounded gain from
the measured distance of the previous tap. The driver also checks for
overshoot. It shortens a repeated tap only after the measured position
has crossed the goal plane, the remaining gap is within the previous
gap plus the quiet threshold, and one nominal tick could reach the
arrival circle. The event records `shortenedFrom` when this happens.
[Independent scoring](../rift_taxi/watch_drive.py)
requires no contact, ordered deck witnesses, XZ and Y errors at most
0.30, an empty key queue and at least 300 ms at rest. The measured
horizontal acceptance bound is tighter at 0.28. Each run is limited to
90 simulated seconds. Timeouts and failed corrections remain failures.
The lab checks the expected recovery sequence separately from arrival.

## Automated experiments

```powershell
python -B -m rift_taxi.watch_lab benchmark artifacts/watch.json --workers 6 --repeats 32 --faults 8 --stress 16 --coast 100 --convoy 16 --series 4 --out artifacts/checks
python -B -m rift_taxi.watch_lab optimize artifacts/watch.json --workers 6 --candidates 24 --training 16 --validation 16 --repeats 32 --faults 8 --stress 16 --out artifacts/search2
python -B -m rift_taxi.watch_lab drive artifacts/watch.json --case 4300843 --against samples/watch_dynamics_v1.policy.json --out artifacts/recheck
```

**Use `replay-case` for a saved result.** It accepts an ordinary, fault,
two-cart, stress or long-coast evaluation ID. It rebuilds the case from
the matrix, restores the capture clock if used and checks the outcome of
each saved steering policy before publishing a new local replay. The
reference predictor, traffic controls and other seeds are outside that
check. For a complete audit use `verify-batch`. Both commands return 0
on a match. The JSON `passed` value describes the original check.

**Use `drive --case` to try different steering on a matrix row.** In the
panel, **Load matrix seed** fills the journey and timing fields. Select
the policy and clock separately. A standalone `--seed` changes only the
random draws within the selected settings. Exact reproduction requires
the same simulator behavior and course.

[Cases](../rift_taxi/watch_cases.py) use separate seed ranges for training,
development, held-out trips, stress and faults. Each block has eight trip
scenarios or three expected stops. `--series` selects a fresh set of
draws from 0 to 4000. Keep a series unused for a final evaluation after
changing a controller. Every policy gets the same environments. The
benchmarks exercise several combinations of heading error, uncertain
rates, coasting, timing and sensor noise. Stress adds larger deviations,
drops and spikes. Some gaps deliberately exceed the freshness gate.
Use `--coast 500` to add 500 individual diagnostic trips with 20–40 ms
acceleration and 110–150 ms braking. These exaggerate overshoot on short
commands. Use `benchmark --against previous/policy.json` to add a saved
incumbent alongside the selected policy and fixed predictor. Add
`--convoy 128` to require 128 two-cart handoffs with their own paired
traffic controls. These have separate seeds to preserve the original
eight-scenario blocks. A nonzero count adds a required check.

[Search](../rift_taxi/watch_lab.py) uses deterministic Latin hypercube
proposals for near and far lookahead, turn threshold, initial lag,
clearance, braking lead and corrective pulse bias. It narrows the pool
in three matched rounds while preserving the incumbent. Contact count
ranks first, then failed checks. Ties use elapsed time, extra corrections,
turn activity, clearance and tail errors. A development screen rejects
any candidate that loses an incumbent success or creates a new contact
on the combined training and development rows. Searches with learned
braking or pulse sizing include four additional fast-start, slow-stop
development trips per eight ordinary trips. Their random stream and
seed range are separate from the reported long-coast diagnostic. Earlier
policy files retain their original development schedule. The winner is saved
**before** evaluating held-out trips, faults and stress. No search can
change a scene, a truth threshold, the geometry or a watchdog.

Open `index.html` to inspect the paired results, first example of each
scenario, first failure of each type and largest clean arrival error.
When comparing different policies, the first gained and lost case in
each split also get links. Shared examples reuse one set of files.
Each split has CSV and JSON results. `summary.json` includes outcomes
per scenario, common successes, gained and lost seeds, and settings.
`traffic.csv` pairs every held-out trip with a repeat that ignores
obstacle reports. Its raw control results are in `without-recovery.json`.
The same steering policy, timing, collisions and motion limits apply
on both runs. This comparison counts trips with contact and confirmed
arrivals, even when a moving load happened to clear the way. The full
trip checks also require the scenario's expected recovery events.
The two-cart comparison is in `convoy-traffic.csv` and
`convoy-without-recovery.json`. Recovery-off controls do not affect
selection or the benchmark exit code.

`selection.json` includes all search stages. `incumbent.json`,
`reference.json` and `policy.json` preserve the compared policies.
The eight-field format preserves the original controller. New searches
starting with the built-in settings preserve `trim_guard`, `check_bypass`,
`learn_braking`, `learn_pulses`, `retry_feedback`, `retry_limit` and
`aim_inside`. Missing switches default to off. With retry feedback
enabled, `retry_limit` sets the longest planned tap eligible for an
extension from measured retries. The current limit is
two ticks. A policy without the field allows the full 14-tick range.
`aim_inside` checks the share of fitted responses that would land inside
the goal after one tick less or, on the initial tap, one tick more.

`verify-batch` regenerates a current-format experiment in a temporary
directory, starting from the archived incumbent for an optimization.
It checks every regenerated CSV and JSON file byte for byte, including
replay arms and audits. It ignores HTML, and neither edits the archive
nor opens files named inside the summary. It can successfully reproduce
a failed benchmark. Check `passed` as well as `reproduced`. This checks
consistency, not authenticity. Use the original version when comparing
archives from before the report format changed.

To check whether a search result transfers to another capture schedule,
use the [two-clock confirmation command](WATCH_FEEDBACK.md#test-the-search-winner-on-both-clocks).
It runs the saved settings on a new series twice and names every seed
that changes outcome. The selection stays fixed across both runs.

The command exits 0 for arrival, a successful audit, or all required
trip, optional convoy and fault checks. Exit 1 reports a blocked drive or failed benchmark.
Exit 2 reports invalid arguments or refusal. Stress and long-coast cases
are separate diagnostics. Their failures remain visible even when the
required checks pass. Limit CPU use with `--workers 1` through `--workers 8`.

## Historical evidence and limits

```powershell
python -B -m rift_taxi.watch_lab observe C:/work/RiftWorld/artifacts/legion-watch-bridge-run-20261123 --save-cadence artifacts/bridge-cadence.json
python -B -m rift_taxi.watch_lab drive artifacts/watch.json --scene convoy --cadence artifacts/bridge-cadence.json --out artifacts/two-carts
```

The [optional comparison](../rift_taxi/watch_observations.py) reads only
two pinned November 23 bridge logs. Eleven single-W stages gave a median
interior speed of 6.0872 source units/s. Among 345 within-hold gaps,
the median was 78.28 ms and the 95th percentile 93.12 ms. Using the
actual hold lengths and sample times, the bridge preset's central
straight-pulse model gave mean absolute horizontal displacement error
0.0345 units, compared with 0.3344 for the standard delayed preset.
These same samples informed the bridge preset. They cannot identify
key latency, reader delivery time and acceleration separately. The
[historical yaw evidence](M1_PHYSICAL_AD_TURN_CALIBRATION_2026-11-23.md)
only motivates a nominal 180°/s.

Omit `--save-cadence` to print only the aggregate comparison. The private
clock file holds intervals in microseconds and a checksum. Keep it local.
**Use saved gaps** looks for `bridge-cadence.json` beside the course,
or asks you to choose one. The CLI accepts `--cadence` for drive,
benchmark and optimize. This replaces sample interval and sample jitter.
Key and delivery delays, drops and spikes still apply. The seed sets a
starting phase in the repeating sequence. Each due time advances on the
original clock and rounds up to the next simulation tick, so the rounding
error stays under 20 ms. Use the same clock to recreate a matrix case.
Stored episodes include it and batch reports save a copy as `cadence.json`.

The terrain and bridge are historical build 1179. The controller has
a modeled proximity sensor with no occlusion, actor identification error
or moving-object physics beyond the scheduled bounds. Sampled collision
can miss thin details. Server reconciliation, knockback, mounts, jumps,
camera behavior and moving platforms remain outside this experiment.
The test series share one course. None proves current-build movement,
live obstacle sensing, native STOP or general route clearance.

## December 20, 2026 verification on LEGION

This section records the previous controller, preserved as
[`watch_dynamics_v1.policy.json`](../samples/watch_dynamics_v1.policy.json).
The [current results](WATCH_FEEDBACK.md) use fresh evaluation series.

The shipped `combined` demo (seed 1179) took 32.54 simulated seconds,
with a two-second yield, 91.64% W duty, 28 steering presses, no contact
and no final correction. The endpoint errors were 0.2392 XZ and 0.0599 Y.
The same traffic without recovery caused contact with cargo A at 9.68 s,
followed by a no-progress stop. The original fixed-delay journey and
81-case grid retained their [previous hashes](WATCH_SIMULATOR.md).

### Reproduce the selection and the final comparison

```powershell
python -B -m rift_taxi.watch_lab optimize artifacts/watch.json --policy samples/watch_search_start.policy.json --candidates 64 --training 48 --validation 128 --repeats 128 --faults 64 --stress 128 --workers 6 --out artifacts/selection
python -B -m rift_taxi.watch_lab benchmark artifacts/watch.json --policy samples/watch_dynamics_v1.policy.json --against artifacts/selection/policy.json --series 4 --repeats 128 --faults 64 --stress 128 --coast 500 --workers 6 --out artifacts/verification
```

The first command reproduces the original search, before two subsequent
feedback checks. It tried 66 distinct policies including the incumbent
and default proposal. Training took 7,360 trials. Screening nine finalists
took 9,216 development trials. Evaluation compared three policies on
2,240 cases each, for 23,296 trials before the extra 1,024 traffic
controls now included in the command. The highest-ranked training
policy lost three development trips and was rejected. The selection
completed 1,024/1,024 series-zero trips, 192/192 fault checks and
787/1,024 stress checks. Installed and source runs matched byte for
byte on all five outcome files and the selection and policy JSON.

The search winner has policy ID
`af6c8d5e86edcf084fb8076bc22b4202bdd5abde1903b00145ea92f5b0d5056a`.
The December 20 policy added `trim_guard` and `check_bypass`. Its ID is
`6cba1992e2ec7e618c2185d75b0c10180a37a977ca563d3a4ca3f131dbe7a11c`.
Policy IDs identify the settings. Keep the code revision with the results.

### Cases that changed the controller

| Matrix case | Observed problem | Final result |
|---|---|---|
| 1301105 | Repeated short taps crossed the goal and used up the correction budget | Second request shortened from 40 to 20 ms, final XZ 0.0576 |
| 2300101 | A first version shortened a four-tick pulse despite a large remaining gap | One-tick reach check preserved the needed pulse, final XZ 0.0531 |
| 3400041 | A delayed turn cut inside a previously safe detour and hit cargo | Rechecked the approaching box, turned with W released and cleared it by 0.818 units |

Series 0–3 were used during development. The final retrospective check
reused unaffected rows and reran every trip that entered the changed
detour code. All 4,096 trip rows passed. Stress passed 3,198/4,096 with
no contacts. The remaining checks were 858 stale readings, 23 arrival
misses, 15 correction timeouts, one corridor departure and one arrival
without the required recovery sequence. Long-coast series zero improved
from 487 to 496 passes in 500 cases. These are regression results.

### Series 4, reserved for the released controller

The second command compares the fixed predictor, the first search winner
and the built-in controller on one fresh set of inputs. A missed normal
trip made the benchmark return 1. All three policies faced identical
settings within each split.

| Check | Fixed predictor | Search winner | Built-in controller |
|---|---:|---:|---:|
| Normal trips | 1,022 / 1,024 | 1,023 / 1,024 | 1,023 / 1,024 |
| Expected stops | 192 / 192 | 192 / 192 | 192 / 192 |
| Extra delay, loss and jitter | 774 / 1,024 | 796 / 1,024 | 797 / 1,024 |
| Fast start and long coast | 496 / 500 | 487 / 500 | 493 / 500 |

The built-in controller had zero contacts on all three movement splits.
Each fault set includes 64 intentional contacts with an unreported wall.
Across 1,021 normal trips that both the fixed predictor and the built-in
controller passed, average corrections fell from 0.594 to 0.258,
steering presses from 27.17 to 25.25 and time from 32.09 to 31.61 s.
The fixed predictor still finished three more long-coast cases overall.

Case `4300843` stopped 0.348 XZ units from the goal after four corrections.
The stress failures were 219 stale readings, four arrival misses, three
correction timeouts and one missing recovery sequence. All seven remaining
long-coast failures were correction timeouts. The report includes failed
seeds and paired losses. No tolerance or watchdog was changed to pass them.

### Isolate the contribution of obstacle recovery

In the same series 4 holdout, disabling the response to traffic gave 266
confirmed arrivals and 758 trips with contact. Of those, 674 stopped for
no progress and 84 reached the end with a prior contact. Recovery avoided
all 758 contacts, gained 757 confirmed arrivals and lost none. The late
miss above explains the difference. All 128 clear-road pairs produced
identical results apart from the recovery flag. The obstacle schedules
deliberately target the crossing time. These counts describe this test
matrix and do not estimate the frequency of obstacles in RIFT.

### Repeat optimization with both feedback checks enabled

```powershell
python -B -m rift_taxi.watch_lab optimize artifacts/watch.json --policy samples/watch_dynamics_v1.policy.json --series 5 --candidates 32 --training 48 --validation 64 --workers 5 --repeats 128 --faults 64 --stress 128 --coast 500 --out artifacts/search5
```

This independent search evaluated 34 policies in 3,776 training runs
and four finalists in 2,048 development runs. It then ran 8,220 tests
across the three policies, plus 1,024 traffic controls. The selected
policy passed 1,023/1,024 normal trips, 192/192 fault checks, 820/1,024
stress cases and 489/500 long-coast cases. The built-in policy passed
1,024, 192, 815 and 492 respectively. Both avoided all contact outside
the deliberately unseen wall. The search candidate lost normal trip
`5300104` and the command returned 1. The December 20 default stayed in place.
Series 6 and later are covered in the [feedback study](WATCH_FEEDBACK.md).
