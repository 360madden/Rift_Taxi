# Rehearse the Watch crossing offline

For variable latency, inertia, delayed reads, dynamic traffic and automated
experiments, open the [Watch dynamics lab](WATCH_DYNAMICS.md) with this
same course. The instructions below describe the original fixed-delay model.

The Watch simulator follows one continuous course from the Watch temple over
Guardian Bridge to Tavril Plaza east. The local package is private. Neither
the package nor generated replay belongs in Git, public CI or a shared viewer.
The simulator makes no game calls and sends no input. It leaves live M1
admission, the world review graph and the flat synthetic demo unchanged.

## Run

Use Python 3.11 or newer. Build once from the frozen exports on LEGION.
Use a new path for each output. The importer reads the original files only.

```powershell
New-Item -ItemType Directory -Force artifacts
python -B -m rift_taxi.watch_import C:/work/RiftWorld/artifacts artifacts/watch.json
python -B -m rift_taxi.watch_sim artifacts/watch.json --out artifacts/first-trip --sweep
python -B -m rift_taxi.app watch artifacts/watch.json
```

The installed wheel provides `rift-taxi-watch` and `rift-taxi-app watch`.
The launcher also has a Watch button. The simulator needs only the local
package and installed Taxi. Tk is optional for the CLI. In the desktop panel,
**Run and open replay** creates a new folder beside the package and opens
the local replay. The CLI returns 0 for modeled arrival, 1 for a blocked run
and 2 for a refused operation. The optional grid reports failures separately.

Inspect `journey.json`, `original-line.json` and `replay.html`. The selector
compares the planned bypass against direct steering through the historical
points. Jump to Approach to inspect the core box. For parameter experiments
use `--speed 6.1 --turn 165 --delay-ms 200 --heading-offset -30`. Grid settings
are fixed independently of these options. All coordinates use source XYZ,
Y up. The viewer looks down with positive Z toward the bottom.

## Geometry and scope

The importer in [watch_import.py](../rift_taxi/watch_import.py) pins the
November 23 staged route, the six-tile terrain scene and restored Watch body
index. It verifies each selected OBJ against its upstream hash. It copies
intersecting faces and analytic cylinder core bounds from the local exports.
No raw game asset decoder, sibling code or network is used. The package
retains the source STOP flag and historical build 1179. The simulator accepts
only the exact reviewed bytes, SHA-256
`3dbbe3334cc201afc625131d760b58759befac26643c8069cb41b1109ca06581`.

The [bridge evidence](RIFTWORLD_HANDOFF.md) comes from separate runs.
The original 15 samples and stop labels remain intact. This experiment
explicitly authors a different continuous course using their shape, with
one final stop. No user-specified hard stop on an existing journey is
overridden. The planner checks sampled chords and tries both sides of
an intersecting cylinder box. It picks the shorter supported bypass.
Unresolved gaps or collisions can still stop the actual simulated drive.
The core near the old banner detour is not independently identified as
the historical banner. No native collision margins are available here.

## Model

The default 6.4 source units/s and 180 degrees/s approximate historical
[forward](M1_TWO_HEADING_ALIGNMENT_LEGION_2026-11-23.md) and
[turn](M1_PHYSICAL_AD_TURN_CALIBRATION_2026-11-23.md) observations.
There is no current-build calibration. At 50 Hz the controller commands
idle, W, A, D, WA or WD. The integrator uses constant-speed straight lines
or circular arcs. It reads each new position, predicts the fixed command
queue and applies a heading deadband to suppress rapid reversals. Internal
yaw is measured from +X toward +Z. Model A decreases yaw and D increases it.
The default 60 ms delay, instantaneous start and stop after that delay,
perfect pose, constant gait, no inertia and no server corrections are
assumptions. Varying a known delay tests queue compensation, not jitter.

At each half-tick the ground height comes from upward triangle intersections
within 0.30 units of the last floor. Four more footprint probes check
support. The collision test uses a radius of 0.40 and height of 1.80,
triangle clipping above the step allowance, and conservative boxes around
available cylinder cores. Sampling can miss small gaps and thin details.
Missing bodies, dynamic objects and unverified geometry remain limitations.

Success requires ordered deck evidence at the ramp, crown and landing,
final horizontal and vertical errors within 0.30, an empty motion queue
and 0.30 seconds quiet. The last zero-duration release record shares the
last tick and never enters duty statistics. A blocked step retains the last
accepted pose. Modeled STOP clears pending commands immediately.

## December 20 LEGION check (UTC+8)

The installed wheel and source checkout produced byte-identical journey and
grid reports. The default original line stopped at p0426-core192 at 2.38 s.
The bypass crossed the deck and reached the goal in 28.74 s with 98.75%
forward duty (rounded), 18 steering presses, 1.54 s of simultaneous forward
and turn input, 0.112 XZ error and 0.060 Y error. Peak route deviation was
0.740 units. All 81 development cases arrived across speeds 6.1/6.4/6.63,
turn rates 165/180/195, delays 0/60/200 ms and offsets −30/0/+30 degrees.
These are deterministic same-course checks. No fresh live validation,
independent holdout, or general route clearance is implied.

The private outputs have SHA-256 digests
`59f16f75b4f47f0bd982669e6143d4b79a481f7c23132b71b62cbef8b3550d94`
(journey) and
`f7f2eea007d6030ffef656a6758d6cf3d229e38f19b1d2d1bf2c7aab1169f2d2`
(grid). CI uses a fictional deck with wall, missing support, delay, wrong
floor and obstacle cases in [test_watch_sim.py](../tests/test_watch_sim.py).
