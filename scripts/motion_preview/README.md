# Offline movement review

Run `python taxi.py ia practice --scenario movement` for the CLI report. The local driver uses a simulated body, display, clock and release worker. No game, desktop controller or model API is involved.

## Watch a run

Open `taxi-motion.html` from the portable bundle in a WebGL 2 browser. The page contains its own code, sample data, models and textures. It works from disk without a server, network, Node installation or game client. If the display stays blank, check the browser's hardware acceleration setting.

1. Start with **Continuous** and **Chase**. The camera follows the current controller. The highlighted keys show the inputs at the playhead.
2. Choose **Compare** to put the earlier short steps beside the continuous run, or **Short steps** to play the baseline alone. Both runs share a clock. The shorter run settles at the end while the other finishes. Switch layouts at any time to keep the same playback position up to the end of the selected run.
3. Use **Side** to watch the boots, **Close** to inspect the stride and **Overhead** for the route. The brighter ribbon shows distance covered. Drag horizontally to orbit, vertically to zoom, or use the wheel. Double-click the view to reset the camera.
4. Drag the timeline to pause and seek. Pick a playback rate or use the repeat button to loop one course. The corner button hides the controls for an unobstructed view. Reduced-motion settings start playback paused.

With focus outside a form control, use **Space** to play or pause, **←** and **→** to step by 0.1 seconds, **C** to cycle cameras, **F** to hide or show the controls and **R** to rewind. **Escape** always restores the controls.

## Read the comparison

| Synthetic course | Speed (units/s) | Turn response (rad/s) |
|---|---:|---:|
| Three bends | 6.4 | π |
| Fast turns | 7.8 | 4.5 |
| Reversed keys | 4.9 | −2.5 |

The two controllers on a course receive the same guide, key bindings and simulated response. They observe quantized positions at 10 Hz. Neither sees the simulated body's heading or speed directly. The baseline declines continuous movement extensions. **W presses**, **W held** and the colored timeline strips cover the time from first key down to last key up. Speed estimates use 212 ms of horizontal travel. The body can finish moving after release.

The highlands, archer and equipment are original. The two generated texture sheets supply the ground, stone, bark and oak leaves. The viewer builds the trail from relative profiles and invents the surroundings. The 17-bone rig uses distance along the track for the stride. The runner anticipates slopes at landing and push-off. Each supporting boot keeps its direction through turns. The viewer fits the heel, toe and sides to the visible ground, checks clearance at every sole vertex and keeps some knee flexion at full reach. Scenery can shorten the camera's line of sight. It has no effect on poses supplied by the controller or on route choice.

This is a visualization of movement timing and steering. It cannot validate in-game animation, character facing, collision clearance, combat or quest credit. Private recordings and game files stay outside the distribution.

## Build and test

Use Python 3.11 or later, Node.js 20 or later and npm from the repository root. On Windows, run the following in PowerShell.

```powershell
npm.cmd ci --prefix scripts/motion_preview --ignore-scripts --no-audit --no-fund
npm.cmd test --prefix scripts/motion_preview
python -B -m unittest discover -s tests -p test_ia_motion_preview.py
python -B -m scripts.motion_preview.build
```

The install step gets the pinned development dependencies. The Node tests check surface interpolation against ray hits, camera clearance, skin weights, fixed leg lengths, whole-sole stability, stops on uneven ground, stride speed on curves and repeatability after seeking. The separate Python tests check motion and timing without Node. The builder rejects incomplete simulations and unpaired key events. It writes `artifacts/taxi-motion.html` by default. Use `--output NAME.html` to select another file. A rebuild replaces the selected output.

Neither the viewer nor its development tools are required by the installed Python runtime. See [Live Adventures](../../docs/LIVE_ADVENTURES.md#checking-continuous-movement) for movement and release rules.
